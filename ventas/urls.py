from django.urls import path

from . import views

urlpatterns = [
    path('reportes/analisis/', views.analisis_ventas, name='analisis_ventas'),
    path('reportes/ventas_por_vendedor/', views.reporte_ventas_por_vendedor, name='reporte_ventas_por_vendedor'),
    path('reportes/ventas_por_vendedor/exportar_pdf/', views.exportar_reporte_ventas_por_vendedor_pdf, name='exportar_reporte_ventas_por_vendedor_pdf'),
    path('reportes/ventas_por_sucursal/', views.reporte_ventas_por_sucursal, name='reporte_ventas_por_sucursal'),
    path('reportes/ventas_por_sucursal/exportar_pdf/', views.exportar_reporte_ventas_por_sucursal_pdf, name='exportar_reporte_ventas_por_sucursal_pdf'),
    path('reportes/margen_por_vendedor/', views.reporte_margen_por_vendedor, name='reporte_margen_por_vendedor'),
    path('reportes/margen_por_vendedor/exportar_pdf/', views.exportar_reporte_margen_por_vendedor_pdf, name='exportar_reporte_margen_por_vendedor_pdf'),
    path('reportes/margen_por_sucursal/', views.reporte_margen_por_sucursal, name='reporte_margen_por_sucursal'),
    path('reportes/margen_por_sucursal/exportar_pdf/', views.exportar_reporte_margen_por_sucursal_pdf, name='exportar_reporte_margen_por_sucursal_pdf'),
]
