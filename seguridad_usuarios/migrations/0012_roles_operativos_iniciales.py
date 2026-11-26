"""
Crea los roles operativos iniciales con permisos limitados.

Idempotente: usa ``get_or_create``. Si todavía no hay Permisos cargados (BD
recién migrada), crea igual los roles; ``manage.py crear_roles`` asigna los
permisos después de ``cargar_permisos``.

Nota: las definiciones están repetidas aquí (en vez de importarse del módulo
de la app) para que la migración sea autocontenida. Mantener sincronizado con
``seguridad_usuarios/roles_operativos.py``.
"""

from django.db import migrations


ROLES_OPERATIVOS = [{'nombre': 'Cajero',
  'descripcion': 'Maneja caja, cobros y arqueos de la sucursal.',
  'codenames': ['cobranzas.panel_caja',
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
                'clientes_pedidos.listar_pedidos']},
 {'nombre': 'Despachante',
  'descripcion': 'Gestiona despachos y documentación de salida.',
  'codenames': ['cobranzas.lista_pedidos_despacho',
                'clientes_pedidos.detallar_pedido',
                'clientes_pedidos.exportar_pedido_pdf']},
 {'nombre': 'Vendedor',
  'descripcion': 'Atiende pedidos y ventas a clientes.',
  'codenames': ['clientes_pedidos.listar_pedidos',
                'clientes_pedidos.listar_clientes',
                'clientes_pedidos.detallar_cliente',
                'clientes_pedidos.agregar_cliente',
                'clientes_pedidos.editar_cliente',
                'clientes_pedidos.realizar_pedido',
                'clientes_pedidos.detallar_pedido',
                'clientes_pedidos.exportar_pedido_pdf',
                'clientes_pedidos.reporte_pedidos_pendientes',
                'ventas.reporte_ventas_por_vendedor',
                'ventas.reporte_margen_por_vendedor']},
 {'nombre': 'Encargado de embarque',
  'descripcion': 'Controla embarques e importaciones.',
  'codenames': ['importaciones.listar_importaciones',
                'importaciones.agregar_importacion',
                'importaciones.detallar_importacion',
                'importaciones.editar_importacion',
                'importaciones.listar_documentos',
                'importaciones.agregar_documento',
                'importaciones.listar_conciliacion',
                'clientes_pedidos.realizar_pedido_abastecimiento']},
 {'nombre': 'RRHH',
  'descripcion': 'Gestiona empleados, contrataciones y legajos.',
  'codenames': ['seguridad_usuarios.listar_empleados',
                'seguridad_usuarios.detallar_empleado',
                'seguridad_usuarios.agregar_empleado',
                'seguridad_usuarios.editar_empleado',
                'seguridad_usuarios.reporte_empleados_por_sucursal',
                'seguridad_usuarios.reporte_empleados_por_cargo']},
 {'nombre': 'Contador',
  'descripcion': 'Supervisa facturación, cobros y reportes financieros.',
  'codenames': ['compras.lista_facturas',
                'compras.detalle_factura',
                'cobranzas.listar_facturas',
                'cobranzas.ver_factura',
                'cobranzas.reporte_flujo_caja_mensual',
                'configuraciones_maestras.reporte_empresa']},
 {'nombre': 'Supervisor de taller',
  'descripcion': 'Supervisa mantenimientos y consumo de repuestos.',
  'codenames': ['inventario.listar_talleres',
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
                'inventario.reporte_movimientos_stock']}]


def crear_roles_operativos(apps, schema_editor):
    Rol = apps.get_model('seguridad_usuarios', 'Rol')
    Permiso = apps.get_model('seguridad_usuarios', 'Permiso')

    hay_permisos = Permiso.objects.exists()
    for definicion in ROLES_OPERATIVOS:
        rol, _creado = Rol.objects.get_or_create(
            nombre=definicion['nombre'],
            defaults={'descripcion': definicion['descripcion']},
        )
        if hay_permisos:
            permisos = Permiso.objects.filter(codename__in=definicion['codenames'])
            if permisos.exists():
                rol.permisos.set(permisos)


class Migration(migrations.Migration):
    dependencies = [
        ('seguridad_usuarios', '0011_empleado_sucursal'),
    ]

    operations = [
        migrations.RunPython(crear_roles_operativos, migrations.RunPython.noop),
    ]
