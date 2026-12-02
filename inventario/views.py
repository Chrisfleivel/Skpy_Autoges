# inventario/views.py
from django.shortcuts import render, redirect, get_object_or_404
from .models import (
    Vehiculo, Repuesto, MantenimientoVehiculo, Deposito, UnidadMedida, MarcaVehiculo,
    TipoVehiculo, ModeloVehiculo, TipoTransmision, CategoriaRepuesto, Taller,
    MovimientoStock,
)
from configuraciones_maestras.models import Moneda, Sucursal, Proveedor
from django.contrib import messages
from .forms import (
    VehiculoForm,
    VehiculoFotoFormSet,
    RepuestoForm,
    RepuestoProveedorForm,
    CategoriaRepuestoForm,
    MantenimientoForm,
    MantenimientoRepuestoFormSet,
    DepositoForm,
    UnidadMedidaForm,
    MarcaVehiculoForm,
    TipoVehiculoForm,
    ModeloVehiculoForm,
    TipoTransmisionForm,
    TallerForm,
    TransferenciaStockForm,
)
from django import forms
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from seguridad_usuarios.decorators import requiere_privilegio
from decimal import Decimal, InvalidOperation
from datetime import datetime

# Importar el decorador revisar_permiso
from seguridad_usuarios.decorators import revisar_permiso
from django.db import models
from django.db.models import Avg, ProtectedError
from django.db.models.functions import Coalesce
from django.core.exceptions import ValidationError
from core.models import TransicionInvalida
from .services import (
    anotar_stock_visible,
    deposito_de_sucursal,
    depositos_visibles,
    existencias_por_sucursal,
    repuestos_bajo_minimo,
    sucursal_de_usuario,
    transferir,
)
from configuraciones_maestras.pdf import exportar_reporte_a_pdf


def _tiene_permiso_inventario(request, codename):
    """Indica si el usuario tiene un permiso de inventario por auth o por perfil/rol."""
    usuario = request.user
    if not usuario.is_authenticated:
        return False
    if usuario.is_superuser:
        return True
    nombre_completo = f'inventario.{codename}'
    if usuario.has_perm(nombre_completo):
        return True
    perfil = getattr(usuario, 'perfil', None)
    return bool(perfil and codename in perfil.permisos_simplificados())


# --------------------------------------------------------------------------
# Vistas para la gestión de Inventario
# --------------------------------------------------------------------------

@revisar_permiso('inventario.listar_inventario')
def lista_inventario(request):
    """
    Esta vista permite ver la lista de inventario, incluyendo vehículos, repuestos,
    mantenimientos, depósitos y unidades de medida con filtros de búsqueda.
    """
    # Obtener todos los elementos inicialmente
    vehiculos = Vehiculo.objects.all()
    repuestos = Repuesto.objects.all()
    mantenimientos = MantenimientoVehiculo.objects.all()
    depositos = Deposito.objects.select_related('sucursal')
    unidades_medida = UnidadMedida.objects.all()

    # Capturar parámetros GET
    search_query = request.GET.get('search_query', '')
    tipo_filtro = request.GET.get('tipo', '')

    # Aplicar filtros si hay búsqueda
    if search_query:
        if tipo_filtro == 'vehiculo' or not tipo_filtro:
            vehiculos = vehiculos.filter(
                models.Q(modelo__icontains=search_query) |
                models.Q(marca__icontains=search_query) |
                models.Q(nombre__icontains=search_query)
            )

        if tipo_filtro == 'repuesto' or not tipo_filtro:
            repuestos = repuestos.filter(
                models.Q(nombre__icontains=search_query) |
                models.Q(codigo_repuesto__icontains=search_query)
            )

        if tipo_filtro == 'mantenimiento' or not tipo_filtro:
            mantenimientos = mantenimientos.filter(
                models.Q(descripcion__icontains=search_query) |
                models.Q(observaciones__icontains=search_query)
            )

        if tipo_filtro == 'deposito' or not tipo_filtro:
            depositos = depositos.filter(
                models.Q(nombre__icontains=search_query) |
                models.Q(ubicacion__icontains=search_query)
            )

        if tipo_filtro == 'unidad_medida' or not tipo_filtro:
            unidades_medida = unidades_medida.filter(
                models.Q(nombre__icontains=search_query) |
                models.Q(abreviatura__icontains=search_query)
            )

    return render(request, 'inventario/lista_inventario.html', {
        'vehiculos': vehiculos,
        'repuestos': repuestos,
        'mantenimientos': mantenimientos,
        'depositos': depositos,
        'unidades_medida': unidades_medida,
        'search_query': search_query,
        'tipo_filtro': tipo_filtro
    })


# --------------------------------------------------------------------------
# Vistas para la gestión de Vehículos
# --------------------------------------------------------------------------

def _envia_fotos(request, prefix='fotos'):
    """
    ¿El envío incluye la gestión del formset de fotos?

    La galería es opcional: si el cliente no manda el formset (una pestaña
    vieja, un script, un alta sin fotos) el vehículo se guarda igual.
    """
    return f'{prefix}-TOTAL_FORMS' in request.POST


@revisar_permiso('inventario.agregar_vehiculo')
def registrar_vehiculo(request):
    """Registra un vehículo para compra futura o aprobación del negocio.

    El vehículo queda guardado con estado pendiente de aprobación/compraventa,
    y puede avanzar a otras etapas una vez que el negocio lo apruebe.
    """
    if request.method == 'POST':
        form = VehiculoForm(request.POST, request.FILES)
        formset = VehiculoFotoFormSet(request.POST, request.FILES)
        enviar_fotos = _envia_fotos(request)
        if form.is_valid() and (not enviar_fotos or formset.is_valid()):
            nuevo = form.cleaned_data.get('nuevo_modelo')
            estado = form.cleaned_data.get('estado') or 'pendiente_importacion'

            if nuevo and form.cleaned_data.get('marca') and not form.cleaned_data.get('modelo'):
                marca = form.cleaned_data.get('marca')
                modelo_obj, _ = ModeloVehiculo.objects.get_or_create(marca=marca, nombre=nuevo)
                vehiculo = form.save(commit=False)
                vehiculo.modelo = modelo_obj
            else:
                vehiculo = form.save(commit=False)

            vehiculo.tipo = 'vehiculo'
            vehiculo.estado = estado

            if vehiculo.costo_compra is None:
                vehiculo.costo_compra = 0
            if vehiculo.precio_venta is None:
                vehiculo.precio_venta = 0

            vehiculo.save()

            # Las fotos se guardan con el vehículo ya creado.
            if enviar_fotos:
                formset.instance = vehiculo
                formset.save()

            messages.success(request, 'Vehículo registrado correctamente.')
            return redirect('lista_vehiculos')

        print(f"Errores del formulario: {form.errors}")
    else:
        proveedor_id = request.GET.get('proveedor')
        initial = {}
        if proveedor_id:
            initial['proveedor'] = int(proveedor_id)
        form = VehiculoForm(initial=initial)
        formset = VehiculoFotoFormSet()

    return render(request, 'inventario/agregar_vehiculo.html', {
        'form': form,
        'formset': formset,
    })


@revisar_permiso('inventario.agregar_vehiculo')
def agregar_vehiculo(request):
    """Alias de compatibilidad para mantener el flujo existente."""
    return registrar_vehiculo(request)

@login_required
def ajax_modelos_por_marca(request):
    """Endpoint AJAX que retorna JSON con modelos filtrados por marca."""
    marca_id = request.GET.get('marca_id')
    modelos = []
    if marca_id:
        qs = ModeloVehiculo.objects.filter(marca_id=marca_id).order_by('nombre')
        modelos = list(qs.values('id', 'nombre'))
    return JsonResponse({'modelos': modelos})


@revisar_permiso('inventario.listar_vehiculos')
def lista_vehiculos(request):
    """Lista operativa de venta: solo vehículos disponibles para vender.

    Los que ya se vendieron (o están en otro estado) se consultan en otra
    vista. Marca y modelo se filtran por nombre; se aceptan ids numéricos
    para no romper enlaces guardados con el formulario anterior.
    """
    query = (request.GET.get('search_query') or '').strip()
    marca = (request.GET.get('marca') or '').strip()
    modelo = (request.GET.get('modelo') or '').strip()
    anio_min = request.GET.get('anio_min')
    anio_max = request.GET.get('anio_max')
    precio_min = request.GET.get('precio_min')
    precio_max = request.GET.get('precio_max')

    vehiculos = Vehiculo.objects.filter(estado='disponible').select_related(
        'marca', 'modelo', 'proveedor',
    )

    if query:
        vehiculos = vehiculos.filter(modelo__nombre__icontains=query)

    if marca:
        if marca.isdigit():
            vehiculos = vehiculos.filter(marca_id=int(marca))
        else:
            vehiculos = vehiculos.filter(marca__nombre__icontains=marca)

    if modelo:
        if modelo.isdigit():
            vehiculos = vehiculos.filter(modelo_id=int(modelo))
        else:
            vehiculos = vehiculos.filter(modelo__nombre__icontains=modelo)

    if anio_min:
        vehiculos = vehiculos.filter(año__gte=anio_min)
    if anio_max:
        vehiculos = vehiculos.filter(año__lte=anio_max)
    if precio_min:
        vehiculos = vehiculos.filter(costo_compra__gte=precio_min)
    if precio_max:
        vehiculos = vehiculos.filter(costo_compra__lte=precio_max)

    vehiculos = vehiculos.order_by('marca__nombre', 'modelo__nombre', 'año', 'id')

    # Sugerencias del autocompletado: nombres de los catálogos activos.
    marcas = MarcaVehiculo.objects.filter(estado=True).order_by('nombre').values_list('nombre', flat=True)
    modelos_qs = ModeloVehiculo.objects.filter(estado=True).select_related('marca').order_by('marca__nombre', 'nombre')
    if marca:
        if marca.isdigit():
            modelos_qs = modelos_qs.filter(marca_id=int(marca))
        else:
            modelos_qs = modelos_qs.filter(marca__nombre__icontains=marca)
    modelos = modelos_qs.values_list('nombre', flat=True)

    return render(request, 'inventario/lista_vehiculos.html', {
        'vehiculos': vehiculos,
        'marcas': marcas,
        'modelos': modelos,
        'marca': marca,
        'modelo': modelo,
        'query': query,
        'total_disponibles': Vehiculo.objects.filter(estado='disponible').count(),
        'puede_configurar_vehiculos': _tiene_permiso_inventario(request, 'configurar_vehiculos'),
    })


