"""
URL configuration for skpy_autogest_project project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from skpy_autogest_project import views
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from skpy_autogest_project.views import home_view, configurar_apariencia

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', home_view, name='home'),  # Ruta para la página de inicio
    path('configurar_apariencia/', configurar_apariencia, name='configurar_apariencia'),
    path('seguridad_usuarios/', include('seguridad_usuarios.urls')),  # Incluir las URLs de la app seguridad_usuario
    # path('contabilidad/', include('contabilidad.urls')),  # Deshabilitado por ahora: no necesario en esta etapa
    path('inventario/', include('inventario.urls')),  # Incluir las URLs de la app inventario
    path('configuraciones_maestras/', include('configuraciones_maestras.urls')),  # Incluir las URLs de la app configuraciones_maestras
    path('clientes_pedidos/', include('clientes_pedidos.urls')),  # Incluir las URLs de la app clientes_pedidos
    path('reposicion_stock/', include('reposicion_stock.urls')),  # Incluir las URLs de la app reposicion_stock
    path('importaciones/', include('importaciones.urls')),
    path('compras/', include('compras.urls')),

    path('cobranzas/', include('cobranzas.urls')),
    path('ventas/', include('ventas.urls')),  # Incluir las URLs de la app ventas
    path('pedido_busqueda/', include('pedido_busqueda.urls')),
    path('documentos_fiscales/', include('documentos_fiscales.urls')),


    # URLs de manuales
    path('manuales/', views.lista_manuales, name='lista_manuales'),
    path('manuales/<str:manual_nombre>/', views.ver_manual, name='ver_manual'),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

# Agregar URLs de manuales
urlpatterns += [
    # URLs de manuales (archivos estáticos)
]
