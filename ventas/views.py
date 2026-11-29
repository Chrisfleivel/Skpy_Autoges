"""
Vistas de la app ventas: reportes de ventas por vendedor y por sucursal,
y el reporte de margen de ganancia por vendedor y sucursal.
"""

from datetime import datetime, timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.shortcuts import render
from django.utils import timezone

from seguridad_usuarios.decorators import revisar_permiso
from configuraciones_maestras.models import Factura
from configuraciones_maestras.pdf import exportar_reporte_a_pdf
from ventas.models import Venta


def _fecha_reporte(valor_raw, fecha_default):
    """Parsea una fecha del GET; devuelve la default si no viene o es inválida."""
    if valor_raw:
        try:
            return datetime.strptime(valor_raw, '%Y-%m-%d').date()
        except ValueError:
            pass
    return fecha_default


def _ventas_del_periodo(fecha_inicio, fecha_hasta):
    """Ventas confirmadas (excluye borradores) de un periodo."""
    return (
        Venta.objects
        .select_related('empleado', 'sucursal')
        .filter(creado__date__gte=fecha_inicio, creado__date__lte=fecha_hasta)
        .exclude(estado='BORRADOR')
    )


def _tiene_permiso_ventas(request, nombre_completo):
    """Indica si el usuario tiene un permiso por autenticación directa o por perfil/rol."""
    usuario = request.user
    if not usuario.is_authenticated:
        return False
    if usuario.is_superuser:
        return True
    if usuario.has_perm(nombre_completo):
        return True
    perfil = getattr(usuario, 'perfil', None)
    return bool(perfil and nombre_completo in perfil.permisos_asignados())


@revisar_permiso('ventas.reporte_ventas_por_vendedor')
def reporte_ventas_por_vendedor(request):
    """
    Reporte de ventas por vendedor en un periodo (fecha_inicio/fecha_hasta):
    monto total, cantidad de ventas y monto pagado.
    """
    return render(request, 'ventas/reporte_ventas_por_vendedor.html', _contexto_ventas_por_vendedor(request))


@revisar_permiso('ventas.reporte_ventas_por_vendedor')
def exportar_reporte_ventas_por_vendedor_pdf(request):
    """Exporta el reporte de ventas por vendedor a PDF."""
    return exportar_reporte_a_pdf(
        request,
        'ventas/reporte_ventas_por_vendedor_pdf.html',
        _contexto_ventas_por_vendedor(request),
        'reporte_ventas_por_vendedor.pdf',
    )


def _contexto_ventas_por_vendedor(request):
    """Contexto compartido por el reporte de ventas por vendedor y su PDF."""
    fecha_inicio = _fecha_reporte(request.GET.get('fecha_inicio'), timezone.localdate() - timedelta(days=6))
    fecha_hasta = _fecha_reporte(request.GET.get('fecha_hasta'), timezone.localdate())
    ventas = _ventas_del_periodo(fecha_inicio, fecha_hasta)

    return {
        'fecha_inicio': fecha_inicio,
        'fecha_hasta': fecha_hasta,
        'ventas_por_vendedor': list(
            ventas
            .values('empleado_id', 'empleado__nombre', 'empleado__apellidos')
            .annotate(cantidad=Count('id'), total=Sum('total'), pagado=Sum('monto_pagado'))
            .order_by('-total', 'empleado__nombre')
        ),
        'total_general': ventas.aggregate(t=Sum('total'))['t'] or 0,
    }


@revisar_permiso('ventas.reporte_ventas_por_sucursal')
def reporte_ventas_por_sucursal(request):
    """
    Reporte de ventas por sucursal en un periodo (fecha_inicio/fecha_hasta):
    monto total, cantidad de ventas y monto pagado.
    """
    return render(request, 'ventas/reporte_ventas_por_sucursal.html', _contexto_ventas_por_sucursal(request))


@revisar_permiso('ventas.reporte_ventas_por_sucursal')
def exportar_reporte_ventas_por_sucursal_pdf(request):
    """Exporta el reporte de ventas por sucursal a PDF."""
    return exportar_reporte_a_pdf(
        request,
        'ventas/reporte_ventas_por_sucursal_pdf.html',
        _contexto_ventas_por_sucursal(request),
        'reporte_ventas_por_sucursal.pdf',
    )


def _contexto_ventas_por_sucursal(request):
    """Contexto compartido por el reporte de ventas por sucursal y su PDF."""
    fecha_inicio = _fecha_reporte(request.GET.get('fecha_inicio'), timezone.localdate() - timedelta(days=6))
    fecha_hasta = _fecha_reporte(request.GET.get('fecha_hasta'), timezone.localdate())
    ventas = _ventas_del_periodo(fecha_inicio, fecha_hasta)

    return {
        'fecha_inicio': fecha_inicio,
        'fecha_hasta': fecha_hasta,
        'ventas_por_sucursal': list(
            ventas
            .values('sucursal_id', 'sucursal__nombre')
            .annotate(cantidad=Count('id'), total=Sum('total'), pagado=Sum('monto_pagado'))
            .order_by('-total', 'sucursal__nombre')
        ),
        'total_general': ventas.aggregate(t=Sum('total'))['t'] or 0,
    }


