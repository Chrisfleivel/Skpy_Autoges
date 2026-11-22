from django.contrib import messages
from django.shortcuts import redirect, render

from configuraciones_maestras.models import ConfiguracionApariencia


def home_view(request):
    """
    Vista para la página de inicio después del login.
    """
    return render(request, 'home.html')

def configurar_apariencia(request):
    config, _ = ConfiguracionApariencia.objects.get_or_create(
        pk=1,
        defaults={
            'tema': ConfiguracionApariencia.THEME_DEFAULT,
            'tipografia': ConfiguracionApariencia.FONT_ROBOTO,
            'tamanio': 16,
        }
    )

    if request.method == 'POST':
        config.tema = request.POST.get('tema', ConfiguracionApariencia.THEME_DEFAULT)
        config.tipografia = request.POST.get('tipografia', ConfiguracionApariencia.FONT_ROBOTO)
        config.tamanio = int(request.POST.get('tamanio', 16))
        config.save()
        # messages.success(request, "Configuración de apariencia actualizada correctamente.")
        return redirect('configurar_apariencia')

    return render(request, 'proyecto_base/apariencia.html', {'config': config})
# Vistas para Manuales

def lista_manuales(request):
    """Muestra la lista de manuales disponibles."""
    import os
    
    manuales_dir = os.path.join(settings.BASE_DIR, 'manuales')
    manuales = []
    
    if os.path.exists(manuales_dir):
        for archivo in sorted(os.listdir(manuales_dir)):
            if archivo.endswith('.txt'):
                ruta_archivo = os.path.join(manuales_dir, archivo)
                with open(ruta_archivo, 'r', encoding='utf-8') as f:
                    contenido_archivo = f.read()
                
                titulo = archivo.replace('.txt', '').replace('_', ' ')
                titulo = titulo.title()
                
                manuales.append({
                    'nombre': archivo,
                    'titulo': titulo,
                    'preview': contenido_archivo[:200] + '...' if len(contenido_archivo) > 200 else contenido_archivo
                })
    
    return render(request, 'manuales/lista_manuales.html', {'manuales': manuales})


def ver_manual(request, manual_nombre):
    """Muestra el contenido de un manual específico."""
    import os
    
    manuales_permitidos = [
        'manual_venta_vendedores.txt',
        'manual_administrador.txt',
        'manual_contabilidad.txt',
        'manual_inventario.txt',
        'manual_atencion_cliente.txt',
        'manual_configuracion.txt',
        'manual_reportes.txt',
        'manual_mantenimiento.txt',
        'manual_teclas_atajos.txt',
    ]
    
    if manual_nombre not in manuales_permitidos:
        from django.http import Http404
        raise Http404('Manual no encontrado')
    
    manual_path = os.path.join('manuales', manual_nombre)
    if os.path.exists(manual_path):
        with open(manual_path, 'r', encoding='utf-8') as f:
            contenido = f.read()
        
        return render(request, 'manuales/ver_manual.html', {
            'manual_nombre': manual_nombre,
            'manual_titulo': manual_nombre.replace('.txt', '').replace('_', ' ').title(),
            'contenido': contenido
        })
    
    raise Http404('Manual no encontrado')

# Vistas para Manuales
import os
from django.shortcuts import render, Http404

MANUALES_PERMITIDOS = [
    'manual_venta_vendedores.txt',
    'manual_administrador.txt',
    'manual_contabilidad.txt',
    'manual_inventario.txt',
    'manual_atencion_cliente.txt',
    'manual_configuracion.txt',
    'manual_reportes.txt',
    'manual_mantenimiento.txt',
    'manual_teclas_atajos.txt',
]

def lista_manuales(request):
    """Muestra la lista de manuales disponibles."""
    import os
    from django.shortcuts import render
    from django.template.context_processors import request
    
    # Obtener el directorio de manuales relativo al proyecto
    base_dir = os.path.dirname(os.path.dirname(__file__))
    manuales_dir = os.path.join(base_dir, 'manuales')
    manuales = []
    
    if os.path.exists(manuales_dir):
        for archivo in sorted(os.listdir(manuales_dir)):
            if archivo.endswith('.txt'):
                ruta_archivo = os.path.join(manuales_dir, archivo)
                with open(ruta_archivo, 'r', encoding='utf-8') as f:
                    contenido_archivo = f.read()
                
                titulo = archivo.replace('.txt', '').replace('_', ' ')
                titulo = titulo.title()
                
                manuales.append({
                    'nombre': archivo,
                    'titulo': titulo,
                    'preview': contenido_archivo[:200] + '...' if len(contenido_archivo) > 200 else contenido_archivo
                })
    
    # Asegurar que request tenga usuario para el context processor
    from django.contrib.auth import get_user_model
    User = get_user_model()
    if not hasattr(request, 'user') or request.user is None:
        request.user = User()  # Usuario anónimo
    
    return render(request, 'manuales/lista_manuales.html', {'manuales': manuales})


def ver_manual(request, manual_nombre):
    """Muestra el contenido de un manual específico."""
    if manual_nombre not in MANUALES_PERMITIDOS:
        raise Http404('Manual no encontrado')
    
    manual_path = os.path.join('manuales', manual_nombre)
    if os.path.exists(manual_path):
        with open(manual_path, 'r', encoding='utf-8') as f:
            contenido = f.read()
        
        return render(request, 'manuales/ver_manual.html', {
            'manual_nombre': manual_nombre,
            'manual_titulo': manual_nombre.replace('.txt', '').replace('_', ' ').title(),
            'contenido': contenido
        })
    
    raise Http404('Manual no encontrado')
