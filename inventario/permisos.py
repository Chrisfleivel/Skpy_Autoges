DEFAULT_SECTOR = 'Inventario'


"""Permisos iniciales derivados de los decoradores @revisar_permiso en views.py."""


def generar_permisos_iniciales_inventario():
    """Devuelve los permisos declarados en los views de inventario."""
    return [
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
        'codename': 'inventario.configurar_vehiculos',
        'nombre': 'Configurar Vehículos',
        'descripcion': 'Permite acceder a la configuración de los catálogos de vehículos y a sus reportes.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.listar_vehiculos_importacion',
        'nombre': 'Listar Vehículos de Importación',
        'descripcion': 'Permite ver la lista de vehículos por estado y proveedor para importación.',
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
        'codename': 'inventario.configurar_repuestos',
        'nombre': 'Configurar Repuestos',
        'descripcion': 'Permite acceder a la configuración de las categorías de repuestos y a sus reportes.',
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
        'codename': 'inventario.transferir_stock',
        'nombre': 'Transferir Stock',
        'descripcion': 'Permite mover stock de repuestos entre depósitos y sucursales.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.agregar_categoria_repuesto',
        'nombre': 'Agregar Categoría de Repuesto',
        'descripcion': 'Permite agregar una categoría de repuestos al inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.listar_categorias_repuestos',
        'nombre': 'Listar Categorías de Repuestos',
        'descripcion': 'Permite ver la lista de categorías de repuestos del inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.detallar_categoria_repuesto',
        'nombre': 'Detalle Categoría de Repuesto',
        'descripcion': 'Permite ver los detalles de una categoría de repuestos.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.editar_categoria_repuesto',
        'nombre': 'Editar Categoría de Repuesto',
        'descripcion': 'Permite editar una categoría de repuestos.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.eliminar_categoria_repuesto',
        'nombre': 'Eliminar Categoría de Repuesto',
        'descripcion': 'Permite eliminar una categoría de repuestos del inventario.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.cambiar_estado_categoria_repuesto',
        'nombre': 'Cambiar Estado de la Categoría de Repuesto',
        'descripcion': 'Permite activar o inactivar una categoría de repuestos.',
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
        'codename': 'inventario.cambiar_estado_mantenimiento',
        'nombre': 'Cambiar Estado del Mantenimiento',
        'descripcion': 'Permite avanzar un mantenimiento de estado (iniciar, finalizar o cancelar).',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.listar_talleres',
        'nombre': 'Listar Talleres',
        'descripcion': 'Permite ver la lista de talleres registrados.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.agregar_taller',
        'nombre': 'Agregar Taller',
        'descripcion': 'Permite agregar un nuevo taller.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.detallar_taller',
        'nombre': 'Detalle de Taller',
        'descripcion': 'Permite ver los detalles de un taller.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.editar_taller',
        'nombre': 'Editar Taller',
        'descripcion': 'Permite editar un taller.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.eliminar_taller',
        'nombre': 'Eliminar Taller',
        'descripcion': 'Permite eliminar un taller sin mantenimientos asociados.',
        'sector': 'Inventario'
    },
    {
        'codename': 'inventario.cambiar_estado_taller',
        'nombre': 'Cambiar Estado de Taller',
        'descripcion': 'Permite activar o inactivar un taller.',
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
        'codename': 'inventario.cambiar_estado_marcas_vehiculos',
        'nombre': 'Cambiar Estado de Marcas de Vehículos',
        'descripcion': 'Permite activar o inactivar una marca de vehículo.',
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
        'codename': 'inventario.cambiar_estado_tipos_vehiculos',
        'nombre': 'Cambiar Estado de Tipos de Vehículos',
        'descripcion': 'Permite activar o inactivar un tipo de vehículo.',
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
        'codename': 'inventario.cambiar_estado_modelos_vehiculos',
        'nombre': 'Cambiar Estado de Modelos de Vehículos',
        'descripcion': 'Permite activar o inactivar un modelo de vehículo.',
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
    {
        'codename': 'inventario.cambiar_estado_tipos_transmision',
        'nombre': 'Cambiar Estado de Tipos de Transmisión',
        'descripcion': 'Permite activar o inactivar un tipo de transmisión.',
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
        'codename': 'inventario.resumen_stock_repuestos',
        'nombre': 'Resumen de stock de repuestos',
        'descripcion': 'Permite consultar el resumen de stock, filtrar repuestos bajo mínimo y crear pedidos de abastecimiento.',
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