# --------------------------------------------------------------------------
# Reporte de margen de ganancia (B1)
# --------------------------------------------------------------------------

def _contexto_reporte_margen(request, dimension):
    """
    Contexto compartido del reporte de margen de ganancia por
    vendedor (``dimension='empleado'``) o por sucursal.
    """
    fecha_inicio = _fecha_reporte(request.GET.get('fecha_inicio'), timezone.localdate() - timedelta(days=6))
    fecha_hasta = _fecha_reporte(request.GET.get('fecha_hasta'), timezone.localdate())
    ventas = _ventas_del_periodo(fecha_inicio, fecha_hasta)

    rows = {}
    for venta in ventas.select_related('empleado', 'sucursal'):
        key = getattr(venta, dimension)
        row = rows.setdefault(key, {'cantidad': 0, 'total': Decimal('0.00'), 'costo': Decimal('0.00')})
        row['cantidad'] += 1
        row['total'] += Decimal(str(venta.total or 0))
        costo = Decimal('0.00')
        for item in venta.items.select_related('repuesto'):
            if item.repuesto is not None and item.cantidad:
                costo += Decimal(str(item.repuesto.costo_unitario or 0)) * item.cantidad
        row['costo'] += costo

    detalle = []
    for key, row in rows.items():
        detalle.append({
            'nombre': getattr(key, 'nombre', None) or 'Sin asignar',
            'cantidad': row['cantidad'],
            'total': row['total'],
            'costo': row['costo'],
            'margen': row['total'] - row['costo'],
        })
    detalle.sort(key=lambda r: -r['total'])

    return {
        'fecha_inicio': fecha_inicio,
        'fecha_hasta': fecha_hasta,
        'detalle': detalle,
    }


def _plantilla_margen(dimension):
    return (
        'ventas/reporte_margen_por_vendedor.html'
        if dimension == 'empleado'
        else 'ventas/reporte_margen_por_sucursal.html'
    )


def _plantilla_margen_pdf(dimension):
    return (
        'ventas/reporte_margen_por_vendedor_pdf.html'
        if dimension == 'empleado'
        else 'ventas/reporte_margen_por_sucursal_pdf.html'
    )


def _exportar_margen_pdf(request, dimension, archivo):
    return exportar_reporte_a_pdf(
        request,
        _plantilla_margen_pdf(dimension),
        _contexto_reporte_margen(request, dimension),
        archivo,
    )


@revisar_permiso('ventas.reporte_margen_por_vendedor')
def reporte_margen_por_vendedor(request):
    """Reporte de margen de ganancia por vendedor (Venta.total − costo de repuestos)."""
    return render(request, _plantilla_margen('empleado'), _contexto_reporte_margen(request, 'empleado'))


@revisar_permiso('ventas.reporte_margen_por_vendedor')
def exportar_reporte_margen_por_vendedor_pdf(request):
    """Exporta el reporte de margen por vendedor a PDF."""
    return _exportar_margen_pdf(request, 'empleado', 'reporte_margen_por_vendedor.pdf')


@revisar_permiso('ventas.reporte_margen_por_sucursal')
def reporte_margen_por_sucursal(request):
    """Reporte de margen de ganancia por sucursal (Venta.total − costo de repuestos)."""
    return render(request, _plantilla_margen('sucursal'), _contexto_reporte_margen(request, 'sucursal'))


@revisar_permiso('ventas.reporte_margen_por_sucursal')
def exportar_reporte_margen_por_sucursal_pdf(request):
    """Exporta el reporte de margen por sucursal a PDF."""
    return _exportar_margen_pdf(request, 'sucursal', 'reporte_margen_por_sucursal.pdf')


# --------------------------------------------------------------------------
# Centro de análisis de ventas (B1)
# --------------------------------------------------------------------------