@revisar_permiso('inventario.configurar_vehiculos')
def configuracion_vehiculos(request):
    """Centro de configuración de los catálogos de vehículos y sus reportes."""
    catalogos = [
        {
            'nombre': 'Marcas de vehículos',
            'descripcion': 'Administra las marcas canónicas del inventario.',
            'icono': 'bi-patch-check',
            'url_name': 'lista_marcas_vehiculos',
            'permiso': 'listar_marcas_vehiculos',
            'total': MarcaVehiculo.objects.count(),
        },
        {
            'nombre': 'Tipos de vehículo',
            'descripcion': 'Administra las categorías de vehículos (automóvil, camioneta, etc.).',
            'icono': 'bi-car-front',
            'url_name': 'lista_tipos_vehiculos',
            'permiso': 'listar_tipos_vehiculos',
            'total': TipoVehiculo.objects.count(),
        },
        {
            'nombre': 'Modelos de vehículos',
            'descripcion': 'Administra los modelos asociados a cada marca.',
            'icono': 'bi-diagram-3',
            'url_name': 'lista_modelos_vehiculos',
            'permiso': 'listar_modelos_vehiculos',
            'total': ModeloVehiculo.objects.count(),
        },
        {
            'nombre': 'Tipos de transmisión',
            'descripcion': 'Administra las transmisiones disponibles (manual, automática, etc.).',
            'icono': 'bi-gear-wide-connected',
            'url_name': 'lista_tipos_transmision',
            'permiso': 'listar_tipos_transmision',
            'total': TipoTransmision.objects.count(),
        },
    ]
    reportes = [
        {
            'nombre': 'Reporte de vehículos',
            'descripcion': 'Consulta el inventario de vehículos con filtros de estado y fechas.',
            'icono': 'bi-file-earmark-bar-graph',
            'url_name': 'reporte_vehiculos',
            'permiso': 'reporte_vehiculos',
        },
        {
            'nombre': 'Reporte PDF de vehículos',
            'descripcion': 'Descarga el reporte de vehículos en formato PDF.',
            'icono': 'bi-file-earmark-pdf',
            'url_name': 'exportar_reporte_vehiculos_pdf',
            'permiso': 'reporte_vehiculos',
        },
    ]

    for seccion in catalogos + reportes:
        seccion['visible'] = _tiene_permiso_inventario(request, seccion['permiso'])

    return render(request, 'inventario/configuracion_vehiculos.html', {
        'catalogos': [seccion for seccion in catalogos if seccion['visible']],
        'reportes': [seccion for seccion in reportes if seccion['visible']],
        'total_vehiculos': Vehiculo.objects.count(),
    })


@revisar_permiso('inventario.configurar_repuestos')
def configuracion_repuestos(request):
    """Centro de configuración de las categorías de repuestos y sus reportes.

    Igual que el hub de vehículos, solo enlaza vistas existentes: el permiso
    de entrada no habilita por sí solo los catálogos ni los reportes.
    """
    catalogos = [
        {
            'nombre': 'Categorías de repuestos',
            'descripcion': 'Administra la jerarquía de categorías (rubros y subcategorías).',
            'icono': 'bi-diagram-3',
            'url_name': 'lista_categorias_repuestos',
            'permiso': 'listar_categorias_repuestos',
            'total': CategoriaRepuesto.objects.filter(estado=True).count(),
        },
    ]
    reportes = [
        {
            'nombre': 'Reporte de repuestos',
            'descripcion': 'Consulta código, existencia física, mínimo y nivel de cada repuesto.',
            'icono': 'bi-file-earmark-bar-graph',
            'url_name': 'reporte_repuestos',
            'permiso': 'reporte_repuestos',
        },
        {
            'nombre': 'Reporte PDF de repuestos',
            'descripcion': 'Descarga el reporte de repuestos en formato PDF.',
            'icono': 'bi-file-earmark-pdf',
            'url_name': 'exportar_reporte_repuestos_pdf',
            'permiso': 'reporte_repuestos',
        },
        {
            'nombre': 'Resumen de Stock',
            'descripcion': 'Filtra repuestos por stock y crea pedidos de abastecimiento para los que están bajo el mínimo.',
            'icono': 'bi-clipboard2-pulse',
            'url_name': 'resumen_stock_repuestos',
            'permiso': 'resumen_stock_repuestos',
        },
        {
            'nombre': 'Inventario general',
            'descripcion': 'Revisa el stock por depósito, los repuestos críticos y el resumen del inventario.',
            'icono': 'bi-clipboard-data',
            'url_name': 'reporte_inventario_general',
            'permiso': 'reporte_inventario_general',
        },
        {
            'nombre': 'PDF de inventario general',
            'descripcion': 'Descarga el inventario general en formato PDF.',
            'icono': 'bi-file-earmark-pdf',
            'url_name': 'exportar_reporte_inventario_general_pdf',
            'permiso': 'reporte_inventario_general',
        },
        {
            'nombre': 'Movimientos de stock',
            'descripcion': 'Consulta entradas y salidas por periodo y depósito.',
            'icono': 'bi-arrow-left-right',
            'url_name': 'reporte_movimientos_stock',
            'permiso': 'reporte_movimientos_stock',
        },
        {
            'nombre': 'PDF de movimientos de stock',
            'descripcion': 'Descarga los movimientos de stock en formato PDF.',
            'icono': 'bi-file-earmark-pdf',
            'url_name': 'exportar_reporte_movimientos_stock_pdf',
            'permiso': 'reporte_movimientos_stock',
        },
    ]

    for seccion in catalogos + reportes:
        seccion['visible'] = _tiene_permiso_inventario(request, seccion['permiso'])

    return render(request, 'inventario/configuracion_repuestos.html', {
        'catalogos': [seccion for seccion in catalogos if seccion['visible']],
        'reportes': [seccion for seccion in reportes if seccion['visible']],
        'total_repuestos': Repuesto.objects.count(),
    })


def _contexto_vehiculos_importacion(request):
    """Filtra vehículos por estado/proveedor/etc. para la lista operativa de importación."""
    def entero_seguro(valor):
        try:
            return int(str(valor).strip())
        except (TypeError, ValueError):
            return None

    # Sin parámetro `estado`, la cola de trabajo arranca en `elegible_importacion`.
    # `estado=todos` o `estado=` (vacío) no filtra por estado.
    if 'estado' not in request.GET:
        estado = 'elegible_importacion'
    else:
        estado = (request.GET.get('estado') or '').strip()
    proveedor = (request.GET.get('proveedor') or '').strip()
    marca = (request.GET.get('marca') or '').strip()
    modelo = (request.GET.get('modelo') or '').strip()
    q = (request.GET.get('q') or request.GET.get('search_query') or '').strip()
    anio_min = entero_seguro(request.GET.get('anio_min'))
    anio_max = entero_seguro(request.GET.get('anio_max'))

    vehiculos = (
        Vehiculo.objects
        .select_related('marca', 'modelo', 'proveedor', 'moneda_compra_proveedor', 'moneda_venta')
        .order_by('-fecha_ingreso', 'id')
    )

    if estado and estado != 'todos':
        vehiculos = vehiculos.filter(estado=estado)
    if proveedor:
        vehiculos = vehiculos.filter(proveedor_id=proveedor)
    if marca:
        vehiculos = vehiculos.filter(marca_id=marca)
    if modelo:
        vehiculos = vehiculos.filter(modelo_id=modelo)
    if q:
        vehiculos = vehiculos.filter(
            models.Q(codigo_chasis__icontains=q)
            | models.Q(nombre__icontains=q)
            | models.Q(modelo__nombre__icontains=q)
            | models.Q(marca__nombre__icontains=q)
            | models.Q(nro_motor__icontains=q)
            | models.Q(proveedor__nombre__icontains=q)
            | models.Q(proveedor__razon_social__icontains=q)
        )
    if anio_min is not None:
        vehiculos = vehiculos.filter(año__gte=anio_min)
    if anio_max is not None:
        vehiculos = vehiculos.filter(año__lte=anio_max)

    vehiculos = list(vehiculos)
    total = len(vehiculos)
    por_estado = {}
    for vehiculo in vehiculos:
        por_estado[vehiculo.estado] = por_estado.get(vehiculo.estado, 0) + 1

    estado_labels = dict(Vehiculo.ESTADO_VEHICULO)
    por_estado_lista = [
        {'estado': key, 'nombre': estado_labels.get(key, key), 'n': value}
        for key, value in sorted(por_estado.items(), key=lambda item: estado_labels.get(item[0], item[0]))
    ]

    proveedores = (
        Proveedor.objects
        .filter(vehiculos__isnull=False)
        .order_by('nombre', 'razon_social')
        .distinct()
    )
    marcas = MarcaVehiculo.objects.filter(vehiculos__isnull=False).order_by('nombre').distinct()
    if marca:
        modelos = ModeloVehiculo.objects.filter(marca_id=marca).order_by('nombre')
    else:
        modelos = ModeloVehiculo.objects.order_by('marca__nombre', 'nombre')

    return {
        'vehiculos': vehiculos,
        'total': total,
        'por_estado': por_estado_lista,
        'total_elegibles_importacion': por_estado.get('elegible_importacion', 0),
        'total_en_importacion': por_estado.get('en_importacion', 0),
        'total_disponibles': por_estado.get('disponible', 0),
        'con_vin': sum(1 for v in vehiculos if (v.codigo_chasis or '').strip()),
        'sin_vin': sum(1 for v in vehiculos if not (v.codigo_chasis or '').strip()),
        'estado_seleccionado': estado or 'todos',
        'proveedor_seleccionado': proveedor,
        'marca_seleccionada': marca,
        'modelo_seleccionado': modelo,
        'q': q,
        'anio_min': anio_min if anio_min is not None else '',
        'anio_max': anio_max if anio_max is not None else '',
        'estados': list(Vehiculo.ESTADO_VEHICULO),
        'proveedores': proveedores,
        'marcas': marcas,
        'modelos': modelos,
    }


@revisar_permiso('inventario.listar_vehiculos_importacion')
def lista_vehiculos_importacion(request):
    """Lista operativa de vehículos por estado, proveedor, marca, modelo, VIN y año."""
    return render(
        request,
        'inventario/lista_vehiculos_importacion.html',
        _contexto_vehiculos_importacion(request),
    )


@revisar_permiso('inventario.detallar_vehiculo')
def detalle_vehiculo(request, vehiculo_id):
    """Vista para ver los detalles de un vehículo en el inventario."""
    vehiculo = Vehiculo.objects.get(id=vehiculo_id)
    monedas = Moneda.objects.all().order_by('codigo')
    return render(request, 'inventario/detalle_vehiculo.html', {
        'vehiculo': vehiculo,
        'monedas': monedas,
        'fotos': vehiculo.fotos.all(),
    })

@revisar_permiso('inventario.eliminar_vehiculo')
def eliminar_vehiculo(request, vehiculo_id):
    vehiculo = Vehiculo.objects.get(id=vehiculo_id)
    vehiculo.delete()
    return redirect('lista_vehiculos')

@revisar_permiso('inventario.editar_vehiculo')
def editar_vehiculo(request, vehiculo_id):
    """Vista para editar un vehículo en el inventario."""
    vehiculo = Vehiculo.objects.get(id=vehiculo_id)
    if request.method == 'POST':
        form = VehiculoForm(request.POST, request.FILES, instance=vehiculo)
        formset = VehiculoFotoFormSet(request.POST, request.FILES, instance=vehiculo)
        enviar_fotos = _envia_fotos(request)
        if form.is_valid() and (not enviar_fotos or formset.is_valid()):
            nuevo = form.cleaned_data.get('nuevo_modelo')
            if nuevo and form.cleaned_data.get('marca') and not form.cleaned_data.get('modelo'):
                marca = form.cleaned_data.get('marca')
                modelo_obj, _ = ModeloVehiculo.objects.get_or_create(marca=marca, nombre=nuevo)
                veh = form.save(commit=False)
                veh.modelo = modelo_obj
                veh.save()
            else:
                form.save()
            if enviar_fotos:
                formset.save()
            messages.success(request, 'Vehículo actualizado correctamente.')
            return redirect('detalle_vehiculo', vehiculo_id=vehiculo.id)
    else:
        form = VehiculoForm(instance=vehiculo)
        formset = VehiculoFotoFormSet(instance=vehiculo)
    return render(request, 'inventario/editar_vehiculo.html', {
        'form': form,
        'formset': formset,
        'vehiculo': vehiculo,
    })

