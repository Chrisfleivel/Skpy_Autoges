DEFAULT_SECTOR = 'Reposición de Stock'


def generar_permisos_iniciales_reposicion_stock():
    """Permisos iniciales para la gestión de solicitudes de reposición de stock."""
    return [
        {
            'codename': 'reposicion_stock.listar_solicitudes_de_reposicion',
            'nombre': 'Listar Solicitudes de Reposición',
            'descripcion': 'Permite ver la lista de solicitudes de reposición de stock.',
            'sector': DEFAULT_SECTOR,
        },
        {
            'codename': 'reposicion_stock.agregar_solicitud_de_reposicion',
            'nombre': 'Agregar Solicitud de Reposición',
            'descripcion': 'Permite agregar una nueva solicitud de reposición de stock.',
            'sector': DEFAULT_SECTOR,
        },
        {
            'codename': 'reposicion_stock.detallar_solicitud_de_reposicion',
            'nombre': 'Detalle de Solicitud de Reposición',
            'descripcion': 'Permite ver los detalles de una solicitud de reposición de stock.',
            'sector': DEFAULT_SECTOR,
        },
        {
            'codename': 'reposicion_stock.editar_solicitud_de_reposicion',
            'nombre': 'Editar Solicitud de Reposición',
            'descripcion': 'Permite editar una solicitud de reposición de stock.',
            'sector': DEFAULT_SECTOR,
        },
        {
            'codename': 'reposicion_stock.eliminar_solicitud_de_reposicion',
            'nombre': 'Eliminar Solicitud de Reposición',
            'descripcion': 'Permite eliminar una solicitud de reposición de stock.',
            'sector': DEFAULT_SECTOR,
        },
        {
            'codename': 'reposicion_stock.aprobar_solicitud_de_reposicion',
            'nombre': 'Aprobar Solicitud de Reposición',
            'descripcion': 'Permite aprobar una solicitud de reposición de stock.',
            'sector': DEFAULT_SECTOR,
        },
        {
            'codename': 'reposicion_stock.rechazar_solicitud_de_reposicion',
            'nombre': 'Rechazar Solicitud de Reposición',
            'descripcion': 'Permite rechazar una solicitud de reposición de stock.',
            'sector': DEFAULT_SECTOR,
        },
        {
            'codename': 'reposicion_stock.completar_solicitud_de_reposicion',
            'nombre': 'Completar Solicitud de Reposición',
            'descripcion': 'Permite marcar una solicitud de reposición como completada.',
            'sector': DEFAULT_SECTOR,
        },
        {
            'codename': 'reposicion_stock.cancelar_solicitud_de_reposicion',
            'nombre': 'Cancelar Solicitud de Reposición',
            'descripcion': 'Permite cancelar una solicitud de reposición de stock.',
            'sector': DEFAULT_SECTOR,
        },
    ]