def _contexto_analisis_ventas(request):
    """Contexto compartido del hub de análisis de ventas y facturas emitidas."""
    fecha_inicio = _fecha_reporte(request.GET.get('fecha_inicio'), timezone.localdate() - timedelta(days=6))
    fecha_hasta = _fecha_reporte(request.GET.get('fecha_hasta'), timezone.localdate())

    ventas = _ventas_del_periodo(fecha_inicio, fecha_hasta)
    facturas = (
        Factura.objects
        .select_related('moneda')
        .filter(fecha_emision__date__gte=fecha_inicio, fecha_emision__date__lte=fecha_hasta)
    )
    # Las anuladas se cuentan aparte, pero no suman al total facturado.
    facturas_vigentes = facturas.exclude(estado='ANULADA')

    ventas_por_moneda = list(
        ventas
        .values('moneda')
        .annotate(
            cantidad=Count('id'),
            total=Sum('total'),
            pagado=Sum('monto_pagado'),
            saldo=Sum('saldo_pendiente'),
        )
        .order_by('moneda')
    )
    facturas_por_moneda = list(
        facturas_vigentes
        .values('moneda__codigo')
        .annotate(
            cantidad=Count('id'),
            total=Sum('total'),
            iva=Sum('iva'),
            saldo=Sum('saldo_pendiente'),
        )
        .order_by('moneda__codigo')
    )

    # Serie diaria comparativa, agrupada también por moneda para no mezclar divisas.
    serie = {}
    for venta in ventas:
        moneda = venta.moneda or ''
        fecha = timezone.localtime(venta.creado).date()
        fila = serie.setdefault((fecha, moneda), {
            'fecha': fecha,
            'moneda': moneda,
            'cantidad_ventas': 0,
            'total_ventas': Decimal('0.00'),
            'cantidad_facturas': 0,
            'total_facturado': Decimal('0.00'),
        })
        fila['cantidad_ventas'] += 1
        fila['total_ventas'] += Decimal(str(venta.total or 0))

    for factura in facturas_vigentes:
        moneda = factura.moneda.codigo if factura.moneda_id else ''
        fecha = timezone.localtime(factura.fecha_emision).date()
        fila = serie.setdefault((fecha, moneda), {
            'fecha': fecha,
            'moneda': moneda,
            'cantidad_ventas': 0,
            'total_ventas': Decimal('0.00'),
            'cantidad_facturas': 0,
            'total_facturado': Decimal('0.00'),
        })
        fila['cantidad_facturas'] += 1
        fila['total_facturado'] += Decimal(str(factura.total or 0))

    secciones = [
        {
            'nombre': 'Ventas por vendedor',
            'descripcion': 'Monto total, cantidad de ventas y monto pagado por vendedor.',
            'icono': 'bi-person-violet',
            'url_name': 'reporte_ventas_por_vendedor',
            'permiso': 'ventas.reporte_ventas_por_vendedor',
        },
        {
            'nombre': 'Ventas por sucursal',
            'descripcion': 'Monto total, cantidad de ventas y monto pagado por sucursal.',
            'icono': 'bi-building',
            'url_name': 'reporte_ventas_por_sucursal',
            'permiso': 'ventas.reporte_ventas_por_sucursal',
        },
        {
            'nombre': 'Margen por vendedor',
            'descripcion': 'Margen de ganancia (total − costo de repuestos) por vendedor.',
            'icono': 'bi-graph-up-arrow',
            'url_name': 'reporte_margen_por_vendedor',
            'permiso': 'ventas.reporte_margen_por_vendedor',
        },
        {
            'nombre': 'Margen por sucursal',
            'descripcion': 'Margen de ganancia (total − costo de repuestos) por sucursal.',
            'icono': 'bi-bar-chart-line',
            'url_name': 'reporte_margen_por_sucursal',
            'permiso': 'ventas.reporte_margen_por_sucursal',
        },
        {
            'nombre': 'Facturas emitidas',
            'descripcion': 'Libro de facturas con número fiscal, estado y saldo.',
            'icono': 'bi-file-earmark-text',
            'url_name': 'lista_facturas',
            'permiso': 'cobranzas.listar_facturas',
        },
    ]
    for seccion in secciones:
        seccion['visible'] = _tiene_permiso_ventas(request, seccion['permiso'])

    return {
        'fecha_inicio': fecha_inicio,
        'fecha_hasta': fecha_hasta,
        'total_ventas': ventas.count(),
        'total_facturas': facturas.count(),
        'facturas_anuladas': facturas.filter(estado='ANULADA').count(),
        'ventas_por_moneda': ventas_por_moneda,
        'facturas_por_moneda': facturas_por_moneda,
        'facturas_por_estado': list(
            facturas.values('estado').annotate(cantidad=Count('id')).order_by('estado')
        ),
        'serie_diaria': sorted(
            serie.values(), key=lambda fila: (fila['fecha'], fila['moneda'])
        ),
        'dias_con_movimiento': len({fila['fecha'] for fila in serie.values()}),
        'secciones': [seccion for seccion in secciones if seccion['visible']],
    }


@revisar_permiso('ventas.analisis_ventas')
def analisis_ventas(request):
    """Centro de análisis de ventas: KPIs, serie diaria y accesos a informes."""
    return render(request, 'ventas/analisis_ventas.html', _contexto_analisis_ventas(request))