def _actualizar_costos_importacion_desde_post(producto, request):
    if isinstance(producto, Repuesto):
        costo_unitario = request.POST.get('costo_unitario_proveedor')
        cantidad = request.POST.get('cantidad_a_comprar')
        if costo_unitario in ('', None):
            producto.costo_unitario_proveedor = None
        else:
            producto.costo_unitario_proveedor = Decimal(costo_unitario)

        if cantidad in ('', None):
            producto.cantidad_a_comprar = 0
        else:
            producto.cantidad_a_comprar = int(cantidad)
    else:
        valor_total = request.POST.get('costo_compra_provedor_total')
        if valor_total in ('', None):
            producto.costo_compra_provedor_total = None
        else:
            producto.costo_compra_provedor_total = Decimal(valor_total)

    campos_numericos = {
        'costo_flete1': request.POST.get('costo_flete1'),
        'costo_aduana_extrangera': request.POST.get('costo_aduana_extrangera'),
        'costo_extra': request.POST.get('costo_extra'),
        'costo_aduana_paraguaya': request.POST.get('costo_aduana_paraguaya'),
        'costo_flete2': request.POST.get('costo_flete2'),
    }
    for field_name, value in campos_numericos.items():
        if value in ('', None):
            setattr(producto, field_name, None)
        else:
            setattr(producto, field_name, Decimal(value))

    producto.descripcion_costo_extra = request.POST.get('descripcion_costo_extra', '')

    campos_moneda = {
        'moneda_compra_proveedor': request.POST.get('moneda_compra_proveedor'),
        'moneda_flete1': request.POST.get('moneda_flete1'),
        'moneda_aduana_extrangera': request.POST.get('moneda_aduana_extrangera'),
        'moneda_costo_extra': request.POST.get('moneda_costo_extra'),
        'moneda_costo_aduana_paraguaya': request.POST.get('moneda_costo_aduana_paraguaya'),
        'moneda_costo_flete2': request.POST.get('moneda_costo_flete2'),
    }
    for field_name, value in campos_moneda.items():
        if value:
            setattr(producto, field_name, Moneda.objects.get(pk=value))
        else:
            setattr(producto, field_name, None)

    tasa = request.POST.get('tasa_aplicada')
    producto.tasa_aplicada = Decimal(tasa) if tasa else None
    producto.save()

@revisar_permiso('inventario.editar_vehiculo')
def editar_costos_vehiculo(request, vehiculo_id):
    """Vista para editar los costos de importación de un vehículo."""
    vehiculo = Vehiculo.objects.get(id=vehiculo_id)
    if request.method == 'POST':
        _actualizar_costos_importacion_desde_post(vehiculo, request)
        messages.success(request, 'Costos del vehículo actualizados correctamente.')
    return redirect('detalle_vehiculo', vehiculo_id=vehiculo_id)


@revisar_permiso('inventario.editar_repuesto')
def editar_costos_repuesto(request, repuesto_id):
    """Vista para editar los costos de importación de un repuesto."""
    repuesto = Repuesto.objects.get(id=repuesto_id)
    if request.method == 'POST':
        _actualizar_costos_importacion_desde_post(repuesto, request)
        messages.success(request, 'Costos del repuesto actualizados correctamente.')
    return redirect('detalle_repuesto', repuesto_id=repuesto_id)


@revisar_permiso('inventario.editar_vehiculo')
def editar_precio_vehiculo(request, vehiculo_id):
    """Vista para editar solo el precio de venta de un vehículo."""
    vehiculo = Vehiculo.objects.get(id=vehiculo_id)
    if request.method == 'POST':
        precio_venta = request.POST.get('precio_venta')
        if precio_venta:
            try:
                vehiculo.precio_venta = Decimal(precio_venta)
                vehiculo.save(update_fields=['precio_venta'])
                messages.success(request, 'Precio de venta actualizado correctamente.')
            except (ValueError, InvalidOperation):
                messages.error(request, 'El precio ingresado no es válido.')
    return redirect('detalle_vehiculo', vehiculo_id=vehiculo_id)


@revisar_permiso('inventario.editar_repuesto')
def editar_precio_repuesto(request, repuesto_id):
    """Vista para editar solo el precio de venta de un repuesto."""
    repuesto = Repuesto.objects.get(id=repuesto_id)
    if request.method == 'POST':
        precio_venta = request.POST.get('precio_venta')
        if precio_venta:
            try:
                repuesto.precio_venta = Decimal(precio_venta)
                repuesto.save(update_fields=['precio_venta'])
                messages.success(request, 'Precio de venta actualizado correctamente.')
            except (ValueError, InvalidOperation):
                messages.error(request, 'El precio ingresado no es válido.')
    return redirect('detalle_repuesto', repuesto_id=repuesto_id)


# --------------------------------------------------------------------------
# Vistas para la gestión de Repuestos
# --------------------------------------------------------------------------

@revisar_permiso('inventario.agregar_repuesto')
def agregar_repuesto(request):
    """Vista para agregar un nuevo repuesto al inventario."""
    if request.method == 'POST':
        form = RepuestoForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            return redirect('lista_repuestos')
    else:
        proveedor_id = request.GET.get('proveedor')

        initial = {'estado': 'disponible'}
        if proveedor_id:
            initial['proveedor'] = int(proveedor_id)
        form = RepuestoForm(initial=initial)
    return render(request, 'inventario/agregar_repuesto.html', {'form': form})


@revisar_permiso('inventario.agregar_repuesto')
def agregar_repuesto_proveedor(request):
    """Vista para registrar un repuesto encontrado para importación desde un proveedor."""
    if request.method == 'POST':
        form = RepuestoProveedorForm(request.POST, request.FILES)
        if form.is_valid():
            repuesto = form.save(commit=False)
            repuesto.tipo = 'repuesto'
            repuesto.estado = 'elegible_importacion'
            repuesto.costo_compra = repuesto.costo_unitario_proveedor or repuesto.costo_unitario or Decimal('0.00')
            repuesto.save()
            messages.success(request, 'Repuesto registrado correctamente para evaluación de importación.')
            proveedor_id = repuesto.proveedor_id
            if proveedor_id:
                return redirect('detalle_proveedor', pk=proveedor_id)
            return redirect('lista_repuestos')
    else:
        proveedor_id = request.GET.get('proveedor')
        initial = {'estado': 'elegible_importacion', 'tipo': 'repuesto', 'costo_compra': 0}
        if proveedor_id:
            initial['proveedor'] = int(proveedor_id)
        form = RepuestoProveedorForm(initial=initial)

    return render(request, 'inventario/agregar_repuesto_proveedor.html', {'form': form})

@revisar_permiso('inventario.listar_repuestos')
def lista_repuestos(request):
    """
    Catálogo de repuestos con las existencias acotadas a la sucursal del usuario.

    El catálogo (nombre, precio, compatibilidad) es global, pero las columnas de
    stock muestran solo los depósitos que el usuario puede consultar: los de su
    sucursal más los centrales. Así cada sucursal ve su propia existencia y, si
    el repuesto no está ahí, el detalle le indica en qué otra sucursal sí está
    para poder pedir una transferencia.
    """
    sucursal_actual = sucursal_de_usuario(request.user)
    puede_ver_todas = sucursal_actual is None

    # Solo un usuario sin sucursal asignada puede cambiar el alcance del listado.
    sucursal_param = request.GET.get('sucursal', '')
    sucursal_filtro = sucursal_actual
    if puede_ver_todas:
        if sucursal_param and sucursal_param != 'todas':
            sucursal_filtro = Sucursal.objects.filter(pk=sucursal_param).first()
        else:
            sucursal_filtro = None

    repuestos = anotar_stock_visible(
        Repuesto.objects.only(
            'id', 'nombre', 'codigo_repuesto', 'codigo_oem', 'precio_venta',
            'stock_actual', 'stock_minimo', 'compatibilidad', 'categoria__nombre',
        ).select_related('categoria'),
        usuario=request.user,
        sucursal_id=sucursal_filtro.pk if sucursal_filtro else None,
    ).order_by('nombre')

    # Capturar parámetros GET
    query = request.GET.get('search_query', '')
    categoria = request.GET.get('categoria', '')
    precio_min = request.GET.get('precio_min')
    precio_max = request.GET.get('precio_max')
    stock_min = request.GET.get('stock_min')
    solo_con_stock = request.GET.get('solo_con_stock') == '1'

    # Filtro de texto (Nombre, Código interno o Código OEM)
    if query:
        repuestos = repuestos.filter(
            models.Q(nombre__icontains=query) |
            models.Q(codigo_repuesto__icontains=query) |
            models.Q(codigo_oem__icontains=query)
        )

    # Filtro por Categoría exacta
    if categoria:
        repuestos = repuestos.filter(categoria_id=categoria)

    # Filtros de Rango de Precio
    if precio_min:
        repuestos = repuestos.filter(precio_venta__gte=precio_min)
    if precio_max:
        repuestos = repuestos.filter(precio_venta__lte=precio_max)

    # El stock mínimo se evalúa contra la existencia visible (mi sucursal + central),
    # no contra el espejo global del repuesto.
    if stock_min:
        repuestos = repuestos.filter(stock_sucursal__gte=stock_min)
    if solo_con_stock:
        repuestos = repuestos.filter(stock_sucursal__gt=0)

    totales = repuestos.aggregate(
        unidades=models.Sum('stock_sucursal'),
        reservadas=models.Sum('reservado_sucursal'),
    )
    total_unidades = totales['unidades'] or 0
    total_reservadas = totales['reservadas'] or 0

    # Obtener categorías activas para el select del template
    categorias_disponibles = CategoriaRepuesto.objects.filter(estado=True).order_by('nombre').only('id', 'nombre')

    return render(request, 'inventario/lista_repuestos.html', {
        'repuestos': repuestos,
        'categorias': categorias_disponibles,
        'total_repuestos': repuestos.count(),
        'total_unidades': total_unidades,
        'total_disponibles': total_unidades - total_reservadas,
        'sucursal_actual': sucursal_actual,
        'sucursal_filtro': sucursal_filtro,
        'puede_ver_todas': puede_ver_todas,
        'sucursales': Sucursal.objects.order_by('nombre') if puede_ver_todas else Sucursal.objects.none(),
        'solo_con_stock': solo_con_stock,
        'puede_configurar_repuestos': _tiene_permiso_inventario(request, 'configurar_repuestos'),
    })

@revisar_permiso('inventario.detallar_repuesto')
def detalle_repuesto(request, repuesto_id):
    """Detalle del repuesto con existencias por sucursal y acceso a transferencias."""
    repuesto = get_object_or_404(Repuesto, id=repuesto_id)
    monedas = Moneda.objects.all().order_by('codigo')
    pedido_abastecimiento = (
        repuesto.pedidos_abastecimiento.filter(tipo='abastecimiento')
        .exclude(estado__in=['completado', 'cancelado', 'rechazado'])
        .order_by('-fecha_pedido')
        .first()
    )

    sucursal_actual = sucursal_de_usuario(request.user)
    existencias = existencias_por_sucursal(repuesto, sucursal_actual)

    # Lo visible para el usuario: su sucursal más los depósitos centrales.
    if sucursal_actual is None:
        filas_visibles = existencias
    else:
        filas_visibles = [
            fila for fila in existencias
            if fila['es_mi_sucursal'] or fila['sucursal'] is None
        ]

    return render(
        request,
        'inventario/detalle_repuesto.html',
        {
            'repuesto': repuesto,
            'monedas': monedas,
            'pedido_abastecimiento': pedido_abastecimiento,
            'sucursal_actual': sucursal_actual,
            'existencias': existencias,
            'stock_visible': sum(fila['cantidad'] for fila in filas_visibles),
            'disponible_visible': sum(fila['disponible'] for fila in filas_visibles),
            'stock_total': sum(fila['cantidad'] for fila in existencias),
            'deposito_destino': deposito_de_sucursal(sucursal_actual),
        },
    )

