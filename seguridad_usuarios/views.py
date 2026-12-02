# seguridad_usuarios/views.py

from django.conf import settings
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import (
    PasswordChangeView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.db.models import Count, Q
from django.http import HttpResponse, HttpResponseRedirect
from django.urls import reverse_lazy
from .models import Rol, Permiso, Auditoria, Empleado, UsuarioPerfil
import itertools
from datetime import datetime
from django.template.loader import render_to_string
from xhtml2pdf import pisa
from .forms import (
    UserRegisterForm,
    PermisoForm,
    RolForm,
    EmpleadoForm,
    PerfilUsuarioForm,
    ContactoEmpleadoFormSet,
    SKPYPasswordResetForm,
)
from configuraciones_maestras.models import Empresa
from configuraciones_maestras.csv import preparar_csv
from configuraciones_maestras.pdf import exportar_reporte_a_pdf
# User
from django.contrib.auth.models import User, Group, Permission, PermissionManager
from .decorators import revisar_permiso

from django.contrib.auth import authenticate, login, logout
from django.utils.crypto import get_random_string
from django.db import transaction
from django.contrib import messages
import logging
import json
#from .decorators import requiere_privilegio
from django.http import JsonResponse

# Importa el modelo User de Django para manejar la autenticación
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.core.mail import send_mail



# Configura el logger para registrar eventos de la aplicación
logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------
# Vistas para la gestión de Usuarios
# --------------------------------------------------------------------------

@revisar_permiso('seguridad_usuarios.listar_usuarios')
def lista_usuarios(request):
    """
    Vista que muestra una lista de todos los usuarios registrados en el sistema.
    Requiere que el usuario esté autenticado.
    """
    usuarios = User.objects.all()  # Usar el modelo estándar User
    return render(request, 'seguridad_usuarios/lista_usuarios.html', {'usuarios': usuarios}) # Renderiza la plantilla HTML con la lista de usuarios

@revisar_permiso('seguridad_usuarios.crear_usuario')
def crear_usuario(request):
    """
    Vista para crear un nuevo usuario.
    Maneja la solicitud GET (mostrar formulario) y POST (enviar formulario).
    """
    try:
        if request.method == 'POST':
            # Si la solicitud es POST, crea una instancia del formulario con los datos enviados
            form = UserRegisterForm(request.POST)
            if form.is_valid():
                # Si el formulario es válido, guarda el nuevo usuario en la base de datos
                form.save()
                logger.info(f"Usuario {form.cleaned_data['username']} creado exitosamente.")
                messages.success(request, 'Usuario creado exitosamente.') # Envía un mensaje de éxito al usuario
                return redirect('lista_usuarios') # Redirecciona a la lista de usuarios
        else:
            # Si la solicitud es GET, crea una instancia de formulario vacía
            form = UserRegisterForm()
        return render(request, 'seguridad_usuarios/crear_usuario.html', {'form': form}) # Renderiza el formulario de creación
    except Exception as e:
        logger.error(f"Error al crear usuario: {e}")
        messages.error(request, "Ocurrió un error al crear el usuario.")
        return redirect('lista_usuarios')

@login_required
def editar_usuario(request, pk):
    """
    Vista para editar un usuario existente.
    Recibe la clave primaria (pk) del usuario a editar.
    """
    try:
        usuario = get_object_or_404(User, pk=pk) # Busca el usuario por su PK o devuelve un error 404
        if request.method == 'POST':
            # Si la solicitud es POST, actualiza el formulario con los nuevos datos
            user_form = UserRegisterForm(request.POST, instance=usuario)
            if user_form.is_valid():
                user_form.save()
                logger.info(f"Usuario {usuario.username} editado exitosamente.")
                messages.success(request, 'Usuario editado exitosamente.')
                return redirect('lista_usuarios')
        else:
            # Si la solicitud es GET, precarga el formulario con los datos del usuario
            user_form = UserRegisterForm(instance=usuario)
        return render(request, 'seguridad_usuarios/editar_usuario.html', {
            'form': user_form,
            'usuario': usuario
        })
    except Exception as e:
        logger.error(f"Error al editar usuario con PK {pk}: {e}")
        messages.error(request, "Ocurrió un error al editar el usuario.")
        return redirect('lista_usuarios')

@revisar_permiso('seguridad_usuarios.eliminar_usuario')
def eliminar_usuario(request, pk):
    """
    Vista para eliminar un usuario.
    Recibe la clave primaria (pk) del usuario a eliminar.
    """
    try:
        usuario = get_object_or_404(User, pk=pk)
        if request.method == 'POST':
            usuario.delete() # Elimina el objeto de la base de datos
            logger.info(f"Usuario {usuario.username} eliminado exitosamente.")
            messages.success(request, 'Usuario eliminado exitosamente.')
            return redirect('lista_usuarios')
        return render(request, 'seguridad_usuarios/eliminar_usuario.html', {'usuario': usuario})
    except Exception as e:
        logger.error(f"Error al eliminar usuario con PK {pk}: {e}")
        messages.error(request, "Ocurrió un error al eliminar el usuario.")
        return redirect('lista_usuarios')

# --------------------------------------------------------------------------
# Vista de Login
# --------------------------------------------------------------------------

def _perfil_requiere_cambio_contrasena(user):
    """True si un usuario no superusuario debe actualizar su contraseña."""
    if not user:
        return False
    if getattr(user, 'is_superuser', False):
        return False
    perfil = getattr(user, 'perfil', None)
    if perfil is None:
        return False
    return bool(perfil.debe_cambiar_contrasena or perfil.contrasena_vencida())


def _enviar_enlace_cambio_contrasena(request, user):
    """Envía un enlace seguro de restablecimiento. Nunca envía la contraseña."""
    email = (user.email or '').strip()
    if not email:
        return False

    form = SKPYPasswordResetForm(data={'email': email})
    if not form.is_valid():
        return False
    if not list(form.get_users(email)):
        return False

    try:
        form.save(
            request=request,
            use_https=request.is_secure(),
            token_generator=default_token_generator,
            from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
            email_template_name='seguridad_usuarios/password_reset_email.html',
            subject_template_name='seguridad_usuarios/password_reset_subject.txt',
            html_email_template_name=None,
            extra_email_context={'reason': 'cambio_contrasena'},
        )
    except Exception:
        logger.exception("No se pudo enviar el enlace de cambio de contraseña a %s", email)
        return False
    return True


def login_view(request):
    """
    Vista que maneja la autenticación de usuarios.
    Maneja el envío del formulario de login y la validación de credenciales.
    """
    try:
        if request.method == 'POST':
            # Obtiene el usuario y la contraseña del formulario
            username = request.POST['username']
            password = request.POST['password']
            
            # Autentica las credenciales del usuario
            user = authenticate(request, username=username, password=password)
            
            if user is not None:
                if _perfil_requiere_cambio_contrasena(user):
                    enviado = _enviar_enlace_cambio_contrasena(request, user)
                    messages.info(
                        request,
                        "Tu contraseña venció o debe actualizarse. "
                        + ("Te enviamos un enlace seguro a tu correo." if enviado else "Solicitá un nuevo enlace por correo.")
                    )
                    return render(
                        request,
                        'seguridad_usuarios/password_reset_sent.html',
                        {'user': user, 'enviado': enviado, 'from_login': True},
                    )
                # Si las credenciales son válidas, inicia sesión y redirecciona al inicio
                login(request, user)
                return redirect('home') # 'home' sería la página principal de la aplicación
            else:
                # Si las credenciales son inválidas, muestra un mensaje de error
                messages.error(request, 'Nombre de usuario o contraseña incorrectos.')
        
        # Muestra el formulario de login en la página
        return render(request, 'seguridad_usuarios/login.html')
    except Exception as e:
        logger.error(f"Error en login: {e}")
        messages.error(request, "Ocurrió un error en el inicio de sesión.")
        return render(request, 'seguridad_usuarios/login.html')


# --------------------------------------------------------------------------
# Restablecer / establecer contraseña por enlace seguro (sin enviar contraseña)
# --------------------------------------------------------------------------

class SKPYPasswordResetView(PasswordResetView):
    template_name = 'seguridad_usuarios/password_reset_form.html'
    email_template_name = 'seguridad_usuarios/password_reset_email.html'
    subject_template_name = 'seguridad_usuarios/password_reset_subject.txt'
    success_url = reverse_lazy('password_reset_done')
    form_class = SKPYPasswordResetForm

    def form_valid(self, form):
        try:
            return super().form_valid(form)
        except Exception:
            logger.exception("No se pudo enviar el correo de restablecimiento de contraseña.")
            # No se revela si el correo existe; se registra internamente.
            return HttpResponseRedirect(self.get_success_url())


class SKPYPasswordResetDoneView(PasswordResetDoneView):
    template_name = 'seguridad_usuarios/password_reset_done.html'


class SKPYPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = 'seguridad_usuarios/password_reset_confirm.html'
    success_url = reverse_lazy('password_reset_complete')

    def form_valid(self, form):
        response = super().form_valid(form)
        perfil = getattr(self.user, 'perfil', None)
        if perfil:
            perfil.marcar_contrasena_actualizada()
        return response


class SKPYPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = 'seguridad_usuarios/password_reset_complete.html'


password_reset = SKPYPasswordResetView.as_view()
password_reset_done = SKPYPasswordResetDoneView.as_view()
password_reset_confirm = SKPYPasswordResetConfirmView.as_view()
password_reset_complete = SKPYPasswordResetCompleteView.as_view()


@login_required
def solicitar_enlace_cambio_contrasena(request):
    """Permite a un usuario pedir por correo un enlace para cambiar su contraseña."""
    enviado = None
    if request.method == 'POST':
        enviado = _enviar_enlace_cambio_contrasena(request, request.user)
        if enviado:
            messages.success(request, "Te enviamos un enlace seguro a tu correo.")
        else:
            messages.error(request, "No se pudo enviar el enlace. Verificá que tu usuario tenga un correo válido.")
    return render(
        request,
        'seguridad_usuarios/solicitar_enlace_cambio_contrasena.html',
        {'enviado': enviado},
    )


class SKPYPasswordChangeView(PasswordChangeView):
    template_name = 'seguridad_usuarios/cambiar_contrasena.html'
    success_url = reverse_lazy('cambiar_contrasena_done')

    def form_valid(self, form):
        response = super().form_valid(form)
        perfil = getattr(self.request.user, 'perfil', None)
        if perfil:
            perfil.marcar_contrasena_actualizada()
        messages.success(self.request, 'Contraseña cambiada exitosamente.')
        return response


cambiar_contrasena = SKPYPasswordChangeView.as_view()


@login_required
def cambiar_contrasena_done(request):
    return render(request, 'seguridad_usuarios/cambiar_contrasena_done.html')

# --------------------------------------------------------------------------
# Vista de Logout
# --------------------------------------------------------------------------

@login_required
def logout_view(request):
    """
    Vista que cierra la sesión del usuario actual.
    """
    try:
        logout(request) # Llama a la función de logout de Django
        return redirect('login') # Redirecciona al usuario a la página de login
    except Exception as e:
        logger.error(f"Error en logout: {e}")
        messages.error(request, "Ocurrió un error al cerrar sesión.")
        return redirect('login')
    
# --------------------------------------------------------------------------
# Vista de Registro de Usuario
# --------------------------------------------------------------------------
@revisar_permiso('seguridad_usuarios.registrar_usuario')
def registro_view(request):
    """
    Vista que permite a los nuevos usuarios registrarse en el sistema.
    """
    try:
        if request.method == 'POST':
            form = UserRegisterForm(request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, 'Usuario registrado correctamente.')
                return redirect('login')
        else:
            form = UserRegisterForm()
        return render(request, 'seguridad_usuarios/registro.html', {'form': form})
    except Exception as e:
        logger.error(f"Error en registro de usuario: {e}")
        print(e)
        messages.error(request, "Ocurrió un error al registrar el usuario.")
        return redirect('login')


# --------------------------------------------------------------------------
# Otras vistas relacionadas con la seguridad y gestión de usuarios pueden añadirse aquí     
# --------------------------------------------------------------------------

@login_required
def enviar_correo_confirmacion(usuario):
    """
    Envía un correo de confirmación al usuario después de registrarse.
    """
    subject = 'Confirmación de registro'
    message = f'Hola {usuario.username}, gracias por registrarte.'
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', None)
    recipient_list = [usuario.email]
    send_mail(subject, message, from_email, recipient_list)
    logger.info(f"Correo de confirmación enviado a {usuario.email}")


# Nota: Para funcionalidades avanzadas de autenticación y registro, considera usar paquetes como django-allauth
# https://django-allauth.readthedocs.io/en/latest/installation.html


# --------------------------------------------------------------------------
# Vista de Empleados
# --------------------------------------------------------------------------

def _sucursal_filtro(request):
    """Valor del filtro de sucursal, con el alias usado por departamento/cargo."""
    return (request.GET.get('sucursal_id', '').strip() or request.GET.get('sucursal', '').strip())


def _empleados_filtrados(request):
    """Aplica el scope de empresa y los filtros GET compartidos por lista y exportaciones."""
    empresa_activa = Empresa.get_empresa_activa()
    empleados = Empleado.objects.select_related('departamento', 'cargo', 'sucursal').all()
    if empresa_activa:
        empleados = empleados.filter(Q(sucursal__empresa=empresa_activa) | Q(departamento__empresa=empresa_activa))
    else:
        return empleados.none()

    nombre = request.GET.get('nombre', '').strip()
    apellido = request.GET.get('apellido', '').strip()
    documento = request.GET.get('documento', '').strip()
    fecha_desde = request.GET.get('fecha_desde', '').strip()
    fecha_hasta = request.GET.get('fecha_hasta', '').strip()
    busqueda = request.GET.get('busqueda', '').strip()
    departamento_valor = (request.GET.get('departamento_id', '').strip() or request.GET.get('departamento', '').strip())
    cargo_valor = (request.GET.get('cargo_id', '').strip() or request.GET.get('cargo', '').strip())
    sucursal_valor = _sucursal_filtro(request)
    email = request.GET.get('email', '').strip()
    estado = request.GET.get('estado', '')
    tiene_usuario = request.GET.get('usuario', '')

    if nombre:
        empleados = empleados.filter(nombre__icontains=nombre)
    if apellido:
        empleados = empleados.filter(apellidos__icontains=apellido)
    if documento:
        empleados = empleados.filter(documento_identidad__icontains=documento)
    # Filtrado por rango de fecha de contratación
    if fecha_desde:
        try:
            ddesde = datetime.fromisoformat(fecha_desde).date()
            empleados = empleados.filter(fecha_contratacion__gte=ddesde)
        except Exception:
            pass
    if fecha_hasta:
        try:
            dhasta = datetime.fromisoformat(fecha_hasta).date()
            empleados = empleados.filter(fecha_contratacion__lte=dhasta)
        except Exception:
            pass
    if busqueda:
        empleados = empleados.filter(
            Q(nombre__icontains=busqueda) |
            Q(apellidos__icontains=busqueda) |
            Q(documento_identidad__icontains=busqueda) |
            Q(ruc__icontains=busqueda) |
            Q(email__icontains=busqueda) |
            Q(telefono__icontains=busqueda)
        )
    if departamento_valor:
        if departamento_valor.isdigit():
            empleados = empleados.filter(departamento_id=departamento_valor)
        else:
            empleados = empleados.filter(departamento__nombre__icontains=departamento_valor)
    if cargo_valor:
        if cargo_valor.isdigit():
            empleados = empleados.filter(cargo_id=cargo_valor)
        else:
            empleados = empleados.filter(cargo__nombre__icontains=cargo_valor)
    # 'none' permite encontrar empleados sin sucursal asignada.
    if sucursal_valor:
        if sucursal_valor.isdigit():
            empleados = empleados.filter(sucursal_id=sucursal_valor)
        elif sucursal_valor.lower() == 'none':
            empleados = empleados.filter(sucursal__isnull=True)
    if email:
        empleados = empleados.filter(email__icontains=email)

    if estado == 'ACTIVO':
        empleados = empleados.filter(estado=True)
    elif estado == 'INACTIVO':
        empleados = empleados.filter(estado=False)

    if tiene_usuario == 'SI':
        empleados = empleados.filter(tiene_usuario=True)
    elif tiene_usuario == 'NO':
        empleados = empleados.filter(tiene_usuario=False)

    return empleados


def _tiene_permiso_seguridad(request, codename):
    """Indica si el usuario tiene un permiso por autenticación directa o por perfil/rol."""
    usuario = request.user
    if not usuario.is_authenticated:
        return False
    if usuario.is_superuser:
        return True
    if usuario.has_perm(codename):
        return True
    perfil = getattr(usuario, 'perfil', None)
    return bool(perfil and codename in perfil.permisos_asignados())


@revisar_permiso('seguridad_usuarios.listar_empleados')
def lista_empleados(request):
    """Vista optimizada para listar empleados con filtros dinámicos."""
    empleados = _empleados_filtrados(request)
    empresa_activa = Empresa.get_empresa_activa()

    from configuraciones_maestras.models import Cargo, Departamento, Sucursal
    if empresa_activa:
        departamentos = Departamento.objects.filter(estado=True, empresa=empresa_activa).order_by('nombre')
        cargos = Cargo.objects.filter(estado=True, departamento__empresa=empresa_activa).order_by('nombre')
        sucursales = Sucursal.objects.filter(empresa=empresa_activa).order_by('nombre')
    else:
        departamentos = Departamento.objects.none()
        cargos = Cargo.objects.none()
        sucursales = Sucursal.objects.none()

    context = {
        'empleados': empleados,
        'nombre': request.GET.get('nombre', '').strip(),
        'apellido': request.GET.get('apellido', '').strip(),
        'documento': request.GET.get('documento', '').strip(),
        'busqueda': request.GET.get('busqueda', '').strip(),
        'departamento': (request.GET.get('departamento_id', '').strip() or request.GET.get('departamento', '').strip()),
        'cargo': (request.GET.get('cargo_id', '').strip() or request.GET.get('cargo', '').strip()),
        'sucursal': _sucursal_filtro(request),
        'email': request.GET.get('email', '').strip(),
        'estado': request.GET.get('estado', ''),
        'tiene_usuario': request.GET.get('usuario', ''),
        'departamentos': departamentos,
        'cargos': cargos,
        'sucursales': sucursales,
        'fecha_desde': request.GET.get('fecha_desde', '').strip(),
        'fecha_hasta': request.GET.get('fecha_hasta', '').strip(),
        'puede_reporte_empleados_por_sucursal': _tiene_permiso_seguridad(
            request, 'seguridad_usuarios.reporte_empleados_por_sucursal'),
        'puede_reporte_empleados_por_cargo': _tiene_permiso_seguridad(
            request, 'seguridad_usuarios.reporte_empleados_por_cargo'),
    }
    return render(request, 'seguridad_usuarios/lista_empleados.html', context)


@revisar_permiso('seguridad_usuarios.detallar_empleado')
def reporte_empleados(request):
    """Exporta un CSV compatible con Excel con los empleados filtrados."""
    empleados = _empleados_filtrados(request)

    response, writer = preparar_csv('reporte_empleados.csv', 'Reporte de empleados')
    writer.writerow(['ID', 'Nombre', 'Apellidos', 'Documento', 'RUC', 'Email', 'Teléfono', 'Dirección', 'Departamento', 'Cargo', 'Tiene Usuario', 'Estado'])

    for empleado in empleados:
        writer.writerow([
            empleado.id,
            empleado.nombre or '',
            empleado.apellidos or '',
            empleado.documento_identidad or '',
            empleado.ruc or '',
            empleado.email or '',
            empleado.obtener_telefono() or '',
            empleado.obtener_direccion() or '',
            empleado.departamento.nombre if empleado.departamento else '',
            empleado.cargo.nombre if empleado.cargo else '',
            'SI' if empleado.tiene_usuario else 'NO',
            'ACTIVO' if empleado.estado else 'INACTIVO',
        ])

    return response


@revisar_permiso('seguridad_usuarios.detallar_empleado')
def reporte_empleados_pdf(request):
    """Genera un PDF con los empleados resultantes de los filtros GET."""
    empleados = _empleados_filtrados(request)

    # renderear plantilla a HTML
    html = render_to_string('seguridad_usuarios/reporte_empleados_pdf.html', {'empleados': empleados, 'filtros': request.GET})

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="reporte_empleados.pdf"'
    pisa_status = pisa.CreatePDF(html, dest=response)
    if pisa_status.err:
        return HttpResponse('Error generando PDF', status=500)
    return response


@revisar_permiso('seguridad_usuarios.agregar_empleado')
def agregar_empleado(request):
    """
    Vista para agregar un nuevo empleado.
    redirige al detalle del empleado al crearlo.
    """
    empresa_activa = Empresa.get_empresa_activa()
    if not empresa_activa:
        messages.error(request, 'Debe inicializar la empresa activa antes de crear empleados.')
        return redirect('lista_empresas')

    empleado = Empleado()
    try:
        if request.method == 'POST':
            form = EmpleadoForm(request.POST)
            contact_formset = ContactoEmpleadoFormSet(request.POST, instance=empleado)
            if form.is_valid() and contact_formset.is_valid():
                empleado = form.save(commit=False)
                empleado.fecha_contratacion = str(datetime.now().date())
                empleado.save()
                contactos = contact_formset.save(commit=False)
                for contacto in contactos:
                    contacto.empleado = empleado
                    contacto.save()
                for contacto in contact_formset.deleted_objects:
                    contacto.delete()
                messages.success(request, 'Empleado agregado correctamente.')
                return redirect('detalle_empleado', pk=empleado.id)
        else:
            form = EmpleadoForm()
            contact_formset = ContactoEmpleadoFormSet(instance=empleado)
        return render(request, 'seguridad_usuarios/agregar_empleado.html', {'form': form, 'contact_formset': contact_formset})
    except Exception as e:
        logger.error(f"Error al agregar empleado: {e}")
        messages.error(request, "Ocurrió un error al agregar el empleado.")
        return redirect('lista_empleados')

@revisar_permiso('seguridad_usuarios.editar_empleado')
def editar_empleado(request, pk):
    """
    Vista para editar un empleado existente.
    """
    try:
        empresa_activa = Empresa.get_empresa_activa()
        filtros = Q(id=pk)
        if empresa_activa:
            filtros &= Q(sucursal__empresa=empresa_activa) | Q(departamento__empresa=empresa_activa)
        empleado = get_object_or_404(Empleado.objects.filter(filtros), id=pk)
        if request.method == 'POST':
            form = EmpleadoForm(request.POST, instance=empleado)
            contact_formset = ContactoEmpleadoFormSet(request.POST, instance=empleado)
            if form.is_valid() and contact_formset.is_valid():
                form.save()
                contactos = contact_formset.save(commit=False)
                for contacto in contactos:
                    contacto.empleado = empleado
                    contacto.save()
                for contacto in contact_formset.deleted_objects:
                    contacto.delete()
                messages.success(request, 'Empleado editado correctamente.')
                return redirect('detalle_empleado', pk=empleado.id)
        else:
            form = EmpleadoForm(instance=empleado)
            contact_formset = ContactoEmpleadoFormSet(instance=empleado)
        return render(request, 'seguridad_usuarios/editar_empleado.html', {'form': form, 'contact_formset': contact_formset, 'empleado': empleado})
    except Exception as e:
        logger.error(f"Error al editar empleado: {e}")
        messages.error(request, "Ocurrió un error al editar el empleado.")
        return redirect('lista_empleados')

@revisar_permiso('seguridad_usuarios.eliminar_empleado')
def eliminar_empleado(request, empleado_id):
    """
    Vista para eliminar Rol de un empleado existente.

    """
    try:
        empresa_activa = Empresa.get_empresa_activa()
        filtros = Q(id=empleado_id)
        if empresa_activa:
            filtros &= Q(sucursal__empresa=empresa_activa) | Q(departamento__empresa=empresa_activa)
        empleado = get_object_or_404(Empleado.objects.filter(filtros), id=empleado_id)
        if request.method == 'POST':
            empleado.delete()
            messages.success(request, 'Empleado eliminado correctamente.')
            return redirect('lista_empleados')
        return render(request, 'seguridad_usuarios/eliminar_empleado.html', {'empleado': empleado})
    except Exception as e:
        logger.error(f"Error al eliminar empleado: {e}")
        messages.error(request, "Ocurrió un error al eliminar el empleado.")
        return redirect('lista_empleados')

@revisar_permiso('seguridad_usuarios.detallar_empleado')
def detalle_empleado(request, pk):
    """
    Vista para ver los detalles de un empleado.
    """
    try:
        empresa_activa = Empresa.get_empresa_activa()
        filtros = Q(pk=pk)
        if empresa_activa:
            filtros &= Q(sucursal__empresa=empresa_activa) | Q(departamento__empresa=empresa_activa)
        empleado = get_object_or_404(Empleado.objects.filter(filtros), pk=pk)
        contactos = empleado.contactos.all()
        return render(request, 'seguridad_usuarios/detalle_empleado.html', {'empleado': empleado, 'contactos': contactos})
    except Exception as e:
        logger.error(f"Error al ver detalles del empleado con PK {pk}: {e}")
        messages.error(request, "Ocurrió un error al cargar los detalles del empleado.")
        return redirect('lista_empleados')

@revisar_permiso('seguridad_usuarios.desactivar_empleado')
def desactivar_empleado(request, pk):
    """
    Vista para inactivar un empleado existente.
    """
    try:
        empresa_activa = Empresa.get_empresa_activa()
        filtros = Q(pk=pk)
        if empresa_activa:
            filtros &= Q(sucursal__empresa=empresa_activa) | Q(departamento__empresa=empresa_activa)
        empleado = get_object_or_404(Empleado.objects.filter(filtros), pk=pk)
        if request.method == 'POST':
            empleado.estado = False
            empleado.save()
            messages.success(request, 'Empleado inactivado correctamente.')
            return redirect('lista_empleados')
        return render(request, 'seguridad_usuarios/inactivar_empleado.html', {'empleado': empleado})
    except Exception as e:
        logger.error(f"Error al inactivar empleado: {e}")
        messages.error(request, "Ocurrió un error al inactivar el empleado.")
        return redirect('lista_empleados')

@revisar_permiso('seguridad_usuarios.activar_empleado')
def activar_empleado(request, pk):
    """
    Vista para activar un empleado existente.
    """
    try:
        empresa_activa = Empresa.get_empresa_activa()
        filtros = Q(pk=pk)
        if empresa_activa:
            filtros &= Q(sucursal__empresa=empresa_activa) | Q(departamento__empresa=empresa_activa)
        empleado = get_object_or_404(Empleado.objects.filter(filtros), pk=pk)
        if request.method == 'POST':
            empleado.estado = True
            empleado.save()
            messages.success(request, 'Empleado activado correctamente.')
            return redirect('lista_empleados')
        return render(request, 'seguridad_usuarios/activar_empleado.html', {'empleado': empleado})
    except Exception as e:
        logger.error(f"Error al activar empleado: {e}")
        messages.error(request, "Ocurrió un error al activar el empleado.")
        return redirect('lista_empleados')
    
# --------------------------------------------------------------------------
# Vista de Roles
# --------------------------------------------------------------------------

@revisar_permiso('seguridad_usuarios.agregar_rol')
def agregar_rol(request):
    """
    Vista para agregar un nuevo rol.
    """
    try:
        if request.method == 'POST':
            form = RolForm(request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, 'Rol agregado correctamente.')
                return redirect('lista_roles')
        else:
            form = RolForm()
        return render(request, 'seguridad_usuarios/agregar_rol.html', {'form': form})
    except Exception as e:
        logger.error(f"Error al agregar rol: {e}")
        messages.error(request, "Ocurrió un error al agregar el rol.")
        return redirect('lista_roles')

@revisar_permiso('seguridad_usuarios.editar_rol')
def editar_rol(request, pk):
    """
    Vista para editar un rol existente. Un rol en uso NO se puede editar:
    solo se puede inactivar.
    """
    try:
        rol = get_object_or_404(Rol, id=pk)
        if rol.esta_en_uso:
            messages.error(request, 'No se puede editar un rol que está en uso. Solo puede inactivarlo.')
            return redirect('detalle_rol', pk=pk)
        if request.method == 'POST':

            form = RolForm(request.POST, instance=rol)
            if form.is_valid():
                form.save()
                messages.success(request, 'Rol editado correctamente.')
                return redirect('lista_roles')
        else:
            form = RolForm(instance=rol)
        return render(request, 'seguridad_usuarios/editar_rol.html', {'form': form})
    except Exception as e:
        logger.error(f"Error al editar rol: {e}")
        messages.error(request, "Ocurrió un error al editar el rol.")
        return redirect('lista_roles')

def _obtener_roles_filtrados(request):
    """Devuelve el queryset filtrado y los filtros aplicados."""
    roles = Rol.objects.all()
    nombre = request.GET.get('nombre', '').strip()
    estado = request.GET.get('estado', '').strip()

    if nombre:
        roles = roles.filter(nombre__icontains=nombre)
    if estado == 'ACTIVO':
        roles = roles.filter(estado=True)
    elif estado == 'INACTIVO':
        roles = roles.filter(estado=False)

    return roles.order_by('nombre'), {'nombre': nombre, 'estado': estado}


@revisar_permiso('seguridad_usuarios.listar_rol')
def lista_roles(request):
    """Lista de roles con filtros y resumen de estado/uso."""
    roles, filtros = _obtener_roles_filtrados(request)
    roles = roles.annotate(
        total_permisos=Count('permisos', distinct=True),
        total_cargos=Count('cargos', distinct=True),
        total_usuarios=Count('usuarios', distinct=True),
    )

    return render(request, 'seguridad_usuarios/lista_roles.html', {
        'roles': roles,
        'total_roles': roles.count(),
        'total_activos': roles.filter(estado=True).count(),
        'total_inactivos': roles.filter(estado=False).count(),
        'total_en_uso': roles.filter(Q(total_cargos__gt=0) | Q(total_usuarios__gt=0)).count(),
        'total_sin_uso': roles.filter(total_cargos=0, total_usuarios=0).count(),
        **filtros,
    })


@revisar_permiso('seguridad_usuarios.exportar_roles_csv')
def exportar_roles_csv(request):
    """Exporta el resumen de roles (con los filtros actuales) a CSV."""
    roles, _ = _obtener_roles_filtrados(request)

    response, writer = preparar_csv('roles.csv', 'Roles')
    writer.writerow(['ID', 'Nombre', 'Descripción', 'Estado', 'En uso', '# Permisos', '# Cargos', '# Usuarios'])
    for rol in roles:
        en_uso = rol.usuarios.exists() or rol.cargos.exists()
        writer.writerow([
            rol.id,
            rol.nombre,
            rol.descripcion or '',
            'Activo' if rol.estado else 'Inactivo',
            'Sí' if en_uso else 'No',
            rol.permisos.count(),
            rol.cargos.count(),
            rol.usuarios.count(),
        ])
    return response


@revisar_permiso('seguridad_usuarios.exportar_roles_pdf')
def exportar_roles_pdf(request):
    """Exporta el resumen de roles (con los filtros actuales) a PDF."""
    roles, filtros = _obtener_roles_filtrados(request)
    html = render_to_string('seguridad_usuarios/roles_pdf.html', {'roles': roles, **filtros})
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="reporte_roles.pdf"'
    status = pisa.CreatePDF(html, dest=response)
    if status.err:
        return HttpResponse('Error generando PDF', status=500)
    return response

@revisar_permiso('seguridad_usuarios.detallar_rol')
def detalle_rol(request, pk):
    rol = get_object_or_404(Rol, id=pk)
    return render(request, 'seguridad_usuarios/detalle_rol.html', {
        'rol': rol,
        'en_uso': rol.esta_en_uso,
        'total_cargos': rol.cargos.count(),
        'total_usuarios': rol.usuarios.count(),
    })

@revisar_permiso('seguridad_usuarios.inactivar_rol')
def inactivar_rol(request, pk):
    rol = get_object_or_404(Rol, id=pk)
    if request.method == 'POST':
        rol.inactivar_rol()
        messages.success(request, 'Rol inactivado correctamente.')
        return redirect('lista_roles')
    return render(request, 'seguridad_usuarios/inactivar_rol.html', {'rol': rol})

@revisar_permiso('seguridad_usuarios.activar_rol')
def activar_rol(request, pk):
    rol = get_object_or_404(Rol, id=pk)
    if request.method == 'POST':
        rol.reactivar_rol()
        messages.success(request, 'Rol activado correctamente.')
        return redirect('lista_roles')
    return render(request, 'seguridad_usuarios/activar_rol.html', {'rol': rol})

@revisar_permiso('seguridad_usuarios.eliminar_rol')
def eliminar_rol(request, pk):
    rol = get_object_or_404(Rol, id=pk)
    en_uso = rol.esta_en_uso
    if request.method == 'POST':
        if en_uso:
            messages.error(
                request,
                'No se puede eliminar un rol asignado a cargos o usuarios. Solo puede inactivarlo.',
            )
            return redirect('detalle_rol', pk=pk)
        rol.delete()
        messages.success(request, 'Rol eliminado correctamente.')
        return redirect('lista_roles')
    return render(request, 'seguridad_usuarios/eliminar_rol.html', {'rol': rol, 'en_uso': en_uso})


# --------------------------------------------------------------------------
# Vista de Permisos
# --------------------------------------------------------------------------

@login_required
def lista_permisos(request):
    """
    Vista para listar todos los permisos.
    """
    permisos = Permiso.objects.all()
    return render(request, 'seguridad_usuarios/lista_permisos.html', {'permisos': permisos})

@login_required
def agregar_permiso(request):
    """
    Vista para agregar un nuevo permiso.
    """
    try:
        if request.method == 'POST':
            form = PermisoForm(request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, 'Permiso agregado correctamente.')
                return redirect('lista_permisos')
        else:
            form = PermisoForm()
        return render(request, 'seguridad_usuarios/agregar_permiso.html', {'form': form})
    except Exception as e:
        logger.error(f"Error al agregar permiso: {e}")
        messages.error(request, "Ocurrió un error al agregar el permiso.")
        return redirect('lista_permisos')

@login_required
def eliminar_permiso(request, permiso_id):
    """
    Vista para eliminar un permiso existente.
    """
    try:
        permiso = get_object_or_404(Permiso, id=permiso_id)
        if request.method == 'POST':
            permiso.delete()
            messages.success(request, 'Permiso eliminado correctamente.')
            return redirect('lista_permisos')
        return render(request, 'seguridad_usuarios/eliminar_permiso.html', {'permiso': permiso})
    except Exception as e:
        logger.error(f"Error al eliminar permiso: {e}")
        messages.error(request, "Ocurrió un error al eliminar el permiso.")
        return redirect('lista_permisos')

@login_required
def editar_permiso(request, permiso_id):
    """
    Vista para editar un permiso existente.
    """
    try:
        permiso = get_object_or_404(Permiso, id=permiso_id)
        if request.method == 'POST':
            form = PermisoForm(request.POST, instance=permiso)
            if form.is_valid():
                form.save()
                messages.success(request, 'Permiso editado correctamente.')
                return redirect('lista_permisos')
        else:
            form = PermisoForm(instance=permiso)
        return render(request, 'seguridad_usuarios/editar_permiso.html', {'form': form})
    except Exception as e:
        logger.error(f"Error al editar permiso: {e}")
        messages.error(request, "Ocurrió un error al editar el permiso.")
        return redirect('lista_permisos')

@login_required
def cambiar_tema(request):
    """
    Guarda la preferencia de tema del usuario en su perfil.
    """
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Método no permitido.'}, status=405)

    try:
        data = json.loads(request.body.decode('utf-8'))
        nuevo_tema = data.get('tema')
    except (ValueError, TypeError):
        return JsonResponse({'status': 'error', 'message': 'JSON inválido.'}, status=400)

    if not nuevo_tema:
        return JsonResponse({'status': 'error', 'message': 'Tema no especificado.'}, status=400)

    perfil = getattr(request.user, 'perfil', None)
    if not perfil:
        perfil = UsuarioPerfil.objects.create(user=request.user)

    opciones = [opcion[0] for opcion in UsuarioPerfil._meta.get_field('tema').choices]
    if nuevo_tema not in opciones:
        return JsonResponse({'status': 'error', 'message': 'Tema no válido.'}, status=400)

    perfil.tema = nuevo_tema
    perfil.save()
    return JsonResponse({'status': 'success', 'tema': nuevo_tema})

# --------------------------------------------------------------------------
# Vista de Perfil de Usuario
# --------------------------------------------------------------------------

# @revisar_permiso('seguridad_usuarios.ver_perfil')
def ver_perfil(request, pk):
    """
    Vista para ver el perfil de un usuario.
    Recibe la clave primaria (pk) del usuario cuyo perfil se desea ver.
    """
    try:
        usuario = get_object_or_404(User, pk=pk) # Busca el usuario por su PK o devuelve un error 404
        usuario_perfil = getattr(usuario, 'perfil', None)  # Intenta obtener el perfil asociado
        empleado = usuario_perfil.empleado if usuario_perfil else None  # Intenta obtener el empleado asociado
        print(empleado)
        if usuario_perfil and empleado:
            return render(request, 'seguridad_usuarios/perfil_usuario.html', {'usuario': usuario, 'usuario_perfil': usuario_perfil, 'empleado': empleado})
        return redirect('home')
    except Exception as e:
        logger.error(f"Error al ver perfil de usuario con PK {pk}: {e}")
        messages.error(request, "Ocurrió un error al cargar el perfil del usuario.")
        return redirect('home')


@revisar_permiso('seguridad_usuarios.ver_perfil_usuario')
def perfil_usuario(request, empleado_id):
    """
    Vista para ver el perfil de un usuario a partir del id de empleado.
    """
    try:
        
        empleado = get_object_or_404(Empleado, id=empleado_id)
        
        usuario_perfil = getattr(empleado, 'usuario_perfil', None)
        
        usuario = usuario_perfil.user if usuario_perfil else None
        
        return render(request, 'seguridad_usuarios/perfil_usuario.html', {
            'empleado': empleado,
            'usuario': usuario,
            'usuario_perfil': usuario_perfil
        })
    except Exception as e:
        logger.error(f"Error al ver perfil de usuario con ID {empleado_id}: {e}")
        messages.error(request, "Ocurrió un error al cargar el perfil del usuario.")
        return redirect('home')
    
def _obtener_perfiles_filtrados(request):
    """Devuelve el queryset filtrado y los filtros aplicados."""
    perfiles = (
        UsuarioPerfil.objects
        .select_related('user', 'empleado', 'empleado__cargo', 'empleado__sucursal')
        .prefetch_related('roles', 'empleado__cargo__roles')
    )

    username = (request.GET.get('username') or '').strip()
    documento_identidad = (request.GET.get('documento_identidad') or '').strip()
    estado = (request.GET.get('estado') or '').strip()
    rol_id = (request.GET.get('rol_id') or '').strip()

    if username:
        perfiles = perfiles.filter(user__username__icontains=username)
    if documento_identidad:
        perfiles = perfiles.filter(empleado__documento_identidad__icontains=documento_identidad)
    if estado in ('ACTIVO', 'True'):
        perfiles = perfiles.filter(user__is_active=True)
    elif estado in ('INACTIVO', 'False'):
        perfiles = perfiles.filter(user__is_active=False)
    if rol_id:
        perfiles = perfiles.filter(Q(roles__id=rol_id) | Q(empleado__cargo__roles__id=rol_id)).distinct()

    return perfiles.order_by('user__username'), {
        'username': username,
        'documento_identidad': documento_identidad,
        'estado': estado,
        'rol_id': rol_id,
    }


@revisar_permiso('seguridad_usuarios.listar_perfiles')
def lista_perfiles(request):
    """Lista de perfiles de usuario con filtros y resumen."""
    perfiles, filtros = _obtener_perfiles_filtrados(request)

    return render(request, 'seguridad_usuarios/lista_perfiles.html', {
        'perfiles': perfiles,
        'roles': Rol.objects.order_by('nombre'),
        'total_perfiles': perfiles.count(),
        'total_activos': perfiles.filter(user__is_active=True).count(),
        'total_inactivos': perfiles.filter(user__is_active=False).count(),
        'total_con_empleado': perfiles.filter(empleado__isnull=False).count(),
        'total_sin_empleado': perfiles.filter(empleado__isnull=True).count(),
        'total_con_roles': perfiles.filter(roles__isnull=False).distinct().count(),
        **filtros,
    })


@revisar_permiso('seguridad_usuarios.exportar_perfiles_csv')
def exportar_perfiles_csv(request):
    """Exporta el resumen de perfiles (con los filtros actuales) a CSV."""
    perfiles, _ = _obtener_perfiles_filtrados(request)

    response, writer = preparar_csv('perfiles.csv', 'Perfiles')
    writer.writerow([
        'Usuario', 'Email', 'Empleado', 'Documento', 'Cargo', 'Sucursal',
        'Estado', 'Roles directos', 'Roles del cargo', 'Tema', 'Debe cambiar contraseña',
    ])
    for perfil in perfiles:
        directos = ', '.join(r.nombre for r in perfil.roles.all()) or '-'
        heredados = ', '.join(r.nombre for r in perfil.roles_asignados() if r not in perfil.roles.all()) or '-'
        writer.writerow([
            perfil.user.username,
            perfil.user.email,
            f'{perfil.empleado.nombre} {perfil.empleado.apellidos}'.strip() if perfil.empleado else '-',
            perfil.empleado.documento_identidad if perfil.empleado else '-',
            perfil.empleado.cargo.nombre if perfil.empleado and perfil.empleado.cargo else '-',
            perfil.empleado.sucursal.nombre if perfil.empleado and perfil.empleado.sucursal else '-',
            'Activo' if perfil.user.is_active else 'Inactivo',
            directos,
            heredados,
            perfil.get_tema_display(),
            'Sí' if perfil.debe_cambiar_contrasena else 'No',
        ])
    return response


@revisar_permiso('seguridad_usuarios.exportar_perfiles_pdf')
def exportar_perfiles_pdf(request):
    """Exporta el informe de perfiles (con los filtros actuales) a PDF."""
    perfiles, filtros = _obtener_perfiles_filtrados(request)
    html = render_to_string('seguridad_usuarios/perfiles_pdf.html', {'perfiles': perfiles, **filtros})
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="reporte_perfiles.pdf"'
    status = pisa.CreatePDF(html, dest=response)
    if status.err:
        return HttpResponse('Error generando PDF', status=500)
    return response

@revisar_permiso('seguridad_usuarios.activar_usuario')
def activar_usuario(request, pk):
    """
    Vista para activar un usuario.
    """
    user = get_object_or_404(User, id=pk)
    if request.method == 'POST':
        user.is_active = True
        user.save()
        messages.success(request, f'Usuario "{user.username}" activado correctamente.')
        return redirect('lista_perfiles')
    return render(request, 'seguridad_usuarios/activar_usuario.html', {'user': user})

@revisar_permiso('seguridad_usuarios.desactivar_usuario')
def desactivar_usuario(request, pk):
    """
    Vista para desactivar un usuario.
    """
    user = get_object_or_404(User, id=pk)
    if request.method == 'POST':
        user.is_active = False
        user.save()
        messages.success(request, f'Usuario "{user.username}" desactivado correctamente.')
        return redirect('lista_perfiles')
    return render(request, 'seguridad_usuarios/inactivar_usuario.html', {'user': user})

@revisar_permiso('seguridad_usuarios.crear_usuario_para_empleado')
def crear_usuario_para_empleado(request, empleado_id):
    """
    Vista para crear un usuario y perfil asociado a un empleado.
    """
    try:
        empleado = get_object_or_404(Empleado, id=empleado_id)
        if empleado.tiene_usuario:
            messages.warning(request, 'Este empleado ya tiene un usuario asociado.')
            return redirect('detalle_empleado', pk=empleado.id)
        if request.method == 'POST':
            form = PerfilUsuarioForm(request.POST, request.FILES)
            if form.is_valid():
                username = empleado.email
                nombre = empleado.nombre
                apellidos = empleado.apellidos
                # Contraseña aleatoria no revelada ni enviada por correo. El usuario
                # establecerá la suya mediante el enlace seguro que se le envía.
                password = get_random_string(length=64)
                with transaction.atomic():
                    # El email se usa como username: si ya existe un usuario con ese email
                    # (por ejemplo, de un intento anterior interrumpido), se reutiliza en
                    # lugar de fallar por el UNIQUE de auth_user.username.
                    usuario = User.objects.filter(username=username).first()
                    if usuario is None:
                        usuario = User.objects.create_user(
                            username=username,
                            email=empleado.email,
                            password=password,
                            first_name=nombre,
                            last_name=apellidos
                        )
                    else:
                        usuario.set_password(password)
                        usuario.first_name = nombre
                        usuario.last_name = apellidos
                        usuario.save()
                    # El signal post_save de User ya crea un UsuarioPerfil vacío; se reutiliza
                    # ese perfil en lugar de insertar otro (evita UNIQUE en user OneToOne).
                    perfil_usuario = getattr(usuario, 'perfil', None)
                    if perfil_usuario is None:
                        perfil_usuario = UsuarioPerfil.objects.create(user=usuario)
                    if perfil_usuario.empleado_id and perfil_usuario.empleado_id != empleado.id:
                        messages.error(request, 'Ya existe un usuario con ese email asociado a otro empleado.')
                        return redirect('detalle_empleado', pk=empleado.id)
                    perfil_usuario.empleado = empleado
                    perfil_usuario.debe_cambiar_contrasena = True
                    perfil_usuario.ultimo_cambio_contrasena = None
                    tema = form.cleaned_data.get('tema')
                    if tema:
                        perfil_usuario.tema = tema
                    foto = form.cleaned_data.get('foto_perfil')
                    if foto:
                        perfil_usuario.foto_perfil = foto
                    perfil_usuario.save()
                    # Marcar que el empleado tiene un usuario asociado
                    empleado.tiene_usuario = True
                    empleado.save()

                enviado = _enviar_enlace_cambio_contrasena(request, usuario)
                messages.success(request, 'Usuario y perfil creados correctamente para el empleado.')
                if enviado:
                    messages.success(request, 'Se envió un enlace seguro a su correo para establecer la contraseña.')
                else:
                    messages.warning(request, 'No se pudo enviar el enlace seguro. Puede reenviarlo desde la app.')
                return redirect('detalle_empleado', pk=empleado.id)
        else:
            form = PerfilUsuarioForm()
            form.fields['empleado'].initial = empleado
        return render(request, 'seguridad_usuarios/crear_usuario_para_empleado.html', {'form': form, 'empleado': empleado})
    except Exception as e:
        logger.error(f"Error al crear usuario para empleado con ID {empleado_id}: {e}")
        messages.error(request, "Ocurrió un error al crear el usuario para el empleado.")
        return redirect('lista_empleados')

@revisar_permiso('seguridad_usuarios.crear_grupo')    
def crear_grupo(request):
    """
    Vista para crear un grupo de usuarios.
    """
    # Lógica para crear un grupo de usuarios User
    groups = Group.objects.all()
    permisos = Permission.objects.all()
    if request.method == 'POST':
        nombre_grupo = request.POST.get('nombre_grupo')
        permisos_seleccionados = request.POST.getlist('permisos')
        if nombre_grupo:
            grupo, creado = Group.objects.get_or_create(name=nombre_grupo)
            if creado:
                if permisos_seleccionados:
                    permisos_objetos = Permission.objects.filter(id__in=permisos_seleccionados)
                    grupo.permissions.set(permisos_objetos)
                messages.success(request, f'Grupo "{nombre_grupo}" creado correctamente.')
                return redirect('crear_grupo')
            else:
                messages.warning(request, f'El grupo "{nombre_grupo}" ya existe.')
        else:
            messages.error(request, 'El nombre del grupo no puede estar vacío.')
    return render(request, 'seguridad_usuarios/crear_grupo.html')


@revisar_permiso('seguridad_usuarios.asignar_usuario_a_grupo')
def asignar_usuario_a_grupo(request, user_id):
    """
    Vista para asignar un usuario a un grupo.
    """
    user = get_object_or_404(User, id=user_id)
    grupos = Group.objects.all()
    if request.method == 'POST':
        grupo_id = request.POST.get('grupo')
        if grupo_id:
            grupo = get_object_or_404(Group, id=grupo_id)
            user.groups.add(grupo)
            messages.success(request, f'Usuario "{user.username}" asignado al grupo "{grupo.name}".')
            return redirect('lista_usuarios')
        else:
            messages.error(request, 'Debe seleccionar un grupo.')
    return render(request, 'seguridad_usuarios/asignar_usuario_a_grupo.html', {'user': user, 'grupos': grupos})


@revisar_permiso('seguridad_usuarios.remover_usuario_de_grupo')
def remover_usuario_de_grupo(request, user_id, group_id):
    """
    Vista para remover un usuario de un grupo.
    """
    user = get_object_or_404(User, id=user_id)
    grupo = get_object_or_404(Group, id=group_id)
    if request.method == 'POST':
        user.groups.remove(grupo)
        messages.success(request, f'Usuario "{user.username}" removido del grupo "{grupo.name}".')
        return redirect('lista_usuarios')
    return render(request, 'seguridad_usuarios/remover_usuario_de_grupo.html', {'user': user, 'grupo': grupo})

@revisar_permiso('seguridad_usuarios.asignar_permisos_a_grupo')
def asignar_permisos_a_grupo(request, group_id):
    """
    Vista para asignar permisos a un grupo.
    """
    grupo = get_object_or_404(Group, id=group_id)
    permisos = Permission.objects.all()
    if request.method == 'POST':
        permisos_seleccionados = request.POST.getlist('permisos')
        if permisos_seleccionados:
            permisos_objetos = Permission.objects.filter(id__in=permisos_seleccionados)
            grupo.permissions.set(permisos_objetos)
            messages.success(request, f'Permisos actualizados para el grupo "{grupo.name}".')
            return redirect('crear_grupo')
        else:
            messages.error(request, 'Debe seleccionar al menos un permiso.')
    return render(request, 'seguridad_usuarios/asignar_permisos_a_grupo.html', {'grupo': grupo, 'permisos': permisos})

@revisar_permiso('seguridad_usuarios.editar_grupo')
def editar_grupo(request, group_id):
    """
    Vista para editar un grupo de usuarios.
    """
    grupo = get_object_or_404(Group, id=group_id)
    if request.method == 'POST':
        nuevo_nombre = request.POST.get('nombre_grupo')
        if nuevo_nombre:
            grupo.name = nuevo_nombre
            grupo.save()
            messages.success(request, f'Grupo renombrado a "{nuevo_nombre}".')
            return redirect('crear_grupo')
        else:
            messages.error(request, 'El nombre del grupo no puede estar vacío.')
    return render(request, 'seguridad_usuarios/editar_grupo.html', {'grupo': grupo})

@revisar_permiso('seguridad_usuarios.listar_grupos')
def lista_grupos(request):
    """
    Vista para listar todos los grupos de usuarios.
    """
    grupos = Group.objects.all()
    return render(request, 'seguridad_usuarios/lista_grupos.html', {'grupos': grupos})


def obtener_cargos(request):
    from configuraciones_maestras.models import Cargo
    departamento_id = request.GET.get('departamento_id')
    cargos = Cargo.objects.filter(departamento_id=departamento_id).values('id', 'nombre')
    return JsonResponse(list(cargos), safe=False)


@revisar_permiso('seguridad_usuarios.editar_perfil')
def editar_perfil_usuario(request, empleado_id):
    """
    Vista para editar el perfil de un usuario, incluyendo la foto de perfil.
    """
    try:
        empleado = get_object_or_404(Empleado, id=empleado_id)
        usuario_perfil = getattr(empleado, 'usuario_perfil', None)

        if not usuario_perfil:
            messages.warning(request, 'Este empleado no tiene un perfil de usuario asociado.')
            return redirect('perfil_usuario', empleado_id=empleado_id)

        if request.method == 'POST':
            form = PerfilUsuarioForm(request.POST, request.FILES, instance=usuario_perfil)
            if form.is_valid():
                form.save()
                messages.success(request, 'Perfil de usuario actualizado correctamente.')
                return redirect('perfil_usuario', empleado_id=empleado_id)
        else:
            form = PerfilUsuarioForm(instance=usuario_perfil)

        return render(request, 'seguridad_usuarios/editar_perfil_usuario.html', {
            'form': form,
            'empleado': empleado,
            'usuario_perfil': usuario_perfil
        })
    except Exception as e:
        logger.error(f"Error al editar perfil de usuario con ID {empleado_id}: {e}")
        messages.error(request, "Ocurrió un error al editar el perfil del usuario.")
        return redirect('perfil_usuario', empleado_id=empleado_id)



permisos_iniciales_seguridad_usuarios = [
        {
            'codename': 'seguridad_usuarios.registrar_usuario',
            'nombre': 'Registrar usuario',
            'descripcion': 'Registrar nuevos usuarios en el sistema.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.editar_perfil',
            'nombre': 'Editar perfil',
            'descripcion': 'Editar el perfil de usuario.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.editar_usuario',
            'nombre': 'Editar usuario',
            'descripcion': 'Editar los datos de usuarios existentes.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.eliminar_usuario',
            'nombre': 'Eliminar usuario',
            'descripcion': 'Eliminar usuarios del sistema.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.listar_usuarios',
            'nombre': 'Listar usuarios',
            'descripcion': 'Ver la lista de usuarios registrados.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.cambiar_contrasena',
            'nombre': 'Cambiar contraseña',
            'descripcion': 'Permite cambiar la contraseña de usuario.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.agregar_empleado',
            'nombre': 'Agregar empleado',
            'descripcion': 'Agregar nuevos empleados.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.editar_empleado',
            'nombre': 'Editar empleado',
            'descripcion': 'Editar los datos de empleados.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.eliminar_empleado',
            'nombre': 'Eliminar empleado',
            'descripcion': 'Eliminar empleados del sistema.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.listar_empleados',
            'nombre': 'Listar empleados',
            'descripcion': 'Ver la lista de empleados registrados.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.detallar_empleado',
            'nombre': 'Detalle de empleado',
            'descripcion': 'Ver el detalle de un empleado.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.agregar_rol',
            'nombre': 'Agregar rol',
            'descripcion': 'Agregar nuevos roles.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.editar_rol',
            'nombre': 'Editar rol',
            'descripcion': 'Editar los datos de roles.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.listar_rol',
            'nombre': 'Listar roles',
            'descripcion': 'Ver la lista de roles registrados.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.detallar_rol',
            'nombre': 'Detalle de rol',
            'descripcion': 'Ver el detalle de un rol.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.inactivar_rol',
            'nombre': 'Inactivar rol',
            'descripcion': 'Inactivar un rol existente.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.activar_rol',
            'nombre': 'Activar rol',
            'descripcion': 'Activar un rol existente.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.eliminar_rol',
            'nombre': 'Eliminar rol',
            'descripcion': 'Eliminar roles del sistema.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.agregar_permiso',
            'nombre': 'Agregar permiso',
            'descripcion': 'Agregar nuevos permisos.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.editar_permiso',
            'nombre': 'Editar permiso',
            'descripcion': 'Editar los datos de permisos.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.eliminar_permiso',
            'nombre': 'Eliminar permiso',
            'descripcion': 'Permite eliminar permisos del sistema.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.listar_permisos',
            'nombre': 'Listar permisos',
            'descripcion': 'Permite ver la lista de permisos registrados.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.ver_perfil',
            'nombre': 'Ver perfil',
            'descripcion': 'Permite ver el perfil de usuario.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.ver_perfil_usuario',
            'nombre': 'Ver perfil de empleado',
            'descripcion': 'Permite ver el perfil de usuario asociado a un empleado.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.listar_perfiles',
            'nombre': 'Listar perfiles',
            'descripcion': 'Permite ver la lista de perfiles de usuario.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.exportar_perfiles_csv',
            'nombre': 'Exportar Perfiles a CSV',
            'descripcion': 'Permite descargar el resumen de perfiles en CSV.'
        },
        {
            'codename': 'seguridad_usuarios.exportar_perfiles_pdf',
            'nombre': 'Exportar Perfiles a PDF',
            'descripcion': 'Permite descargar el informe de perfiles en PDF.'
        },
        {
            'codename': 'seguridad_usuarios.crear_usuario_para_empleado',
            'nombre': 'Crear usuario para empleado',
            'descripcion': 'Permite crear un usuario y perfil para un empleado.',
            'sector': 'Seguridad y Usuarios'
        },
        {
            'codename': 'seguridad_usuarios.crear_usuario',
            'nombre': 'Crear usuario',
            'descripcion': 'Permite crear nuevos usuarios.',
            'sector': 'Seguridad y Usuarios'
        }
    ]

    

# --------------------------------------------------------------------------
# Informes de empleados
# --------------------------------------------------------------------------

@revisar_permiso('seguridad_usuarios.reporte_empleados_por_sucursal')
def reporte_empleados_por_sucursal(request):
    """
    Informe de empleados agrupados por sucursal: nombre, documento, cargo,
    departamento, teléfono y estado, con conteos activos/inactivos.
    """
    return render(request, 'seguridad_usuarios/reporte_empleados_por_sucursal.html', _contexto_empleados_por_sucursal())


@revisar_permiso('seguridad_usuarios.reporte_empleados_por_sucursal')
def exportar_reporte_empleados_por_sucursal_pdf(request):
    """Exporta el informe de empleados por sucursal a PDF."""
    return exportar_reporte_a_pdf(
        request,
        'seguridad_usuarios/reporte_empleados_por_sucursal_pdf.html',
        _contexto_empleados_por_sucursal(),
        'reporte_empleados_por_sucursal.pdf',
    )


@revisar_permiso('seguridad_usuarios.reporte_empleados_por_sucursal')
def exportar_reporte_empleados_por_sucursal_csv(request):
    """Exporta el informe de empleados por sucursal a CSV."""
    contexto = _contexto_empleados_por_sucursal()
    response, writer = preparar_csv(
        'reporte_empleados_por_sucursal.csv', 'Empleados por sucursal')

    writer.writerow(['Resumen por sucursal'])
    writer.writerow(['Sucursal', 'Activos', 'Inactivos', 'Total'])
    for grupo in contexto['grupos']:
        sucursal = grupo['sucursal'].nombre if grupo['sucursal'] else 'Sin sucursal'
        writer.writerow([
            sucursal, grupo['activos'], grupo['inactivos'], grupo['total'],
        ])

    writer.writerow([])
    writer.writerow(['Detalle de empleados'])
    writer.writerow([
        'Sucursal', 'Nombre', 'Documento', 'Cargo', 'Departamento',
        'Teléfono', 'Email', 'Estado',
    ])
    for grupo in contexto['grupos']:
        sucursal = grupo['sucursal'].nombre if grupo['sucursal'] else 'Sin sucursal'
        for empleado in grupo['empleados']:
            nombre = f"{empleado.nombre} {empleado.apellidos or ''}".strip()
            writer.writerow([
                sucursal,
                nombre,
                empleado.documento_identidad or '-',
                str(empleado.cargo) if empleado.cargo else '-',
                str(empleado.departamento) if empleado.departamento else '-',
                empleado.telefono or '-',
                empleado.email or '-',
                'Activo' if empleado.estado else 'Inactivo',
            ])

    return response


def _contexto_empleados_por_sucursal():
    """Contexto compartido por el informe de empleados por sucursal y su PDF."""
    empleados = (
        Empleado.objects
        .select_related('cargo', 'departamento', 'sucursal')
        .order_by('sucursal__nombre', 'nombre')
    )

    grupos = []
    for sucursal, emps in itertools.groupby(empleados, key=lambda e: e.sucursal):
        lista = list(emps)
        grupos.append({
            'sucursal': sucursal,
            'empleados': lista,
            'activos': sum(1 for e in lista if e.estado),
            'inactivos': sum(1 for e in lista if not e.estado),
            'total': len(lista),
        })

    return {'grupos': grupos}


@revisar_permiso('seguridad_usuarios.reporte_empleados_por_cargo')
def reporte_empleados_por_cargo(request):
    """
    Informe de empleados agrupados por cargo y departamento, con
    conteos activos/inactivos.
    """
    return render(request, 'seguridad_usuarios/reporte_empleados_por_cargo.html', _contexto_empleados_por_cargo())


@revisar_permiso('seguridad_usuarios.reporte_empleados_por_cargo')
def exportar_reporte_empleados_por_cargo_pdf(request):
    """Exporta el informe de empleados por cargo a PDF."""
    return exportar_reporte_a_pdf(
        request,
        'seguridad_usuarios/reporte_empleados_por_cargo_pdf.html',
        _contexto_empleados_por_cargo(),
        'reporte_empleados_por_cargo.pdf',
    )


@revisar_permiso('seguridad_usuarios.reporte_empleados_por_cargo')
def exportar_reporte_empleados_por_cargo_csv(request):
    """Exporta el informe de empleados por cargo a CSV."""
    contexto = _contexto_empleados_por_cargo()
    response, writer = preparar_csv(
        'reporte_empleados_por_cargo.csv', 'Empleados por cargo')

    writer.writerow(['Resumen por cargo'])
    writer.writerow(['Cargo', 'Departamento', 'Activos', 'Inactivos', 'Total'])
    for grupo in contexto['grupos']:
        cargo = grupo['cargo']
        writer.writerow([
            cargo.nombre if cargo else 'Sin cargo',
            cargo.departamento.nombre if cargo and cargo.departamento else '-',
            grupo['activos'],
            grupo['inactivos'],
            grupo['total'],
        ])

    writer.writerow([])
    writer.writerow(['Detalle de empleados'])
    writer.writerow([
        'Cargo', 'Nombre', 'Apellidos', 'Sucursal', 'Documento', 'Estado',
    ])
    for grupo in contexto['grupos']:
        cargo = grupo['cargo']
        cargo_nombre = cargo.nombre if cargo else 'Sin cargo'
        for empleado in grupo['empleados']:
            writer.writerow([
                cargo_nombre,
                empleado.nombre,
                empleado.apellidos or '-',
                str(empleado.sucursal) if empleado.sucursal else '-',
                empleado.documento_identidad or '-',
                'Activo' if empleado.estado else 'Inactivo',
            ])

    return response


def _contexto_empleados_por_cargo():
    """Contexto compartido por el informe de empleados por cargo y su PDF."""
    empleados = (
        Empleado.objects
        .select_related('cargo', 'cargo__departamento', 'sucursal')
        .order_by('cargo__nombre', 'nombre')
    )

    grupos = []
    for cargo, emps in itertools.groupby(empleados, key=lambda e: e.cargo):
        lista = list(emps)
        grupos.append({
            'cargo': cargo,
            'empleados': lista,
            'activos': sum(1 for e in lista if e.estado),
            'inactivos': sum(1 for e in lista if not e.estado),
            'total': len(lista),
        })

    return {'grupos': grupos}
