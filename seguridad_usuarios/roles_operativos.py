"""
Definición de los roles operativos que debe tener todo despliegue.

Los permisos son **limitados**: solo los códigos necesarios para la función
del rol. Se usa desde la migración de datos ( crear los roles en cualquier BD )
y desde `manage.py crear_roles` (asignar/actualizar permisos).
"""

ROLES_OPERATIVOS = [
    {
        'nombre': 'Cajero',
        'descripcion': 'Maneja caja, cobros y arqueos de la sucursal.',
        'codenames': [
            'cobranzas.panel_caja',
            'cobranzas.abrir_caja',
            'cobranzas.cerrar_caja',
            'cobranzas.cobrar_pedido',
            'cobranzas.confirmar_pago_cobranzas',
            'cobranzas.facturar_contado_cobranzas',
            'cobranzas.previsualizar_factura_cobranzas',
            'cobranzas.descargar_factura_cobranzas',
            'cobranzas.listar_facturas',
            'cobranzas.ver_factura',
            'cobranzas.reporte_flujo_caja_mensual',
            'configuraciones_maestras.lista_cajas',
            'clientes_pedidos.listar_pedidos',
            'documentos_fiscales.ver_dte',
        ],
    },
    {
        'nombre': 'Despachante',
        'descripcion': 'Gestiona despachos y documentación de salida.',
        'codenames': [
            'cobranzas.lista_pedidos_despacho',
            'clientes_pedidos.detallar_pedido',
            'clientes_pedidos.exportar_pedido_pdf',
        ],
    },
    {
        'nombre': 'Vendedor',
        'descripcion': 'Atiende pedidos y ventas a clientes.',
        'codenames': [
            'clientes_pedidos.listar_pedidos',
            'clientes_pedidos.listar_clientes',
            'clientes_pedidos.detallar_cliente',
            'clientes_pedidos.agregar_cliente',
            'clientes_pedidos.editar_cliente',
            'clientes_pedidos.realizar_pedido',
            'clientes_pedidos.detallar_pedido',
            'clientes_pedidos.exportar_pedido_pdf',
            'clientes_pedidos.reporte_pedidos_pendientes',
            'ventas.reporte_ventas_por_vendedor',
            'ventas.reporte_margen_por_vendedor',
        ],
    },
    {
        'nombre': 'Encargado de embarque',
        'descripcion': 'Controla embarques e importaciones.',
        'codenames': [
            'importaciones.listar_importaciones',
            'importaciones.agregar_importacion',
            'importaciones.detallar_importacion',
            'importaciones.editar_importacion',
            'importaciones.listar_documentos',
            'importaciones.agregar_documento',
            'importaciones.listar_conciliacion',
            'importaciones.avanzar_estado_embarque',
            'importaciones.guardar_despacho_embarque',
            'clientes_pedidos.realizar_pedido_abastecimiento',
            'documentos_fiscales.ver_dte',
        ],
    },
    {
        'nombre': 'RRHH',
        'descripcion': 'Gestiona empleados, contrataciones y legajos.',
        'codenames': [
            'seguridad_usuarios.listar_empleados',
            'seguridad_usuarios.detallar_empleado',
            'seguridad_usuarios.agregar_empleado',
            'seguridad_usuarios.editar_empleado',
            'seguridad_usuarios.reporte_empleados_por_sucursal',
            'seguridad_usuarios.reporte_empleados_por_cargo',
        ],
    },
    {
        'nombre': 'Contador',
        'descripcion': 'Supervisa facturación, cobros y reportes financieros.',
        'codenames': [
            'compras.lista_facturas',
            'compras.detalle_factura',
            'cobranzas.listar_facturas',
            'cobranzas.ver_factura',
            'cobranzas.reporte_flujo_caja_mensual',
            'configuraciones_maestras.reporte_empresa',
            'documentos_fiscales.ver_dte',
            'documentos_fiscales.emitir_dte',
            'documentos_fiscales.cancelar_inutilizar',
        ],
    },
    {
        'nombre': 'Supervisor de taller',
        'descripcion': 'Supervisa mantenimientos y consumo de repuestos.',
        'codenames': [
            'inventario.listar_talleres',
            'inventario.detallar_taller',
            'inventario.agregar_taller',
            'inventario.editar_taller',
            'inventario.listar_mantenimientos',
            'inventario.detallar_mantenimiento',
            'inventario.agregar_mantenimiento',
            'inventario.editar_mantenimiento',
            'inventario.cambiar_estado_mantenimiento',
            'inventario.listar_repuestos',
            'inventario.detallar_repuesto',
            'inventario.reporte_inventario_general',
            'inventario.reporte_repuestos',
            'inventario.reporte_vehiculos',
            'inventario.reporte_movimientos_stock',
        ],
    },
]