@revisar_permiso('inventario.eliminar_repuesto')
def eliminar_repuesto(request, repuesto_id):
    repuesto = Repuesto.objects.get(id=repuesto_id)
    repuesto.delete()
    return redirect('lista_repuestos')

@revisar_permiso('inventario.editar_repuesto')
def editar_repuesto(request, repuesto_id):
    repuesto = Repuesto.objects.get(id=repuesto_id)
    if request.method == 'POST':
        form = RepuestoForm(request.POST, instance=repuesto)
        if form.is_valid():
            form.save()
            return redirect('detalle_repuesto', repuesto_id=repuesto.id)
    else:
        form = RepuestoForm(instance=repuesto)
    return render(request, 'inventario/editar_repuesto.html', {'form': form, 'repuesto': repuesto})

# --------------------------------------------------------------------------
# Vistas para la gestión de Categorías de Repuestos
# --------------------------------------------------------------------------

@revisar_permiso('inventario.listar_categorias_repuestos')
def lista_categorias_repuestos(request):
    """Listado de categorías con búsqueda y filtros por nivel y estado."""
    categorias = CategoriaRepuesto.objects.select_related('padre')

    query = request.GET.get('search_query', '')
    if query:
        categorias = categorias.filter(nombre__icontains=query)

    padre_id = request.GET.get('padre', '')
    if padre_id:
        categorias = categorias.filter(padre_id=padre_id)

    solo_raices = request.GET.get('raices') == '1'
    if solo_raices:
        categorias = categorias.filter(padre__isnull=True)

    estado = request.GET.get('estado', '')
    if estado in ('activo', 'inactivo'):
        categorias = categorias.filter(estado=(estado == 'activo'))

    return render(request, 'inventario/lista_categorias_repuestos.html', {
        'categorias': categorias,
        'query': query,
        'padre': padre_id,
        'solo_raices': solo_raices,
        'estado': estado,
        'niveles': CategoriaRepuesto.objects.filter(estado=True).order_by('nombre'),
    })


@revisar_permiso('inventario.agregar_categoria_repuesto')
def agregar_categoria_repuesto(request):
    if request.method == 'POST':
        form = CategoriaRepuestoForm(request.POST)
        if form.is_valid():
            categoria = form.save()
            messages.success(request, 'Categoría registrada correctamente.')
            return redirect('detalle_categoria_repuesto', categoria_id=categoria.id)
    else:
        # Se puede llegar desde el detalle de una categoría para colgar una subcategoría.
        padre_id = request.GET.get('padre')
        initial = {}
        if padre_id:
            padre = CategoriaRepuesto.objects.filter(pk=padre_id, estado=True).first()
            if padre:
                initial['padre'] = padre
        form = CategoriaRepuestoForm(initial=initial)
    return render(request, 'inventario/agregar_categoria_repuesto.html', {'form': form})


@revisar_permiso('inventario.detallar_categoria_repuesto')
def detalle_categoria_repuesto(request, categoria_id):
    categoria = get_object_or_404(
        CategoriaRepuesto.objects.select_related('padre'), pk=categoria_id)
    return render(request, 'inventario/detalle_categoria_repuesto.html', {
        'categoria': categoria,
        'subcategorias': categoria.subcategorias.all(),
        'repuestos': categoria.repuesto_set.select_related('proveedor')[:50],
    })


@revisar_permiso('inventario.editar_categoria_repuesto')
def editar_categoria_repuesto(request, categoria_id):
    categoria = get_object_or_404(CategoriaRepuesto, pk=categoria_id)
    if request.method == 'POST':
        form = CategoriaRepuestoForm(request.POST, instance=categoria)
        if form.is_valid():
            form.save()
            messages.success(request, 'Categoría actualizada correctamente.')
            return redirect('detalle_categoria_repuesto', categoria_id=categoria.id)
    else:
        form = CategoriaRepuestoForm(instance=categoria)
    return render(request, 'inventario/editar_categoria_repuesto.html', {
        'form': form,
        'categoria': categoria,
    })


@revisar_permiso('inventario.cambiar_estado_categoria_repuesto')
def cambiar_estado_categoria_repuesto(request, categoria_id):
    """Activa o inactiva una categoría (no la borra)."""
    categoria = get_object_or_404(CategoriaRepuesto, pk=categoria_id)
    if request.method != 'POST':
        return redirect('detalle_categoria_repuesto', categoria_id=categoria.id)

    if categoria.estado:
        categoria.inactivar()
        messages.success(request, 'Categoría inactivada.')
    else:
        categoria.activar()
        messages.success(request, 'Categoría activada.')
    return redirect('detalle_categoria_repuesto', categoria_id=categoria.id)


@revisar_permiso('inventario.eliminar_categoria_repuesto')
def eliminar_categoria_repuesto(request, categoria_id):
    categoria = get_object_or_404(CategoriaRepuesto, pk=categoria_id)
    if categoria.eliminable():
        categoria.delete()
        messages.success(request, 'Categoría eliminada.')
    else:
        if categoria.subcategorias.exists():
            messages.error(
                request,
                'No se puede eliminar la categoría porque tiene subcategorías asociadas.',
            )
        else:
            messages.error(
                request,
                'No se puede eliminar la categoría porque tiene repuestos asociados.',
            )
    return redirect('lista_categorias_repuestos')

# --------------------------------------------------------------------------
# Vistas para la gestión de Talleres
# --------------------------------------------------------------------------

@revisar_permiso('inventario.listar_talleres')
def lista_talleres(request):
    """Listado de talleres con búsqueda y filtro por sucursal y estado."""
    talleres = Taller.objects.select_related('sucursal', 'encargado')

    query = request.GET.get('search_query', '')
    if query:
        talleres = talleres.filter(
            models.Q(nombre__icontains=query)
            | models.Q(direccion__icontains=query)
            | models.Q(encargado__nombre__icontains=query)
        )

    sucursal_id = request.GET.get('sucursal', '')
    if sucursal_id == 'independiente':
        talleres = talleres.filter(sucursal__isnull=True)
    elif sucursal_id:
        talleres = talleres.filter(sucursal_id=sucursal_id)

    estado = request.GET.get('estado', '')
    if estado in ('activo', 'inactivo'):
        talleres = talleres.filter(activo=(estado == 'activo'))

    return render(request, 'inventario/lista_talleres.html', {
        'talleres': talleres,
        'sucursales': Sucursal.objects.all().order_by('nombre'),
        'query': query,
        'sucursal': sucursal_id,
        'estado': estado,
    })


@revisar_permiso('inventario.agregar_taller')
def agregar_taller(request):
    if request.method == 'POST':
        form = TallerForm(request.POST)
        if form.is_valid():
            taller = form.save(commit=False)
            taller.usuario_creado = request.user
            taller.save()
            messages.success(request, 'Taller registrado correctamente.')
            return redirect('detalle_taller', taller_id=taller.id)
    else:
        form = TallerForm()
    return render(request, 'inventario/agregar_taller.html', {'form': form})


@revisar_permiso('inventario.detallar_taller')
def detalle_taller(request, taller_id):
    taller = get_object_or_404(Taller.objects.select_related('sucursal', 'encargado'), pk=taller_id)
    mantenimientos = taller.mantenimientos.select_related('vehiculo').order_by('-fecha_mantenimiento')[:10]
    return render(request, 'inventario/detalle_taller.html', {
        'taller': taller,
        'mantenimientos': mantenimientos,
    })


@revisar_permiso('inventario.editar_taller')
def editar_taller(request, taller_id):
    taller = get_object_or_404(Taller, pk=taller_id)
    if request.method == 'POST':
        form = TallerForm(request.POST, instance=taller)
        if form.is_valid():
            taller = form.save(commit=False)
            taller.usuario_modifico = request.user
            taller.save()
            messages.success(request, 'Taller actualizado correctamente.')
            return redirect('detalle_taller', taller_id=taller.id)
    else:
        form = TallerForm(instance=taller)
    return render(request, 'inventario/editar_taller.html', {'form': form, 'taller': taller})


@revisar_permiso('inventario.cambiar_estado_taller')
def cambiar_estado_taller(request, taller_id):
    """Activa o inactiva un taller (no lo borra)."""
    taller = get_object_or_404(Taller, pk=taller_id)
    if request.method != 'POST':
        return redirect('detalle_taller', taller_id=taller.id)

    if taller.activo:
        taller.inactivar()
        messages.success(request, 'Taller inactivado.')
    else:
        taller.activar()
        messages.success(request, 'Taller activado.')
    return redirect('detalle_taller', taller_id=taller.id)


@revisar_permiso('inventario.eliminar_taller')
def eliminar_taller(request, taller_id):
    taller = get_object_or_404(Taller, pk=taller_id)
    if request.method == 'POST':
        if taller.eliminable():
            taller.delete()
            messages.success(request, 'Taller eliminado.')
            return redirect('lista_talleres')
        messages.error(request, 'No se puede eliminar el taller porque tiene mantenimientos asociados.')
        return redirect('detalle_taller', taller_id=taller.id)
    return render(request, 'inventario/eliminar_taller.html', {'taller': taller})


# --------------------------------------------------------------------------
# Vistas para la gestión de Mantenimientos
# --------------------------------------------------------------------------

@revisar_permiso('inventario.agregar_mantenimiento')
def agregar_mantenimiento(request):
    if request.method == 'POST':
        form = MantenimientoForm(request.POST)
        formset = MantenimientoRepuestoFormSet(request.POST)
        if form.is_valid() and formset.is_valid():
            mantenimiento = form.save(commit=False)
            if mantenimiento.taller_id is None:
                mantenimiento.taller = Taller.objects.get_or_create(
                    nombre='General', sucursal=None, defaults={'activo': True})[0]
            mantenimiento.save()
            formset.instance = mantenimiento
            formset.save()
            # El costo total se recalcula con las líneas ya guardadas.
            mantenimiento.save()
            messages.success(request, 'Mantenimiento registrado correctamente.')
            return redirect('detalle_mantenimiento', mantenimiento_id=mantenimiento.id)
    else:
        form = MantenimientoForm(initial={'taller': Taller.objects.filter(nombre='General', sucursal__isnull=True).first()})
        formset = MantenimientoRepuestoFormSet()
    return render(request, 'inventario/agregar_mantenimiento.html', {
        'form': form,
        'formset': formset,
    })

