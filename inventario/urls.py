# inventario/urls.py
from django.urls import path
from . import views

urlpatterns = [
    path('', views.lista_inventario, name='lista_inventario'),
    
    # Vistas para la gestión de Vehículos
    path('vehiculos/', views.lista_vehiculos, name='lista_vehiculos'),
    path('vehiculos/configuracion/', views.configuracion_vehiculos, name='configuracion_vehiculos'),
    path('vehiculos/por_estado/', views.lista_vehiculos_importacion, name='lista_vehiculos_importacion'),
    path('vehiculos/registrar/', views.registrar_vehiculo, name='registrar_vehiculo'),
    path('vehiculos/agregar/', views.agregar_vehiculo, name='agregar_vehiculo'),
    path('vehiculos/<int:vehiculo_id>/', views.detalle_vehiculo, name='detalle_vehiculo'),
    path('vehiculos/<int:vehiculo_id>/editar/', views.editar_vehiculo, name='editar_vehiculo'),
    path('vehiculos/<int:vehiculo_id>/editar_costos/', views.editar_costos_vehiculo, name='editar_costos_vehiculo'),
    path('vehiculos/<int:vehiculo_id>/editar_precio/', views.editar_precio_vehiculo, name='editar_precio_vehiculo'),
    path('vehiculos/<int:vehiculo_id>/eliminar/', views.eliminar_vehiculo, name='eliminar_vehiculo'),
    
    # Vistas para la gestión de Repuestos
    path('repuestos/', views.lista_repuestos, name='lista_repuestos'),
    path('repuestos/configuracion/', views.configuracion_repuestos, name='configuracion_repuestos'),
    path('repuestos/resumen-stock/', views.resumen_stock_repuestos, name='resumen_stock_repuestos'),
    path('repuestos/agregar/', views.agregar_repuesto, name='agregar_repuesto'),
    path('repuestos/proveedor/agregar/', views.agregar_repuesto_proveedor, name='agregar_repuesto_proveedor'),
    path('repuestos/<int:repuesto_id>/', views.detalle_repuesto, name='detalle_repuesto'),
    path('repuestos/<int:repuesto_id>/editar/', views.editar_repuesto, name='editar_repuesto'),
    path('repuestos/<int:repuesto_id>/editar_costos/', views.editar_costos_repuesto, name='editar_costos_repuesto'),
    path('repuestos/<int:repuesto_id>/editar_precio/', views.editar_precio_repuesto, name='editar_precio_repuesto'),
    path('repuestos/<int:repuesto_id>/eliminar/', views.eliminar_repuesto, name='eliminar_repuesto'),
    path('repuestos/transferir/', views.transferir_stock, name='transferir_stock'),

    # Vistas para la gestión de Categorías de Repuestos
    path('categorias_repuestos/', views.lista_categorias_repuestos, name='lista_categorias_repuestos'),
    path('categorias_repuestos/agregar/', views.agregar_categoria_repuesto, name='agregar_categoria_repuesto'),
    path('categorias_repuestos/<int:categoria_id>/', views.detalle_categoria_repuesto, name='detalle_categoria_repuesto'),
    path('categorias_repuestos/<int:categoria_id>/editar/', views.editar_categoria_repuesto, name='editar_categoria_repuesto'),
    path('categorias_repuestos/<int:categoria_id>/eliminar/', views.eliminar_categoria_repuesto, name='eliminar_categoria_repuesto'),
    path('categorias_repuestos/<int:categoria_id>/estado/', views.cambiar_estado_categoria_repuesto, name='cambiar_estado_categoria_repuesto'),

    # Vistas para la gestión de Talleres
    path('talleres/', views.lista_talleres, name='lista_talleres'),
    path('talleres/agregar/', views.agregar_taller, name='agregar_taller'),
    path('talleres/<int:taller_id>/', views.detalle_taller, name='detalle_taller'),
    path('talleres/<int:taller_id>/editar/', views.editar_taller, name='editar_taller'),
    path('talleres/<int:taller_id>/eliminar/', views.eliminar_taller, name='eliminar_taller'),
    path('talleres/<int:taller_id>/estado/', views.cambiar_estado_taller, name='cambiar_estado_taller'),

    # Vistas para la gestión de Mantenimientos
    path('mantenimientos/', views.lista_mantenimientos, name='lista_mantenimientos'),
    path('mantenimientos/agregar/', views.agregar_mantenimiento, name='agregar_mantenimiento'),
    path('mantenimientos/<int:mantenimiento_id>/', views.detalle_mantenimiento, name='detalle_mantenimiento'),
    path('mantenimientos/<int:mantenimiento_id>/editar/', views.editar_mantenimiento, name='editar_mantenimiento'),
    path('mantenimientos/<int:mantenimiento_id>/eliminar/', views.eliminar_mantenimiento, name='eliminar_mantenimiento'),
    path('mantenimientos/<int:mantenimiento_id>/estado/', views.cambiar_estado_mantenimiento, name='cambiar_estado_mantenimiento'),

    # Vistas para la gestión de Depósitos
    path('depositos/', views.lista_depositos, name='lista_depositos'),
    path('depositos/agregar/', views.agregar_deposito, name='agregar_deposito'),
    path('depositos/<int:deposito_id>/', views.detalle_deposito, name='detalle_deposito'),
    path('depositos/<int:deposito_id>/editar/', views.editar_deposito, name='editar_deposito'),
    path('depositos/<int:deposito_id>/eliminar/', views.eliminar_deposito, name='eliminar_deposito'),   

    # Vistas para la gestión de Unidades de Medida
    path('unidades_medida/', views.lista_unidades_medida, name='lista_unidades_medida'),
    path('unidades_medida/agregar/', views.agregar_unidad_medida, name='agregar_unidad_medida'),
    path('unidades_medida/<int:unidad_id>/', views.detalle_unidad_medida, name='detalle_unidad_medida'),
    path('unidades_medida/<int:unidad_id>/editar/', views.editar_unidad_medida, name='editar_unidad_medida'),
    path('unidades_medida/<int:unidad_id>/eliminar/', views.eliminar_unidad_medida, name='eliminar_unidad_medida'),

    # Vistas para la gestión de Marcas de Vehículos
    path('marcas_vehiculos/', views.lista_marcas_vehiculos, name='lista_marcas_vehiculos'),
    path('marcas_vehiculos/agregar/', views.agregar_marca_vehiculo, name='agregar_marca_vehiculo'),
    path('marcas_vehiculos/<int:marca_id>/', views.detalle_marca_vehiculo, name='detalle_marca_vehiculo'),
    path('marcas_vehiculos/<int:marca_id>/editar/', views.editar_marca_vehiculo, name='editar_marca_vehiculo'),
    path('marcas_vehiculos/<int:marca_id>/eliminar/', views.eliminar_marca_vehiculo, name='eliminar_marca_vehiculo'),
    path('marcas_vehiculos/<int:marca_id>/estado/', views.cambiar_estado_marca_vehiculo, name='cambiar_estado_marca_vehiculo'),

    # Vistas para la gestión de Tipos de Vehículos
    path('tipos_vehiculos/', views.lista_tipos_vehiculos, name='lista_tipos_vehiculos'),
    path('tipos_vehiculos/agregar/', views.agregar_tipo_vehiculo, name='agregar_tipo_vehiculo'),
    path('tipos_vehiculos/<int:tipo_id>/', views.detalle_tipo_vehiculo, name='detalle_tipo_vehiculo'),
    path('tipos_vehiculos/<int:tipo_id>/editar/', views.editar_tipo_vehiculo, name='editar_tipo_vehiculo'),
    path('tipos_vehiculos/<int:tipo_id>/eliminar/', views.eliminar_tipo_vehiculo, name='eliminar_tipo_vehiculo'),
    path('tipos_vehiculos/<int:tipo_id>/estado/', views.cambiar_estado_tipo_vehiculo, name='cambiar_estado_tipo_vehiculo'),

    # Vistas para la gestión de Modelos de Vehículos
    path('modelos_vehiculos/', views.lista_modelos_vehiculos, name='lista_modelos_vehiculos'),
    path('modelos_vehiculos/agregar/', views.agregar_modelo_vehiculo, name='agregar_modelo_vehiculo'),
    path('modelos_vehiculos/<int:modelo_id>/', views.detalle_modelo_vehiculo, name='detalle_modelo_vehiculo'),
    path('modelos_vehiculos/<int:modelo_id>/editar/', views.editar_modelo_vehiculo, name='editar_modelo_vehiculo'),
    path('modelos_vehiculos/<int:modelo_id>/eliminar/', views.eliminar_modelo_vehiculo, name='eliminar_modelo_vehiculo'),
    path('modelos_vehiculos/<int:modelo_id>/estado/', views.cambiar_estado_modelo_vehiculo, name='cambiar_estado_modelo_vehiculo'),

    # Vistas para la gestión de Tipos de Transmisión
    path('tipos_transmision/', views.lista_tipos_transmision, name='lista_tipos_transmision'),
    path('tipos_transmision/agregar/', views.agregar_tipo_transmision, name='agregar_tipo_transmision'),
    path('tipos_transmision/<int:tipo_id>/', views.detalle_tipo_transmision, name='detalle_tipo_transmision'),
    path('tipos_transmision/<int:tipo_id>/editar/', views.editar_tipo_transmision, name='editar_tipo_transmision'),
    path('tipos_transmision/<int:tipo_id>/eliminar/', views.eliminar_tipo_transmision, name='eliminar_tipo_transmision'),
    path('tipos_transmision/<int:tipo_id>/estado/', views.cambiar_estado_tipo_transmision, name='cambiar_estado_tipo_transmision'),
    # Endpoint AJAX
    path('ajax/modelos_por_marca/', views.ajax_modelos_por_marca, name='ajax_modelos_por_marca'),

    # Vistas para los reportes
    path('reportes/inventario_general/', views.reporte_inventario_general, name='reporte_inventario_general'),
    path('reportes/inventario_general/exportar_pdf/', views.exportar_reporte_inventario_general_pdf, name='exportar_reporte_inventario_general_pdf'),
    path('reportes/repuestos/', views.reporte_repuestos, name='reporte_repuestos'),
    path('reportes/repuestos/exportar_pdf/', views.exportar_reporte_repuestos_pdf, name='exportar_reporte_repuestos_pdf'),
    path('reportes/vehiculos/', views.reporte_vehiculos, name='reporte_vehiculos'),
    path('reportes/vehiculos/exportar_pdf/', views.exportar_reporte_vehiculos_pdf, name='exportar_reporte_vehiculos_pdf'),
    path('reportes/movimientos_stock/', views.reporte_movimientos_stock, name='reporte_movimientos_stock'),
    path('reportes/movimientos_stock/exportar_pdf/', views.exportar_reporte_movimientos_stock_pdf, name='exportar_reporte_movimientos_stock_pdf'),
]