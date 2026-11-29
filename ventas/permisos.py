"""
Permisos iniciales derivados de los decoradores @revisar_permiso en views.py.
"""


def generar_permisos_iniciales_ventas():
    """Devuelve los permisos declarados en los views de ventas."""
    return [
        {
            'codename': 'ventas.reporte_ventas_por_vendedor',
            'nombre': 'Reporte de Ventas por Vendedor',
            'descripcion': 'Permite ver el reporte de ventas agrupado por vendedor en un periodo.',
            'sector': 'Ventas'
        },
        {
            'codename': 'ventas.reporte_ventas_por_sucursal',
            'nombre': 'Reporte de Ventas por Sucursal',
            'descripcion': 'Permite ver el reporte de ventas agrupado por sucursal en un periodo.',
            'sector': 'Ventas'
        },
        {
            'codename': 'ventas.reporte_margen_por_vendedor',
            'nombre': 'Reporte de Margen por Vendedor',
            'descripcion': 'Permite ver el margen de ganancia (total − costo de repuestos) por vendedor en un periodo.',
            'sector': 'Ventas'
        },
        {
            'codename': 'ventas.reporte_margen_por_sucursal',
            'nombre': 'Reporte de Margen por Sucursal',
            'descripcion': 'Permite ver el margen de ganancia (total − costo de repuestos) por sucursal en un periodo.',
            'sector': 'Ventas'
        },
        {
            'codename': 'ventas.analisis_ventas',
            'nombre': 'Análisis de Ventas',
            'descripcion': 'Permite acceder al centro de análisis de ventas y facturas emitidas.',
            'sector': 'Ventas'
        },
    ]