@revisar_permiso('inventario.listar_mantenimientos')
def lista_mantenimientos(request):
    """Vista mejorada para ver la lista de mantenimientos con filtros avanzados."""
    mantenimientos = MantenimientoVehiculo.objects.all().select_related('vehiculo', 'taller')

    # Capturar parámetros GET
    query = request.GET.get('search_query', '')
    vehiculo = request.GET.get('vehiculo', '')
    taller = request.GET.get('taller', '')
    estado = request.GET.get('estado', '')
    fecha_desde = request.GET.get('fecha_desde')
    fecha_hasta = request.GET.get('fecha_hasta')
    costo_min = request.GET.get('costo_min')
    costo_max = request.GET.get('costo_max')

    # Filtro de texto (Descripción)
    if query:
        mantenimientos = mantenimientos.filter(
            models.Q(descripcion__icontains=query) |
            models.Q(observaciones__icontains=query)
        )

    # Filtro por Vehículo
    if vehiculo:
        mantenimientos = mantenimientos.filter(vehiculo_id=vehiculo)

    # Filtro por Taller
    if taller in ('general', 'sin_taller'):
        if taller == 'general':
            mantenimientos = mantenimientos.filter(taller__nombre='General', taller__sucursal__isnull=True)
        else:
            mantenimientos = mantenimientos.filter(taller__isnull=True)
    elif taller:
        mantenimientos = mantenimientos.filter(taller_id=taller)

    # Filtro por Estado del Mantenimiento
    if estado:
        mantenimientos = mantenimientos.filter(estado=estado)

    # Filtros de Fecha
    if fecha_desde:
        mantenimientos = mantenimientos.filter(fecha_mantenimiento__gte=fecha_desde)
    if fecha_hasta:
        mantenimientos = mantenimientos.filter(fecha_mantenimiento__lte=fecha_hasta)

    # Filtros de Costo
    if costo_min:
        mantenimientos = mantenimientos.filter(costo__gte=costo_min)
    if costo_max:
        mantenimientos = mantenimientos.filter(costo__lte=costo_max)

    # Obtener listas para los filtros
    vehiculos_disponibles = Vehiculo.objects.all()
    talleres_disponibles = Taller.objects.filter(activo=True).order_by('nombre')
    estados_disponibles = MantenimientoVehiculo.Estado.choices

    return render(request, 'inventario/lista_mantenimientos.html', {
        'mantenimientos': mantenimientos,
        'vehiculos': vehiculos_disponibles,
        'talleres': talleres_disponibles,
        'estados_mantenimiento': estados_disponibles,
        'query': query,
        'vehiculo': vehiculo,
        'taller': taller,
        'estado': estado,
        'fecha_desde': fecha_desde,
        'fecha_hasta': fecha_hasta,
        'costo_min': costo_min,
        'costo_max': costo_max,
        'puede_configurar_talleres': _tiene_permiso_inventario(request, 'listar_talleres'),
        'total_en_proceso': MantenimientoVehiculo.objects.filter(
            estado=MantenimientoVehiculo.Estado.EN_PROCESO).count(),
        'total_finalizados': MantenimientoVehiculo.objects.filter(
            estado=MantenimientoVehiculo.Estado.FINALIZADO).count(),
        'costo_promedio': MantenimientoVehiculo.objects.aggregate(
            promedio=Avg('costo'))['promedio'] or 0,
    })

@revisar_permiso('inventario.detallar_mantenimiento')
def detalle_mantenimiento(request, mantenimiento_id):
    mantenimiento = get_object_or_404(
        MantenimientoVehiculo.objects.select_related('vehiculo', 'deposito'),
        pk=mantenimiento_id,
    )
    lineas = mantenimiento.repuestos.select_related('repuesto').all()
    return render(request, 'inventario/detalle_mantenimiento.html', {
        'mantenimiento': mantenimiento,
        'lineas': lineas,
        'transiciones': mantenimiento.transiciones_posibles(),
        'estados': MantenimientoVehiculo.Estado.choices,
    })

@revisar_permiso('inventario.eliminar_mantenimiento')
def eliminar_mantenimiento(request, mantenimiento_id):
    mantenimiento = get_object_or_404(MantenimientoVehiculo, pk=mantenimiento_id)

    if mantenimiento.stock_descontado:
        # Los movimientos de stock son inmutables: borrar el mantenimiento
        # dejaría el inventario descontado sin trazabilidad.
        messages.error(
            request,
            'Este mantenimiento ya descontó stock del inventario: no se puede eliminar.',
        )
        return redirect('detalle_mantenimiento', mantenimiento_id=mantenimiento.id)

    mantenimiento.delete()
    messages.success(request, 'Mantenimiento eliminado.')
    return redirect('lista_mantenimientos')

@revisar_permiso('inventario.editar_mantenimiento')
def editar_mantenimiento(request, mantenimiento_id):
    mantenimiento = get_object_or_404(MantenimientoVehiculo, pk=mantenimiento_id)

    if request.method == 'POST':
        form = MantenimientoForm(request.POST, instance=mantenimiento)
        formset = MantenimientoRepuestoFormSet(request.POST, instance=mantenimiento)
        if form.is_valid() and formset.is_valid():
            form.save()
            formset.save()
            # El costo total se recalcula con las líneas ya guardadas.
            mantenimiento.save()
            messages.success(request, 'Mantenimiento actualizado correctamente.')
            return redirect('detalle_mantenimiento', mantenimiento_id=mantenimiento.id)
    else:
        form = MantenimientoForm(instance=mantenimiento)
        formset = MantenimientoRepuestoFormSet(instance=mantenimiento)

    return render(request, 'inventario/editar_mantenimiento.html', {
        'form': form,
        'formset': formset,
        'mantenimiento': mantenimiento,
    })


@revisar_permiso('inventario.cambiar_estado_mantenimiento')
def cambiar_estado_mantenimiento(request, mantenimiento_id):
    """Cambia el estado del mantenimiento siguiendo las transiciones."""
    mantenimiento = get_object_or_404(MantenimientoVehiculo, pk=mantenimiento_id)

    if request.method != 'POST':
        return redirect('detalle_mantenimiento', mantenimiento_id=mantenimiento.id)

    nuevo_estado = (request.POST.get('estado') or '').strip()
    try:
        mantenimiento.cambiar_estado(nuevo_estado, usuario=request.user, nota='Taller')
        messages.success(
            request,
            f'El mantenimiento pasó a {mantenimiento.get_estado_display().lower()}.'
        )
    except (ValidationError, TransicionInvalida) as exc:
        messages.error(request, ' '.join(getattr(exc, 'messages', [str(exc)])))
    return redirect('detalle_mantenimiento', mantenimiento_id=mantenimiento.id)

# --------------------------------------------------------------------------
# Vistas para la gestión de Depósitos
# --------------------------------------------------------------------------

@revisar_permiso('inventario.agregar_deposito')
def agregar_deposito(request):
    if request.method == 'POST':
        form = DepositoForm(request.POST, usuario=request.user)
        if form.is_valid():
            try:
                deposito = form.save()
            except ValidationError as exc:
                messages.error(request, ' '.join(getattr(exc, 'messages', [str(exc)])))
                return render(request, 'inventario/agregar_deposito.html', {'form': form})
            messages.success(request, f'Depósito «{deposito.nombre}» registrado correctamente.')
            return redirect('detalle_deposito', deposito_id=deposito.id)
    else:
        form = DepositoForm(usuario=request.user)
    return render(request, 'inventario/agregar_deposito.html', {'form': form})

@revisar_permiso('inventario.listar_depositos')
def lista_depositos(request):
    """Listado de depósitos con su sucursal y el stock que alojan.

    Filtra por visibilidad de sucursal (propia + centrales) salvo que el
    usuario no tenga restricción (admin sin empleado/superusuario).
    """
    visibles = depositos_visibles(usuario=request.user)
    depositos = (
        visibles
        .select_related('sucursal')
        .annotate(
            total_fisico=models.Sum('stocks__cantidad'),
            total_reservado=models.Sum('stocks__reservado'),
            total_repuestos=models.Count('stocks', distinct=True),
        )
        .order_by('sucursal__nombre', 'nombre')
    )

    # Capturar parámetros GET
    query = request.GET.get('search_query', '')
    capacidad_min = request.GET.get('capacidad_min')
    capacidad_max = request.GET.get('capacidad_max')
    sucursal_filtro = request.GET.get('sucursal', '')

    # Filtro de texto (Nombre, Código, Ubicación o Sucursal)
    if query:
        depositos = depositos.filter(
            models.Q(nombre__icontains=query) |
            models.Q(codigo__icontains=query) |
            models.Q(ubicacion__icontains=query) |
            models.Q(sucursal__nombre__icontains=query)
        )

    # Filtros de Rango de Capacidad
    if capacidad_min:
        depositos = depositos.filter(capacidad_maxima__gte=capacidad_min)
    if capacidad_max:
        depositos = depositos.filter(capacidad_maxima__lte=capacidad_max)

    # Filtro por sucursal (incluye el caso de los depósitos centrales)
    if sucursal_filtro == 'central':
        depositos = depositos.filter(sucursal__isnull=True)
    elif sucursal_filtro:
        depositos = depositos.filter(sucursal_id=sucursal_filtro)

    todos = visibles
    totales = todos.aggregate(
        fisico=models.Sum('stocks__cantidad'),
        reservado=models.Sum('stocks__reservado'),
    )
    resumen = {
        'total': todos.count(),
        'activos': todos.filter(activo=True).count(),
        'centrales': todos.filter(sucursal__isnull=True).count(),
        'con_sucursal': todos.filter(sucursal__isnull=False).count(),
        'fisico': totales['fisico'] or 0,
        'reservado': totales['reservado'] or 0,
    }
    resumen['disponible'] = resumen['fisico'] - resumen['reservado']

    return render(request, 'inventario/lista_depositos.html', {
        'depositos': depositos,
        'query': query,
        'capacidad_min': capacidad_min,
        'capacidad_max': capacidad_max,
        'sucursal_filtro': sucursal_filtro,
        'sucursales': Sucursal.objects.order_by('nombre'),
        'resumen': resumen,
    })

@revisar_permiso('inventario.detallar_deposito')
def detalle_deposito(request, deposito_id):
    """Detalle del depósito con su sucursal y el inventario que contiene."""
    deposito = get_object_or_404(
        depositos_visibles(usuario=request.user).select_related('sucursal'),
        id=deposito_id,
    )
    stocks = (
        deposito.stocks
        .select_related('repuesto', 'repuesto__categoria')
        .order_by('repuesto__nombre')
    )
    totales = stocks.aggregate(
        fisico=models.Sum('cantidad'),
        reservado=models.Sum('reservado'),
    )
    fisico = totales['fisico'] or 0
    reservado = totales['reservado'] or 0

    return render(request, 'inventario/detalle_deposito.html', {
        'deposito': deposito,
        'stocks': stocks,
        'fisico': fisico,
        'reservado': reservado,
        'disponible': fisico - reservado,
        'total_repuestos': stocks.count(),
    })

@revisar_permiso('inventario.eliminar_deposito')
def eliminar_deposito(request, deposito_id):
    """Confirma y elimina un depósito. La baja se hace siempre por POST."""
    deposito = get_object_or_404(depositos_visibles(usuario=request.user), id=deposito_id)

    if request.method != 'POST':
        # GET muestra la confirmación; nunca borra (defensa CSRF).
        return render(request, 'inventario/eliminar_deposito.html', {'deposito': deposito})

    nombre = deposito.nombre
    if deposito.eliminarable():
        try:
            deposito.delete()
            messages.success(request, f'Depósito «{nombre}» eliminado.')
        except ProtectedError:
            messages.error(request, 'No se puede eliminar este depósito porque tiene movimientos o reservas asociados.')
    else:
        messages.error(request, 'No se puede eliminar este depósito porque tiene existencias registradas.')
    return redirect('lista_depositos')

@revisar_permiso('inventario.editar_deposito')
def editar_deposito(request, deposito_id):
    deposito = get_object_or_404(depositos_visibles(usuario=request.user), id=deposito_id)
    if request.method == 'POST':
        form = DepositoForm(request.POST, instance=deposito, usuario=request.user)
        if form.is_valid():
            try:
                form.save()
            except ValidationError as exc:
                messages.error(request, ' '.join(getattr(exc, 'messages', [str(exc)])))
                return render(request, 'inventario/editar_deposito.html', {'form': form, 'deposito': deposito})
            messages.success(request, f'Depósito «{deposito.nombre}» actualizado correctamente.')
            return redirect('detalle_deposito', deposito_id=deposito.id)
    else:
        form = DepositoForm(instance=deposito, usuario=request.user)
    return render(request, 'inventario/editar_deposito.html', {'form': form, 'deposito': deposito})


@revisar_permiso('inventario.transferir_stock')
def transferir_stock(request):
    """
    Registra una transferencia de stock entre depósitos.

    El origen se limita a los depósitos visibles para el usuario (su sucursal y
    los centrales) y el destino a los de su sucursal. La operación real la hace
    `inventario.services.transferir`, que genera las dos patas del movimiento y
    mantiene sincronizado el espejo del repuesto.
    """
    sucursal_actual = sucursal_de_usuario(request.user)
    datos = request.POST if request.method == 'POST' else request.GET
    initial = {
        'repuesto': datos.get('repuesto') or None,
        'deposito_origen': datos.get('origen') or None,
        'deposito_destino': datos.get('destino') or None,
    }

    if request.method == 'POST':
        form = TransferenciaStockForm(request.POST, usuario=request.user)
        if form.is_valid():
            repuesto = form.cleaned_data['repuesto']
            try:
                transferir(
                    repuesto,
                    form.cleaned_data['cantidad'],
                    deposito_origen=form.cleaned_data['deposito_origen'],
                    deposito_destino=form.cleaned_data['deposito_destino'],
                    motivo=form.cleaned_data.get('motivo') or 'Transferencia entre sucursales',
                    usuario=request.user,
                )
            except ValidationError as error:
                form.add_error(None, error)
            else:
                messages.success(
                    request,
                    'Transferencia registrada: '
                    f'{form.cleaned_data["cantidad"]} unidad(es) de {repuesto.nombre} '
                    f'desde {form.cleaned_data["deposito_origen"]} '
                    f'hacia {form.cleaned_data["deposito_destino"]}.',
                )
                return redirect('detalle_repuesto', repuesto_id=repuesto.id)
    else:
        form = TransferenciaStockForm(initial=initial, usuario=request.user)

    return render(request, 'inventario/transferir_stock.html', {
        'form': form,
        'sucursal_actual': sucursal_actual,
        'depositos_visibles': depositos_visibles(usuario=request.user).order_by('nombre'),
    })


# --------------------------------------------------------------------------
# Vistas para la gestión de Unidades de Medida
# --------------------------------------------------------------------------

@revisar_permiso('inventario.agregar_unidad_medida')
def agregar_unidad_medida(request):
    if request.method == 'POST':
        form = UnidadMedidaForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect('lista_unidades_medida')  # Redirige a la lista de unidades de medida (debes crear esta vista y url)
    else:
        form = UnidadMedidaForm()
    return render(request, 'inventario/agregar_unidad_medida.html', {'form': form})

@revisar_permiso('inventario.listar_unidades_medida')
def lista_unidades_medida(request):
    """Vista mejorada para ver la lista de unidades de medida con filtros avanzados."""
    unidades_medida = UnidadMedida.objects.all()

    # Capturar parámetros GET
    query = request.GET.get('search_query', '')

    # Filtro de texto (Nombre o Abreviatura)
    if query:
        unidades_medida = unidades_medida.filter(
            models.Q(nombre__icontains=query) | models.Q(abreviatura__icontains=query)
        )

    return render(request, 'inventario/lista_unidades_medida.html', {
        'unidades_medida': unidades_medida,
        'query': query
    })

@revisar_permiso('inventario.detallar_unidad_medida')
def detalle_unidad_medida(request, unidad_id):
    unidad = UnidadMedida.objects.get(id=unidad_id)
    return render(request, 'inventario/detalle_unidad_medida.html', {'unidad': unidad})

@revisar_permiso('inventario.eliminar_unidad_medida')
def eliminar_unidad_medida(request, unidad_id):
    unidad = UnidadMedida.objects.get(id=unidad_id)
    if unidad.eliminable():
        unidad.delete()
    else:
        messages.error(request, 'No se puede eliminar esta unidad de medida porque tiene repuestos asociados.')
    return redirect('lista_unidades_medida')

@revisar_permiso('inventario.editar_unidad_medida')
def editar_unidad_medida(request, unidad_id):
    unidad = UnidadMedida.objects.get(id=unidad_id)
    if request.method == 'POST':
        form = UnidadMedidaForm(request.POST, instance=unidad)
        if form.is_valid():
            form.save()
            return redirect('detalle_unidad_medida', unidad_id=unidad.id)
    else:
        form = UnidadMedidaForm(instance=unidad)
    return render(request, 'inventario/editar_unidad_medida.html', {'form': form, 'unidad': unidad})

# --------------------------------------------------------------------------
# Vistas para la gestión de Marcas de Vehículos
# --------------------------------------------------------------------------

def _estado_catalogo_vehiculos(request):
    """Normaliza `?estado=` de los catálogos (`activo`, `inactivo` o sin filtro)."""
    estado = (request.GET.get('estado') or '').strip().lower()
    return estado if estado in {'activo', 'inactivo'} else ''


def _filtrar_catalogo_vehiculos_por_estado(queryset, estado):
    """Aplica el filtro booleano de estado a un catálogo de vehículos."""
    if estado:
        return queryset.filter(estado=(estado == 'activo'))
    return queryset


def _cambiar_estado_catalogo(request, modelo, objeto_id, nombre_lista, mensaje_activar, mensaje_inactivar):
    """Activa o inactiva un catálogo sin borrarlo; solo acepta POST.

    Los filtros de la lista viajan en la query string del `action` del
    formulario, así que se conservan al volver después del cambio.
    """
    objeto = get_object_or_404(modelo, pk=objeto_id)
    if request.method != 'POST':
        return redirect(nombre_lista)

    if objeto.estado:
        objeto.inactivar()
        messages.success(request, mensaje_inactivar)
    else:
        objeto.activar()
        messages.success(request, mensaje_activar)

    respuesta = redirect(nombre_lista)
    if request.GET.urlencode():
        respuesta['Location'] += '?' + request.GET.urlencode()
    return respuesta


@revisar_permiso('inventario.cambiar_estado_marcas_vehiculos')
def cambiar_estado_marca_vehiculo(request, marca_id):
    """Activa o inactiva una marca (no la borra)."""
    return _cambiar_estado_catalogo(
        request, MarcaVehiculo, marca_id, 'lista_marcas_vehiculos',
        'Marca activada.', 'Marca inactivada.',
    )


@revisar_permiso('inventario.cambiar_estado_tipos_vehiculos')
def cambiar_estado_tipo_vehiculo(request, tipo_id):
    """Activa o inactiva un tipo de vehículo (no lo borra)."""
    return _cambiar_estado_catalogo(
        request, TipoVehiculo, tipo_id, 'lista_tipos_vehiculos',
        'Tipo de vehículo activado.', 'Tipo de vehículo inactivado.',
    )


@revisar_permiso('inventario.cambiar_estado_modelos_vehiculos')
def cambiar_estado_modelo_vehiculo(request, modelo_id):
    """Activa o inactiva un modelo (no lo borra)."""
    return _cambiar_estado_catalogo(
        request, ModeloVehiculo, modelo_id, 'lista_modelos_vehiculos',
        'Modelo activado.', 'Modelo inactivado.',
    )


@revisar_permiso('inventario.cambiar_estado_tipos_transmision')
def cambiar_estado_tipo_transmision(request, tipo_id):
    """Activa o inactiva un tipo de transmisión (no lo borra)."""
    return _cambiar_estado_catalogo(
        request, TipoTransmision, tipo_id, 'lista_tipos_transmision',
        'Tipo de transmisión activado.', 'Tipo de transmisión inactivado.',
    )


@revisar_permiso('inventario.agregar_marcas_vehiculos')
def agregar_marca_vehiculo(request):
    if request.method == 'POST':
        form = MarcaVehiculoForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect('lista_marcas_vehiculos')
    else:
        form = MarcaVehiculoForm()
    return render(request, 'inventario/agregar_marca_vehiculo.html', {'form': form})

@revisar_permiso('inventario.listar_marcas_vehiculos')
def lista_marcas_vehiculos(request):
    marcas = MarcaVehiculo.objects.all()
    query = request.GET.get('search_query', '')
    estado = _estado_catalogo_vehiculos(request)
    if query:
        marcas = marcas.filter(nombre__icontains=query)
    marcas = _filtrar_catalogo_vehiculos_por_estado(marcas, estado)
    return render(request, 'inventario/lista_marcas_vehiculos.html', {
        'marcas': marcas,
        'query': query,
        'estado': estado,
    })

@revisar_permiso('inventario.detallar_marcas_vehiculos')
def detalle_marca_vehiculo(request, marca_id):
    marca = MarcaVehiculo.objects.get(id=marca_id)
    return render(request, 'inventario/detalle_marca_vehiculo.html', {'marca': marca})

@revisar_permiso('inventario.editar_marcas_vehiculos')
def editar_marca_vehiculo(request, marca_id):
    marca = MarcaVehiculo.objects.get(id=marca_id)
    if request.method == 'POST':
        form = MarcaVehiculoForm(request.POST, instance=marca)
        if form.is_valid():
            form.save()
            return redirect('detalle_marca_vehiculo', marca_id=marca.id)
    else:
        form = MarcaVehiculoForm(instance=marca)
    return render(request, 'inventario/editar_marca_vehiculo.html', {'form': form, 'marca': marca})

@revisar_permiso('inventario.eliminar_marcas_vehiculos')
def eliminar_marca_vehiculo(request, marca_id):
    marca = MarcaVehiculo.objects.get(id=marca_id)
    if marca.eliminable():
        marca.delete()
    else:
        messages.error(request, 'No se puede eliminar esta marca de vehículo porque tiene modelos asociados.')
    return redirect('lista_marcas_vehiculos')

# --------------------------------------------------------------------------
# Vistas para la gestión de Tipos de Vehículos
# --------------------------------------------------------------------------

@revisar_permiso('inventario.agregar_tipos_vehiculos')
def agregar_tipo_vehiculo(request):
    if request.method == 'POST':
        form = TipoVehiculoForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect('lista_tipos_vehiculos')
    else:
        form = TipoVehiculoForm()
    return render(request, 'inventario/agregar_tipo_vehiculo.html', {'form': form})

@revisar_permiso('inventario.listar_tipos_vehiculos')
def lista_tipos_vehiculos(request):
    tipos = TipoVehiculo.objects.all()
    query = request.GET.get('search_query', '')
    estado = _estado_catalogo_vehiculos(request)
    if query:
        tipos = tipos.filter(nombre__icontains=query)
    tipos = _filtrar_catalogo_vehiculos_por_estado(tipos, estado)
    return render(request, 'inventario/lista_tipos_vehiculos.html', {
        'tipos': tipos,
        'query': query,
        'estado': estado,
    })

@revisar_permiso('inventario.detallar_tipos_vehiculos')
def detalle_tipo_vehiculo(request, tipo_id):
    tipo = TipoVehiculo.objects.get(id=tipo_id)
    return render(request, 'inventario/detalle_tipo_vehiculo.html', {'tipo': tipo})

@revisar_permiso('inventario.editar_tipos_vehiculos')
def editar_tipo_vehiculo(request, tipo_id):
    tipo = TipoVehiculo.objects.get(id=tipo_id)
    if request.method == 'POST':
        form = TipoVehiculoForm(request.POST, instance=tipo)
        if form.is_valid():
            form.save()
            return redirect('detalle_tipo_vehiculo', tipo_id=tipo.id)
    else:
        form = TipoVehiculoForm(instance=tipo)
    return render(request, 'inventario/editar_tipo_vehiculo.html', {'form': form, 'tipo': tipo})

@revisar_permiso('inventario.eliminar_tipos_vehiculos')
def eliminar_tipo_vehiculo(request, tipo_id):
    tipo = TipoVehiculo.objects.get(id=tipo_id)
    if tipo.eliminable:
        tipo.delete()
    else:
        messages.error(request, 'No se puede eliminar este tipo de vehículo porque tiene modelos asociados.')
    return redirect('lista_tipos_vehiculos')

# --------------------------------------------------------------------------
# Vistas para la gestión de Tipos de Transmisión
# --------------------------------------------------------------------------

@revisar_permiso('inventario.agregar_tipos_transmision')
def agregar_tipo_transmision(request):
    if request.method == 'POST':
        form = TipoTransmisionForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect('lista_tipos_transmision')
    else:
        form = TipoTransmisionForm()
    return render(request, 'inventario/agregar_tipo_transmision.html', {'form': form})

@revisar_permiso('inventario.listar_tipos_transmision')
def lista_tipos_transmision(request):
    tipos = TipoTransmision.objects.all()
    query = request.GET.get('search_query', '')
    estado = _estado_catalogo_vehiculos(request)
    if query:
        tipos = tipos.filter(nombre__icontains=query)
    tipos = _filtrar_catalogo_vehiculos_por_estado(tipos, estado)
    return render(request, 'inventario/lista_tipos_transmision.html', {
        'tipos': tipos,
        'query': query,
        'estado': estado,
    })

@revisar_permiso('inventario.detallar_tipos_transmision')
def detalle_tipo_transmision(request, tipo_id):
    tipo = TipoTransmision.objects.get(id=tipo_id)
    return render(request, 'inventario/detalle_tipo_transmision.html', {'tipo': tipo})

@revisar_permiso('inventario.editar_tipos_transmision')
def editar_tipo_transmision(request, tipo_id):
    tipo = TipoTransmision.objects.get(id=tipo_id)
    if request.method == 'POST':
        form = TipoTransmisionForm(request.POST, instance=tipo)
        if form.is_valid():
            form.save()
            return redirect('detalle_tipo_transmision', tipo_id=tipo.id)
    else:
        form = TipoTransmisionForm(instance=tipo)
    return render(request, 'inventario/editar_tipo_transmision.html', {'form': form, 'tipo': tipo})

@revisar_permiso('inventario.eliminar_tipos_transmision')
def eliminar_tipo_transmision(request, tipo_id):
    tipo = TipoTransmision.objects.get(id=tipo_id)
    if tipo.eliminable:
        tipo.delete()
    else:
        messages.error(request, 'No se puede eliminar este tipo de transmisión porque tiene modelos asociados.')
    return redirect('lista_tipos_transmision')

# --------------------------------------------------------------------------
# Vistas para la gestión de Modelos de Vehículos
# --------------------------------------------------------------------------

@revisar_permiso('inventario.agregar_modelos_vehiculos')
def agregar_modelo_vehiculo(request):
    if request.method == 'POST':
        form = ModeloVehiculoForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect('lista_modelos_vehiculos')
    else:
        form = ModeloVehiculoForm()
    return render(request, 'inventario/agregar_modelo_vehiculo.html', {'form': form})

@revisar_permiso('inventario.listar_modelos_vehiculos')
def lista_modelos_vehiculos(request):
    modelos = ModeloVehiculo.objects.select_related('marca').all()
    marcas = MarcaVehiculo.objects.all()
    query = request.GET.get('search_query', '')
    marca_id = request.GET.get('marca_id', '')
    estado = _estado_catalogo_vehiculos(request)

    if query:
        modelos = modelos.filter(
            models.Q(nombre__icontains=query) |
            models.Q(marca__nombre__icontains=query)
        )

    if marca_id:
        modelos = modelos.filter(marca_id=marca_id)

    modelos = _filtrar_catalogo_vehiculos_por_estado(modelos, estado)

    return render(request, 'inventario/lista_modelos_vehiculos.html', {
        'modelos': modelos,
        'query': query,
        'marca_id': marca_id,
        'marcas': marcas,
        'estado': estado,
    })

@revisar_permiso('inventario.detallar_modelos_vehiculos')
def detalle_modelo_vehiculo(request, modelo_id):
    modelo = ModeloVehiculo.objects.get(id=modelo_id)
    return render(request, 'inventario/detalle_modelo_vehiculo.html', {'modelo': modelo})

@revisar_permiso('inventario.editar_modelos_vehiculos')
def editar_modelo_vehiculo(request, modelo_id):
    modelo = ModeloVehiculo.objects.get(id=modelo_id)
    if request.method == 'POST':
        form = ModeloVehiculoForm(request.POST, instance=modelo)
        if form.is_valid():
            form.save()
            return redirect('detalle_modelo_vehiculo', modelo_id=modelo.id)
    else:
        form = ModeloVehiculoForm(instance=modelo)
    return render(request, 'inventario/editar_modelo_vehiculo.html', {'form': form, 'modelo': modelo})

@revisar_permiso('inventario.eliminar_modelos_vehiculos')
def eliminar_modelo_vehiculo(request, modelo_id):
    modelo = ModeloVehiculo.objects.get(id=modelo_id)
    modelo.delete()
    return redirect('lista_modelos_vehiculos')

# --------------------------------------------------------------------------
# Reportes
# --------------------------------------------------------------------------

def _fecha_del_reporte(valor):
    """Parsea una fecha en formato ISO del GET; None si está vacía o es inválida."""
    if valor:
        try:
            return datetime.strptime(valor, '%Y-%m-%d').date()
        except ValueError:
            return None
    return None


def _contexto_reporte_inventario_general():
    """Contexto compartido por el reporte de inventario y su PDF."""
    depositos = (
        Deposito.objects
        .select_related('sucursal')
        .annotate(
            total_fisico=models.Sum('stocks__cantidad'),
            total_repuestos=models.Count('stocks', distinct=True),
        )
        .order_by('nombre')
    )
    return {
        'depositos': depositos,
        'total_fisico': sum((d.total_fisico or 0) for d in depositos),
        'repuestos_criticos': repuestos_bajo_minimo(),
        'vehiculos_por_estado': (
            Vehiculo.objects
            .values('estado')
            .annotate(cantidad=models.Count('id'), costo_total=models.Sum('costo_compra'))
            .order_by('estado')
        ),
    }


@revisar_permiso('inventario.reporte_inventario_general')
def reporte_inventario_general(request):
    """
    Reporte general de inventario: stock físico por depósito, repuestos
    a la baja y un resumen de vehículos por estado.
    """
    return render(request, 'inventario/reporte_inventario_general.html', _contexto_reporte_inventario_general())


@revisar_permiso('inventario.reporte_inventario_general')
def exportar_reporte_inventario_general_pdf(request):
    """Exporta el reporte de inventario general a PDF."""
    return exportar_reporte_a_pdf(
        request,
        'inventario/reporte_inventario_general_pdf.html',
        _contexto_reporte_inventario_general(),
        'reporte_inventario_general.pdf',
    )


@revisar_permiso('inventario.reporte_repuestos')
def reporte_repuestos(request):
    """
    Reporte de repuestos: código, nombre, stock físico, mínimo y la
    diferencia entre ambos.
    """
    return render(request, 'inventario/reporte_repuestos.html', _contexto_reporte_repuestos())


def _contexto_reporte_repuestos():
    """Contexto compartido por el reporte de repuestos y su PDF."""
    repuestos = (
        Repuesto.objects
        .select_related('categoria', 'unidad_medida', 'proveedor')
        .annotate(stock_fisico=models.Sum('stocks__cantidad'))
        .order_by('codigo_repuesto')
    )
    return {'repuestos': repuestos}


@revisar_permiso('inventario.resumen_stock_repuestos')
def resumen_stock_repuestos(request):
    """
    Resumen de stock de repuestos con filtros.

    Muestra stock físico (suma de `StockRepuesto`, fuente de verdad) y mínimo,
    y permite crear pedidos de abastecimiento para los repuestos con stock
    inferior al mínimo reutilizando `clientes_pedidos.crear_pedido_abastecimiento`.
    """
    q = (request.GET.get('q') or '').strip()
    categoria = (request.GET.get('categoria') or '').strip()
    estado_stock = (request.GET.get('estado_stock') or 'bajo_minimo').strip()

    repuestos_qs = (
        Repuesto.objects
        .select_related('categoria', 'unidad_medida', 'proveedor')
        .annotate(stock_fisico=Coalesce(models.Sum('stocks__cantidad'), models.Value(0)))
        .order_by('codigo_repuesto')
    )

    if q:
        repuestos_qs = repuestos_qs.filter(
            models.Q(nombre__icontains=q)
            | models.Q(codigo_repuesto__icontains=q)
            | models.Q(codigo_oem__icontains=q)
        )
    if categoria:
        repuestos_qs = repuestos_qs.filter(categoria_id=categoria)

    bajo_minimo_q = models.Q(stock_minimo__gt=0) & models.Q(stock_fisico__lt=models.F('stock_minimo'))
    if estado_stock == 'bajo_minimo':
        repuestos_qs = repuestos_qs.filter(bajo_minimo_q)
    elif estado_stock == 'ok':
        repuestos_qs = repuestos_qs.exclude(bajo_minimo_q)
    # 'todos': sin filtro de estado de stock.

    usuario = request.user
    perfil = getattr(usuario, 'perfil', None)
    puede_abastecer = bool(
        usuario.is_authenticated
        and (
            usuario.is_superuser
            or usuario.has_perm('clientes_pedidos.realizar_pedido_abastecimiento')
            or (perfil and 'clientes_pedidos.realizar_pedido_abastecimiento' in perfil.permisos_asignados())
        )
    )

    repuestos = list(repuestos_qs)
    for repuesto in repuestos:
        stock_fisico = int(repuesto.stock_fisico or 0)
        stock_minimo = int(repuesto.stock_minimo or 0)
        repuesto.stock_fisico = stock_fisico
        repuesto.bajo_minimo = stock_minimo > 0 and stock_fisico < stock_minimo
        repuesto.faltante = max(stock_minimo - stock_fisico, 0)

    return render(request, 'inventario/resumen_stock_repuestos.html', {
        'repuestos': repuestos,
        'categorias': CategoriaRepuesto.objects.filter(estado=True).order_by('nombre'),
        'q': q,
        'categoria': categoria,
        'estado_stock': estado_stock,
        'total_listados': len(repuestos),
        'total_bajo_minimo': sum(1 for r in repuestos if r.bajo_minimo),
        'puede_abastecer': puede_abastecer,
    })


@revisar_permiso('inventario.reporte_repuestos')
def exportar_reporte_repuestos_pdf(request):
    """Exporta el reporte de repuestos a PDF."""
    return exportar_reporte_a_pdf(
        request,
        'inventario/reporte_repuestos_pdf.html',
        _contexto_reporte_repuestos(),
        'reporte_repuestos.pdf',
    )


def _contexto_reporte_vehiculos(request):
    """Contexto compartido por el reporte de vehículos y su PDF."""
    fecha_inicio = _fecha_del_reporte(request.GET.get('fecha_inicio'))
    fecha_hasta = _fecha_del_reporte(request.GET.get('fecha_hasta'))
    estado = (request.GET.get('estado') or '').strip()
    anio = (request.GET.get('anio') or '').strip()

    vehiculos = (
        Vehiculo.objects
        .select_related('marca', 'modelo', 'proveedor')
        .order_by('-fecha_ingreso', 'id')
    )
    if fecha_inicio:
        vehiculos = vehiculos.filter(fecha_ingreso__date__gte=fecha_inicio)
    if fecha_hasta:
        vehiculos = vehiculos.filter(fecha_ingreso__date__lte=fecha_hasta)
    if estado:
        vehiculos = vehiculos.filter(estado=estado)
    if anio:
        vehiculos = vehiculos.filter(año=anio)

    return {
        'vehiculos': vehiculos,
        'estado': estado,
        'anio': anio,
        'fecha_inicio': fecha_inicio,
        'fecha_hasta': fecha_hasta,
        'estados': [e for e, _label in Vehiculo.ESTADO_VEHICULO],
    }


@revisar_permiso('inventario.reporte_vehiculos')
def reporte_vehiculos(request):
    """
    Reporte de vehículos del inventario con filtros de estado y rango de
    fechas de ingreso (fecha_inicio/fecha_hasta) y año.
    """
    return render(request, 'inventario/reporte_vehiculos.html', _contexto_reporte_vehiculos(request))


@revisar_permiso('inventario.reporte_vehiculos')
def exportar_reporte_vehiculos_pdf(request):
    """Exporta el reporte de vehículos a PDF."""
    return exportar_reporte_a_pdf(
        request,
        'inventario/reporte_vehiculos_pdf.html',
        _contexto_reporte_vehiculos(request),
        'reporte_vehiculos.pdf',
    )


def _contexto_reporte_movimientos_stock(request):
    """Contexto compartido por el reporte de movimientos y su PDF."""
    fecha_desde = _fecha_del_reporte(request.GET.get('fecha_desde'))
    fecha_hasta = _fecha_del_reporte(request.GET.get('fecha_hasta'))
    deposito_id = (request.GET.get('deposito_id') or '').strip()

    movimientos = (
        MovimientoStock.objects
        .select_related('repuesto', 'deposito_origen', 'deposito_destino')
        .order_by('-fecha', '-id')
    )
    if fecha_desde:
        movimientos = movimientos.filter(fecha__date__gte=fecha_desde)
    if fecha_hasta:
        movimientos = movimientos.filter(fecha__date__lte=fecha_hasta)
    if deposito_id:
        movimientos = movimientos.filter(
            models.Q(deposito_origen_id=deposito_id) | models.Q(deposito_destino_id=deposito_id)
        )

    entradas = movimientos.filter(deposito_destino__isnull=False).aggregate(t=models.Sum('cantidad'))['t'] or 0
    salidas = movimientos.filter(deposito_origen__isnull=False).aggregate(t=models.Sum('cantidad'))['t'] or 0

    return {
        'movimientos': movimientos,
        'entradas': entradas,
        'salidas': salidas,
        'fecha_desde': fecha_desde,
        'fecha_hasta': fecha_hasta,
        'deposito_id': deposito_id,
        'depositos': Deposito.objects.order_by('nombre'),
    }


@revisar_permiso('inventario.reporte_movimientos_stock')
def reporte_movimientos_stock(request):
    """
    Reporte de movimientos de stock (entradas y salidas por depósito) por
    periodo seleccionado (fecha_desde/fecha_hasta) y depósito.
    """
    return render(request, 'inventario/reporte_movimientos_stock.html', _contexto_reporte_movimientos_stock(request))


@revisar_permiso('inventario.reporte_movimientos_stock')
def exportar_reporte_movimientos_stock_pdf(request):
    """Exporta el reporte de movimientos de stock a PDF."""
    return exportar_reporte_a_pdf(
        request,
        'inventario/reporte_movimientos_stock_pdf.html',
        _contexto_reporte_movimientos_stock(request),
        'reporte_movimientos_stock.pdf',
    )


permisos_iniciales_inventario = [
    {
        'codename': 'inventario.listar_inventario',
        'nombre': 'Listar Inventario',
        'descripcion': 'Permite agregar un nuevo vehículo al inventario.', 
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.agregar_vehiculo',
        'nombre': 'Agregar Vehículo',
        'descripcion': 'Permite agregar un nuevo vehículo al inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.listar_vehiculos',
        'nombre': 'Listar Vehículos',
        'descripcion': 'Permite ver la lista de vehículos en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.detallar_vehiculo',
        'nombre': 'Detalle Vehículo',
        'descripcion': 'Permite ver los detalles de un vehículo en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.editar_vehiculo',
        'nombre': 'Editar Vehículo',
        'descripcion': 'Permite editar un vehículo en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.eliminar_vehiculo',
        'nombre': 'Eliminar Vehículo',
        'descripcion': 'Permite eliminar un vehículo del inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.agregar_repuesto',
        'nombre': 'Agregar Repuesto',
        'descripcion': 'Permite agregar un nuevo repuesto al inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.listar_repuestos',
        'nombre': 'Listar Repuestos',
        'descripcion': 'Permite ver la lista de repuestos en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.detallar_repuesto',
        'nombre': 'Detalle Repuesto',
        'descripcion': 'Permite ver los detalles de un repuesto en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.editar_repuesto',
        'nombre': 'Editar Repuesto',
        'descripcion': 'Permite editar un repuesto en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.eliminar_repuesto',
        'nombre': 'Eliminar Repuesto',
        'descripcion': 'Permite eliminar un repuesto del inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.agregar_mantenimiento',
        'nombre': 'Agregar Mantenimiento',
        'descripcion': 'Permite agregar un nuevo mantenimiento al inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.listar_mantenimientos',
        'nombre': 'Listar Mantenimientos',
        'descripcion': 'Permite ver la lista de mantenimientos en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.detallar_mantenimiento',
        'nombre': 'Detalle Mantenimiento',
        'descripcion': 'Permite ver los detalles de un mantenimiento en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.editar_mantenimiento',
        'nombre': 'Editar Mantenimiento',
        'descripcion': 'Permite editar un mantenimiento en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.eliminar_mantenimiento',
        'nombre': 'Eliminar Mantenimiento',
        'descripcion': 'Permite eliminar un mantenimiento del inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.agregar_deposito',
        'nombre': 'Agregar Depósito',
        'descripcion': 'Permite agregar un nuevo depósito al inventario.' ,
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.listar_depositos',
        'nombre': 'Listar Depósitos',
        'descripcion': 'Permite ver la lista de depósitos en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.detallar_deposito',
        'nombre': 'Detalle Depósito',
        'descripcion': 'Permite ver los detalles de un depósito en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.editar_deposito',
        'nombre': 'Editar Depósito',
        'descripcion': 'Permite editar un depósito en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.eliminar_deposito',
        'nombre': 'Eliminar Depósito',
        'descripcion': 'Permite eliminar un depósito del inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.agregar_unidad_medida',
        'nombre': 'Agregar Unidad de Medida',
        'descripcion': 'Permite agregar una nueva unidad de medida al inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.listar_unidades_medida',
        'nombre': 'Listar Unidades de Medida',
        'descripcion': 'Permite ver la lista de unidades de medida en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.detallar_unidad_medida',
        'nombre': 'Detalle Unidad de Medida',
        'descripcion': 'Permite ver los detalles de una unidad de medida en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.editar_unidad_medida',
        'nombre': 'Editar Unidad de Medida',
        'descripcion': 'Permite editar una unidad de medida en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.eliminar_unidad_medida',
        'nombre': 'Eliminar Unidad de Medida',
        'descripcion': 'Permite eliminar una unidad de medida del inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.agregar_marcas_vehiculos',
        'nombre': 'Agregar Marcas de Vehículos',
        'descripcion': 'Permite agregar nuevas marcas de vehículos al inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.listar_marcas_vehiculos',
        'nombre': 'Listar Marcas de Vehículos',
        'descripcion': 'Permite ver la lista de marcas de vehículos en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.detallar_marcas_vehiculos',
        'nombre': 'Detalle Marca de Vehículo',
        'descripcion': 'Permite ver los detalles de una marca de vehículo en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.editar_marcas_vehiculos',
        'nombre': 'Editar Marcas de Vehículos',
        'descripcion': 'Permite editar una marca de vehículo en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.eliminar_marcas_vehiculos',
        'nombre': 'Eliminar Marcas de Vehículos',
        'descripcion': 'Permite eliminar una marca de vehículo del inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.agregar_tipos_vehiculos',
        'nombre': 'Agregar Tipos de Vehículos',
        'descripcion': 'Permite agregar nuevos tipos de vehículos al inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.listar_tipos_vehiculos',
        'nombre': 'Listar Tipos de Vehículos',
        'descripcion': 'Permite ver la lista de tipos de vehículos en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.detallar_tipos_vehiculos',
        'nombre': 'Detalle Tipo de Vehículo',
        'descripcion': 'Permite ver los detalles de un tipo de vehículo en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.editar_tipos_vehiculos',
        'nombre': 'Editar Tipos de Vehículos',
        'descripcion': 'Permite editar un tipo de vehículo en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.eliminar_tipos_vehiculos',
        'nombre': 'Eliminar Tipos de Vehículos',
        'descripcion': 'Permite eliminar un tipo de vehículo del inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.agregar_modelos_vehiculos',
        'nombre': 'Agregar Modelos de Vehículos',
        'descripcion': 'Permite agregar nuevos modelos de vehículos al inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.listar_modelos_vehiculos',
        'nombre': 'Listar Modelos de Vehículos',
        'descripcion': 'Permite ver la lista de modelos de vehículos en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.detallar_modelos_vehiculos',
        'nombre': 'Detalle Modelo de Vehículo',
        'descripcion': 'Permite ver los detalles de un modelo de vehículo en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.editar_modelos_vehiculos',
        'nombre': 'Editar Modelos de Vehículos',
        'descripcion': 'Permite editar un modelo de vehículo en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.eliminar_modelos_vehiculos',
        'nombre': 'Eliminar Modelos de Vehículos',
        'descripcion': 'Permite eliminar un modelo de vehículo del inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.agregar_tipos_transmision',
        'nombre': 'Agregar Tipos de Transmisión',
        'descripcion': 'Permite agregar nuevos tipos de transmisión al inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.listar_tipos_transmision',
        'nombre': 'Listar Tipos de Transmisión',
        'descripcion': 'Permite ver la lista de tipos de transmisión en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.detallar_tipos_transmision',
        'nombre': 'Detalle Tipo de Transmisión',
        'descripcion': 'Permite ver los detalles de un tipo de transmisión en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.editar_tipos_transmision',
        'nombre': 'Editar Tipos de Transmisión',
        'descripcion': 'Permite editar un tipo de transmisión en el inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.eliminar_tipos_transmision',
        'nombre': 'Eliminar Tipos de Transmisión',
        'descripcion': 'Permite eliminar un tipo de transmisión del inventario.',
        'sector': 'Inventario'
    },
    # Reportes
    {
        'codename': 'inventario.reporte_inventario_general',
        'nombre': 'Reporte de Inventario General',
        'descripcion': 'Permite ver el reporte general de inventario (stock por depósito, repuestos críticos y resumen de vehículos).',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.reporte_repuestos',
        'nombre': 'Reporte de Repuestos',
        'descripcion': 'Permite ver el reporte de repuestos (código, nombre, stock, mínimo y diferencia).',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.reporte_vehiculos',
        'nombre': 'Reporte de Vehículos',
        'descripcion': 'Permite ver el reporte de vehículos del inventario con filtros de estado y fechas.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.reporte_movimientos_stock',
        'nombre': 'Reporte de Movimientos de Stock',
        'descripcion': 'Permite ver el reporte de movimientos de stock (entradas y salidas) por periodo y depósito.',
        'sector': 'Inventario'
    },
]
