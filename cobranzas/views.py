from datetime import datetime, timedelta
from decimal import Decimal
from io import BytesIO

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.db.models import Count, Q, Subquery, Sum
from django.core.exceptions import ValidationError
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.contrib import messages
from django.utils import timezone
from django.utils.dateparse import parse_date
from xhtml2pdf import pisa

from clientes_pedidos.models import Pedido
from configuraciones_maestras.models import Empresa, Factura, Sucursal
from configuraciones_maestras.csv import preparar_csv
from configuraciones_maestras.pdf import exportar_reporte_a_pdf
from seguridad_usuarios.decorators import revisar_permiso, revisar_permisos_roles
from seguridad_usuarios.models import Empleado

from .facturacion import (
    anular_factura,
    contexto_factura,
    datos_moneda,
    emitir_factura,
    generar_pdf_factura,
)
from .forms import AperturaCajaForm, CierreCajaForm
from .models import Caja, Pago, AperturaCaja, CierreCaja
from .services import obtener_ultimo_cobro, registrar_cobro_pedido


@revisar_permiso('cobranzas.agregar_venta')
def agregar_venta(request):
    """Vista para agregar una nueva venta."""
    return render(request, 'cobranzas/agregar_venta.html')


@revisar_permisos_roles(['cobranzas.panel_caja', 'cobranzas.cobrar_pedido'])
def panel_caja(request):
    """Panel principal de control de cajas por sucursal."""
    cajas = Caja.objects.select_related('sucursal', 'empleado_actual').all().order_by('sucursal__nombre', 'nombre')
    empleado = getattr(getattr(request.user, 'perfil', None), 'empleado', None) or getattr(request.user, 'empleado', None)
    caja_actual = None
    if empleado:
        caja_actual = Caja.objects.filter(estado='abierta', empleado_actual=empleado).select_related('sucursal').first()
    return render(request, 'cobranzas/panel_caja.html', {
        'cajas': cajas,
        'empleado': empleado,
        'caja_actual': caja_actual,
    })


@revisar_permisos_roles(['cobranzas.panel_caja', 'cobranzas.cobrar_pedido', 'cobranzas.cerrar_caja'])
def dashboard_caja(request):
    """Dashboard ejecutivo con resumen de caja y rendimiento del día."""
    fecha_raw = request.GET.get('fecha') or timezone.localdate().isoformat()
    try:
        fecha = datetime.strptime(fecha_raw, '%Y-%m-%d').date()
    except ValueError:
        fecha = timezone.localdate()

    pagos = Pago.objects.filter(fecha_pago__date=fecha).select_related('caja', 'sucursal', 'empleado')
    pagos_ayer = Pago.objects.filter(fecha_pago__date=fecha - timedelta(days=1)).select_related('caja', 'sucursal', 'empleado')
    total_cobrado = sum((p.monto for p in pagos), Decimal('0.00'))
    total_efectivo = sum(
        (p.monto for p in pagos if str(p.metodo_pago).lower() == 'efectivo'),
        Decimal('0.00'),
    )
    total_transferencia = sum(
        (p.monto for p in pagos if str(p.metodo_pago).lower() in {'transferencia', 'transferencia bancaria', 'banco'}),
        Decimal('0.00'),
    )
    total_ayer = sum((p.monto for p in pagos_ayer), Decimal('0.00'))
    total_pagos_hoy = pagos.count()
    ticket_promedio = (total_cobrado / total_pagos_hoy) if total_pagos_hoy else Decimal('0.00')
    crecimiento = ((total_cobrado - total_ayer) / total_ayer * Decimal('100')) if total_ayer else Decimal('0.00')
    cajas_abiertas = Caja.objects.filter(estado='abierta').count()

    # Agrupamos en Python para no inyectar `%H` en SQL. Con parámetros y DEBUG,
    # Django formatea `last_executed_query` con `sql % params` y `%H` rompe.
    tendencia_por_hora = {}
    for pago in pagos:
        if timezone.is_aware(pago.fecha_pago):
            hora_pago = timezone.localtime(pago.fecha_pago).hour
        else:
            hora_pago = pago.fecha_pago.hour
        agrupado = tendencia_por_hora.setdefault(hora_pago, {'total': Decimal('0.00'), 'cantidad': 0})
        agrupado['total'] += pago.monto or Decimal('0.00')
        agrupado['cantidad'] += 1

    tendencia_hora = []
    for hora in sorted(tendencia_por_hora):
        total_hora = tendencia_por_hora[hora]['total']
        tendencia_hora.append({
            'hora': f"{hora:02d}:00",
            'total': total_hora,
            'cantidad': tendencia_por_hora[hora]['cantidad'],
            'pct': (total_hora / total_cobrado * Decimal('100')) if total_cobrado else Decimal('0.00'),
        })

    top_sucursal = []
    for item in pagos.values('sucursal_id', 'sucursal__nombre').annotate(total=Sum('monto')).order_by('-total')[:5]:
        top_sucursal.append({
            'nombre': item.get('sucursal__nombre') or 'Sin sucursal',
            'total': item.get('total') or Decimal('0.00'),
        })

    top_empleado = []
    for item in pagos.values('empleado_id', 'empleado__nombre', 'empleado__apellidos').annotate(total=Sum('monto')).order_by('-total')[:5]:
        nombre = item.get('empleado__nombre') or ''
        apellidos = item.get('empleado__apellidos') or ''
        empleado_nombre = f'{nombre} {apellidos}'.strip() or 'Sin empleado'
        top_empleado.append({
            'nombre': empleado_nombre,
            'total': item.get('total') or Decimal('0.00'),
        })

    return render(request, 'cobranzas/dashboard_caja.html', {
        'fecha': fecha,
        'pagos': pagos.order_by('-fecha_pago'),
        'total_cobrado': total_cobrado,
        'total_efectivo': total_efectivo,
        'total_transferencia': total_transferencia,
        'ticket_promedio': ticket_promedio,
        'crecimiento': crecimiento,
        'total_ayer': total_ayer,
        'total_pagos_hoy': total_pagos_hoy,
        'cajas_abiertas': cajas_abiertas,
        'tendencia_hora': tendencia_hora,
        'top_sucursal': top_sucursal,
        'top_empleado': top_empleado,
    })


@revisar_permisos_roles(['cobranzas.panel_caja', 'cobranzas.cobrar_pedido', 'cobranzas.cerrar_caja'])
def reporte_caja(request):
    """Reporte de caja por rango de fechas con análisis por día, sucursal y empleado."""
    return render(request, 'cobranzas/reporte_caja.html', _contexto_reporte_caja(request))


@revisar_permisos_roles(['cobranzas.panel_caja', 'cobranzas.cobrar_pedido', 'cobranzas.cerrar_caja'])
def exportar_reporte_caja_pdf(request):
    """Exporta el resumen de caja a PDF (mismo rango de fechas que el HTML)."""
    return exportar_reporte_a_pdf(
        request,
        'cobranzas/reporte_caja_pdf.html',
        _contexto_reporte_caja(request),
        'reporte_caja.pdf',
    )


def _filtros_reporte_caja(request):
    """Periodo y caja opcional compartidos por el resumen, su PDF y su CSV."""
    fecha_inicio_raw = request.GET.get('fecha_inicio') or (timezone.localdate() - timedelta(days=6)).isoformat()
    fecha_fin_raw = request.GET.get('fecha_fin') or timezone.localdate().isoformat()

    try:
        fecha_inicio = datetime.strptime(fecha_inicio_raw, '%Y-%m-%d').date()
    except ValueError:
        fecha_inicio = timezone.localdate() - timedelta(days=6)

    try:
        fecha_fin = datetime.strptime(fecha_fin_raw, '%Y-%m-%d').date()
    except ValueError:
        fecha_fin = timezone.localdate()

    if fecha_fin < fecha_inicio:
        fecha_inicio, fecha_fin = fecha_fin, fecha_inicio

    cajas_disponibles = Caja.objects.select_related('sucursal').order_by('sucursal__nombre', 'nombre')
    caja_id = (request.GET.get('caja') or '').strip()
    caja_seleccionada = cajas_disponibles.filter(pk=int(caja_id)).first() if caja_id.isdigit() else None

    return {
        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
        'caja_seleccionada': caja_seleccionada,
        'cajas_disponibles': cajas_disponibles,
    }


def _contexto_reporte_caja(request):
    """Contexto compartido por el resumen de caja y su PDF."""
    filtros = _filtros_reporte_caja(request)
    fecha_inicio = filtros['fecha_inicio']
    fecha_fin = filtros['fecha_fin']

    pagos = Pago.objects.filter(fecha_pago__date__range=[fecha_inicio, fecha_fin])
    if filtros['caja_seleccionada']:
        pagos = pagos.filter(caja=filtros['caja_seleccionada'])
    pagos = pagos.select_related('caja', 'sucursal', 'empleado')
    total_cobrado = sum((p.monto for p in pagos), Decimal('0.00'))
    total_efectivo = sum(
        (p.monto for p in pagos if str(p.metodo_pago).lower() == 'efectivo'),
        Decimal('0.00'),
    )
    total_transferencia = sum(
        (p.monto for p in pagos if str(p.metodo_pago).lower() in {'transferencia', 'transferencia bancaria', 'banco'}),
        Decimal('0.00'),
    )

    pagos_por_dia = list(
        pagos.values('fecha_pago__date').annotate(total=Sum('monto')).order_by('fecha_pago__date')
    )
    total_por_dia = {item['fecha_pago__date']: item['total'] or Decimal('0.00') for item in pagos_por_dia}

    serie_dias = []
    actual = fecha_inicio
    while actual <= fecha_fin:
        serie_dias.append({
            'fecha': actual,
            'total': total_por_dia.get(actual, Decimal('0.00')),
        })
        actual += timedelta(days=1)

    detalle_sucursales = list(
        pagos.values('sucursal_id', 'sucursal__nombre').annotate(total=Sum('monto')).order_by('-total')
    )
    detalle_empleados = list(
        pagos.values('empleado_id', 'empleado__nombre', 'empleado__apellidos').annotate(total=Sum('monto')).order_by('-total')
    )

    return {
        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
        'pagos': pagos.order_by('-fecha_pago'),
        'total_cobrado': total_cobrado,
        'total_efectivo': total_efectivo,
        'total_transferencia': total_transferencia,
        'serie_dias': serie_dias,
        'detalle_sucursales': detalle_sucursales,
        'detalle_empleados': detalle_empleados,
        'caja_seleccionada': filtros['caja_seleccionada'],
        'cajas_disponibles': filtros['cajas_disponibles'],
    }


@revisar_permisos_roles(['cobranzas.panel_caja', 'cobranzas.cobrar_pedido', 'cobranzas.cerrar_caja'])
def exportar_reporte_caja_csv(request):
    """Exporta el resumen de caja a CSV para un rango determinado."""
    filtros = _filtros_reporte_caja(request)
    fecha_inicio = filtros['fecha_inicio']
    fecha_fin = filtros['fecha_fin']

    pagos = Pago.objects.filter(fecha_pago__date__range=[fecha_inicio, fecha_fin])
    if filtros['caja_seleccionada']:
        pagos = pagos.filter(caja=filtros['caja_seleccionada'])
    pagos = pagos.select_related('sucursal', 'empleado', 'caja').order_by('fecha_pago')

    nombre = f'reporte_caja_{fecha_inicio}_a_{fecha_fin}.csv'
    response, writer = preparar_csv(nombre, 'Resumen de caja')
    writer.writerow(['Fecha', 'Sucursal', 'Empleado', 'Caja', 'Metodo', 'Monto'])
    for pago in pagos:
        writer.writerow([
            pago.fecha_pago.strftime('%Y-%m-%d %H:%M:%S'),
            pago.sucursal.nombre if pago.sucursal else '-',
            str(pago.empleado) if pago.empleado else '-',
            pago.caja.nombre if pago.caja else '-',
            pago.metodo_pago,
            str(pago.monto),
        ])
    return response


@revisar_permisos_roles(['cobranzas.panel_caja', 'cobranzas.cobrar_pedido', 'cobranzas.cerrar_caja'])
def analisis_movimientos_caja(request, caja_id):
    """Línea de tiempo de aperturas, pagos y cierres de una caja."""
    return render(
        request,
        'cobranzas/analisis_movimientos_caja.html',
        _contexto_analisis_movimientos_caja(request, caja_id),
    )


@revisar_permisos_roles(['cobranzas.panel_caja', 'cobranzas.cobrar_pedido', 'cobranzas.cerrar_caja'])
def exportar_analisis_movimientos_caja_pdf(request, caja_id):
    """Descarga el análisis de movimientos de una caja en PDF."""
    return exportar_reporte_a_pdf(
        request,
        'cobranzas/analisis_movimientos_caja_pdf.html',
        _contexto_analisis_movimientos_caja(request, caja_id),
        f'analisis_movimientos_caja_{caja_id}.pdf',
    )


def _contexto_analisis_movimientos_caja(request, caja_id):
    """Contexto compartido por el análisis de movimientos y su PDF."""
    caja = get_object_or_404(Caja.objects.select_related('sucursal'), pk=caja_id)
    filtros = _filtros_reporte_caja(request)
    fecha_inicio = filtros['fecha_inicio']
    fecha_fin = filtros['fecha_fin']

    aperturas = list(
        caja.aperturas.filter(fecha_hora__date__range=[fecha_inicio, fecha_fin])
        .select_related('empleado').order_by('fecha_hora')
    )
    pagos = list(
        caja.pagos.filter(fecha_pago__date__range=[fecha_inicio, fecha_fin])
        .select_related('empleado', 'sucursal').order_by('fecha_pago')
    )
    cierres = list(
        caja.cierres.filter(fecha_hora__date__range=[fecha_inicio, fecha_fin])
        .select_related('empleado').order_by('fecha_hora')
    )

    eventos = []
    for apertura in aperturas:
        eventos.append({
            'tipo': 'apertura',
            'fecha_hora': apertura.fecha_hora,
            'titulo': 'Apertura de caja',
            'detalle': f'Monto inicial: {apertura.monto_inicial}',
            'empleado': apertura.empleado,
            'monto': apertura.monto_inicial,
        })
    for pago in pagos:
        detalle = f'{pago.metodo_pago} · {pago.get_estado_display()}'
        if pago.vuelto:
            detalle += f' · Vuelto: {pago.vuelto}'
        eventos.append({
            'tipo': 'pago',
            'fecha_hora': pago.fecha_pago,
            'titulo': 'Cobro registrado',
            'detalle': detalle,
            'empleado': pago.empleado,
            'monto': pago.monto,
        })
    for cierre in cierres:
        eventos.append({
            'tipo': 'cierre',
            'fecha_hora': cierre.fecha_hora,
            'titulo': 'Cierre de caja',
            'detalle': f'Esperado: {cierre.monto_esperado} · Diferencia: {cierre.diferencia}',
            'empleado': cierre.empleado,
            'monto': cierre.monto_real,
        })
    eventos.sort(key=lambda evento: evento['fecha_hora'])

    total_cobrado = sum((pago.monto or Decimal('0.00') for pago in pagos), Decimal('0.00'))
    total_efectivo = sum(
        (pago.monto or Decimal('0.00') for pago in pagos if pago.es_efectivo),
        Decimal('0.00'),
    )
    total_transferencia = sum(
        (
            pago.monto or Decimal('0.00')
            for pago in pagos
            if str(pago.metodo_pago).lower() in {'transferencia', 'transferencia bancaria', 'banco'}
        ),
        Decimal('0.00'),
    )

    return {
        'caja': caja,
        'sucursal': caja.sucursal,
        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
        'eventos': eventos,
        'total_cobrado': total_cobrado,
        'total_efectivo': total_efectivo,
        'total_transferencia': total_transferencia,
        'total_vuelto': sum((pago.vuelto or Decimal('0.00') for pago in pagos), Decimal('0.00')),
        'cantidad_pagos': len(pagos),
        'cantidad_aperturas': len(aperturas),
        'cantidad_cierres': len(cierres),
        'monto_aperturas': sum((a.monto_inicial or Decimal('0.00') for a in aperturas), Decimal('0.00')),
        'monto_cierres': sum((c.monto_real or Decimal('0.00') for c in cierres), Decimal('0.00')),
        'diferencia_cierres': sum((c.diferencia or Decimal('0.00') for c in cierres), Decimal('0.00')),
    }


@revisar_permisos_roles(['cobranzas.panel_caja', 'cobranzas.cobrar_pedido', 'cobranzas.cerrar_caja'])
def reporte_comparativo(request):
    """Reporte comparativo de tendencia por sucursal y empleado contra el período anterior."""
    try:
        dias = int(request.GET.get('dias', '7'))
    except ValueError:
        dias = 7
    dias = max(1, min(dias, 90))

    fecha_fin = timezone.localdate()
    fecha_inicio = fecha_fin - timedelta(days=dias - 1)
    periodo_anterior_fin = fecha_inicio - timedelta(days=1)
    periodo_anterior_inicio = periodo_anterior_fin - timedelta(days=dias - 1)

    pagos_actual = Pago.objects.filter(fecha_pago__date__range=[fecha_inicio, fecha_fin]).select_related('sucursal', 'empleado')
    pagos_anterior = Pago.objects.filter(fecha_pago__date__range=[periodo_anterior_inicio, periodo_anterior_fin]).select_related('sucursal', 'empleado')

    total_actual = sum((p.monto for p in pagos_actual), Decimal('0.00'))
    total_anterior = sum((p.monto for p in pagos_anterior), Decimal('0.00'))
    diferencia_total = total_actual - total_anterior
    variacion_total = (diferencia_total / total_anterior * Decimal('100')) if total_anterior else Decimal('0.00')

    tendencia = []
    fecha_actual = fecha_inicio
    while fecha_actual <= fecha_fin:
        total_dia = pagos_actual.filter(fecha_pago__date=fecha_actual).aggregate(total=Sum('monto'))['total'] or Decimal('0.00')
        tendencia.append({
            'fecha': fecha_actual,
            'total': total_dia,
        })
        fecha_actual += timedelta(days=1)

    por_sucursal = []
    max_sucursal = Decimal('0.00')
    for item in pagos_actual.values('sucursal_id', 'sucursal__nombre').annotate(total=Sum('monto')).order_by('-total'):
        nombre = item.get('sucursal__nombre') or 'Sin sucursal'
        total = item.get('total') or Decimal('0.00')
        if total > max_sucursal:
            max_sucursal = total
        prev_total = pagos_anterior.filter(sucursal_id=item['sucursal_id']).aggregate(total=Sum('monto'))['total'] or Decimal('0.00')
        diferencia = total - prev_total
        variacion = (diferencia / prev_total * Decimal('100')) if prev_total else Decimal('0.00')
        por_sucursal.append({
            'nombre': nombre,
            'total': total,
            'anterior': prev_total,
            'diferencia': diferencia,
            'variacion': variacion,
            'porcentaje': (total / max(total_actual, Decimal('0.01')) * Decimal('100')) if total_actual else Decimal('0.00'),
        })

    por_empleado = []
    max_empleado = Decimal('0.00')
    for item in pagos_actual.values('empleado_id', 'empleado__nombre', 'empleado__apellidos').annotate(total=Sum('monto')).order_by('-total'):
        nombre = item.get('empleado__nombre') or ''
        apellidos = item.get('empleado__apellidos') or ''
        empleado_nombre = f'{nombre} {apellidos}'.strip() or 'Sin empleado'
        total = item.get('total') or Decimal('0.00')
        if total > max_empleado:
            max_empleado = total
        prev_total = pagos_anterior.filter(empleado_id=item['empleado_id']).aggregate(total=Sum('monto'))['total'] or Decimal('0.00')
        diferencia = total - prev_total
        variacion = (diferencia / prev_total * Decimal('100')) if prev_total else Decimal('0.00')
        por_empleado.append({
            'nombre': empleado_nombre,
            'total': total,
            'anterior': prev_total,
            'diferencia': diferencia,
            'variacion': variacion,
            'porcentaje': (total / max(total_actual, Decimal('0.01')) * Decimal('100')) if total_actual else Decimal('0.00'),
        })

    return render(request, 'cobranzas/reporte_comparativo.html', {
        'dias': dias,
        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
        'periodo_anterior_inicio': periodo_anterior_inicio,
        'periodo_anterior_fin': periodo_anterior_fin,
        'total_actual': total_actual,
        'total_anterior': total_anterior,
        'diferencia_total': diferencia_total,
        'variacion_total': variacion_total,
        'tendencia': tendencia,
        'por_sucursal': por_sucursal,
        'por_empleado': por_empleado,
        'max_sucursal': max_sucursal,
        'max_empleado': max_empleado,
    })


@revisar_permisos_roles(['cobranzas.panel_caja', 'cobranzas.cobrar_pedido', 'cobranzas.cerrar_caja'])
def reporte_comparativo_pdf(request):
    """Genera un PDF del reporte comparativo para compartir o enviar por email."""
    dias = 7
    try:
        dias = int(request.GET.get('dias', '7'))
    except ValueError:
        dias = 7
    dias = max(1, min(dias, 90))

    fecha_fin = timezone.localdate()
    fecha_inicio = fecha_fin - timedelta(days=dias - 1)
    periodo_anterior_fin = fecha_inicio - timedelta(days=1)
    periodo_anterior_inicio = periodo_anterior_fin - timedelta(days=dias - 1)

    pagos_actual = Pago.objects.filter(fecha_pago__date__range=[fecha_inicio, fecha_fin]).select_related('sucursal', 'empleado')
    pagos_anterior = Pago.objects.filter(fecha_pago__date__range=[periodo_anterior_inicio, periodo_anterior_fin]).select_related('sucursal', 'empleado')

    total_actual = sum((p.monto for p in pagos_actual), Decimal('0.00'))
    total_anterior = sum((p.monto for p in pagos_anterior), Decimal('0.00'))
    diferencia_total = total_actual - total_anterior
    variacion_total = (diferencia_total / total_anterior * Decimal('100')) if total_anterior else Decimal('0.00')

    por_sucursal = []
    for item in pagos_actual.values('sucursal_id', 'sucursal__nombre').annotate(total=Sum('monto')).order_by('-total'):
        nombre = item.get('sucursal__nombre') or 'Sin sucursal'
        total = item.get('total') or Decimal('0.00')
        prev_total = pagos_anterior.filter(sucursal_id=item['sucursal_id']).aggregate(total=Sum('monto'))['total'] or Decimal('0.00')
        por_sucursal.append({
            'nombre': nombre,
            'total': total,
            'prev_total': prev_total,
            'diferencia': total - prev_total,
        })

    por_empleado = []
    for item in pagos_actual.values('empleado_id', 'empleado__nombre', 'empleado__apellidos').annotate(total=Sum('monto')).order_by('-total'):
        nombre = item.get('empleado__nombre') or ''
        apellidos = item.get('empleado__apellidos') or ''
        empleado_nombre = f'{nombre} {apellidos}'.strip() or 'Sin empleado'
        total = item.get('total') or Decimal('0.00')
        prev_total = pagos_anterior.filter(empleado_id=item['empleado_id']).aggregate(total=Sum('monto'))['total'] or Decimal('0.00')
        por_empleado.append({
            'nombre': empleado_nombre,
            'total': total,
            'prev_total': prev_total,
            'diferencia': total - prev_total,
        })

    context = {
        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
        'periodo_anterior_inicio': periodo_anterior_inicio,
        'periodo_anterior_fin': periodo_anterior_fin,
        'total_actual': total_actual,
        'total_anterior': total_anterior,
        'diferencia_total': diferencia_total,
        'variacion_total': variacion_total,
        'por_sucursal': por_sucursal,
        'por_empleado': por_empleado,
    }

    html = render_to_string('cobranzas/reporte_comparativo_pdf.html', context)
    pdf_buffer = BytesIO()
    pdf_status = pisa.CreatePDF(BytesIO(html.encode('UTF-8')), pdf_buffer)
    if pdf_status.err:
        return HttpResponse('Error al generar el PDF del reporte comparativo.', status=500)

    response = HttpResponse(pdf_buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="reporte_comparativo.pdf"'
    return response


@revisar_permisos_roles(['cobranzas.panel_caja', 'cobranzas.cobrar_pedido', 'cobranzas.cerrar_caja'])
def reporte_comparativo_csv(request):
    """Exporta el reporte comparativo como CSV compatible con Excel."""
    try:
        dias = int(request.GET.get('dias', '7'))
    except ValueError:
        dias = 7
    dias = max(1, min(dias, 90))

    fecha_fin = timezone.localdate()
    fecha_inicio = fecha_fin - timedelta(days=dias - 1)
    periodo_anterior_fin = fecha_inicio - timedelta(days=1)
    periodo_anterior_inicio = periodo_anterior_fin - timedelta(days=dias - 1)

    pagos_actual = Pago.objects.filter(fecha_pago__date__range=[fecha_inicio, fecha_fin]).select_related('sucursal', 'empleado')
    pagos_anterior = Pago.objects.filter(fecha_pago__date__range=[periodo_anterior_inicio, periodo_anterior_fin]).select_related('sucursal', 'empleado')

    total_actual = sum((p.monto for p in pagos_actual), Decimal('0.00'))
    total_anterior = sum((p.monto for p in pagos_anterior), Decimal('0.00'))
    diferencia_total = total_actual - total_anterior

    response, writer = preparar_csv('reporte_comparativo.csv', 'Reporte comparativo')
    writer.writerow(['Reporte comparativo de caja'])
    writer.writerow(['Periodo actual', f'{fecha_inicio} a {fecha_fin}'])
    writer.writerow(['Periodo anterior', f'{periodo_anterior_inicio} a {periodo_anterior_fin}'])
    writer.writerow([])
    writer.writerow(['Indicador', 'Valor'])
    writer.writerow(['Total cobrado', str(total_actual)])
    writer.writerow(['Total anterior', str(total_anterior)])
    writer.writerow(['Diferencia', str(diferencia_total)])
    writer.writerow([])
    writer.writerow(['Sucursal', 'Actual', 'Anterior', 'Diferencia'])
    for item in pagos_actual.values('sucursal_id', 'sucursal__nombre').annotate(total=Sum('monto')).order_by('-total'):
        nombre = item.get('sucursal__nombre') or 'Sin sucursal'
        total = item.get('total') or Decimal('0.00')
        prev_total = pagos_anterior.filter(sucursal_id=item['sucursal_id']).aggregate(total=Sum('monto'))['total'] or Decimal('0.00')
        writer.writerow([nombre, str(total), str(prev_total), str(total - prev_total)])

    writer.writerow([])
    writer.writerow(['Empleado', 'Actual', 'Anterior', 'Diferencia'])
    for item in pagos_actual.values('empleado_id', 'empleado__nombre', 'empleado__apellidos').annotate(total=Sum('monto')).order_by('-total'):
        nombre = item.get('empleado__nombre') or ''
        apellidos = item.get('empleado__apellidos') or ''
        empleado_nombre = f'{nombre} {apellidos}'.strip() or 'Sin empleado'
        total = item.get('total') or Decimal('0.00')
        prev_total = pagos_anterior.filter(empleado_id=item['empleado_id']).aggregate(total=Sum('monto'))['total'] or Decimal('0.00')
        writer.writerow([empleado_nombre, str(total), str(prev_total), str(total - prev_total)])

    return response


@revisar_permisos_roles(['cobranzas.panel_caja', 'cobranzas.cobrar_pedido', 'cobranzas.cerrar_caja'])
def resumen_dia(request):
    """Resumen financiero del día para cada caja y cierre de turno."""
    fecha_raw = request.GET.get('fecha') or timezone.localdate().isoformat()
    try:
        fecha = datetime.strptime(fecha_raw, '%Y-%m-%d').date()
    except ValueError:
        fecha = timezone.localdate()

    pagos = Pago.objects.filter(fecha_pago__date=fecha).select_related('caja', 'sucursal', 'empleado')
    pagos_ayer = Pago.objects.filter(fecha_pago__date=fecha - timedelta(days=1)).select_related('sucursal', 'empleado')
    cierres = CierreCaja.objects.filter(fecha_hora__date=fecha).select_related('caja', 'empleado')

    total_cobrado = sum((p.monto for p in pagos), Decimal('0.00'))
    total_efectivo = sum(
        (p.monto for p in pagos if str(p.metodo_pago).lower() == 'efectivo'),
        Decimal('0.00'),
    )
    total_transferencia = sum(
        (p.monto for p in pagos if str(p.metodo_pago).lower() in {'transferencia', 'transferencia bancaria', 'banco'}),
        Decimal('0.00'),
    )
    total_esperado = sum((c.monto_esperado for c in cierres), Decimal('0.00'))
    total_real = sum((c.monto_real for c in cierres), Decimal('0.00'))
    diferencia_total = sum((c.diferencia for c in cierres), Decimal('0.00'))

    resumen_por_sucursal = []
    hoy_por_sucursal = {}
    ayer_por_sucursal = {}
    for item in pagos.values('sucursal_id', 'sucursal__nombre').annotate(total=Sum('monto')).order_by('-total'):
        nombre = item.get('sucursal__nombre') or 'Sin sucursal'
        hoy_por_sucursal[nombre] = item.get('total') or Decimal('0.00')
    for item in pagos_ayer.values('sucursal_id', 'sucursal__nombre').annotate(total=Sum('monto')).order_by('-total'):
        nombre = item.get('sucursal__nombre') or 'Sin sucursal'
        ayer_por_sucursal[nombre] = item.get('total') or Decimal('0.00')
    for nombre, total in sorted(hoy_por_sucursal.items(), key=lambda x: x[1], reverse=True):
        total_ayer = ayer_por_sucursal.get(nombre, Decimal('0.00'))
        participacion = (total / total_cobrado * Decimal('100')) if total_cobrado else Decimal('0.00')
        diferencia_anterior = total - total_ayer
        resumen_por_sucursal.append({
            'nombre': nombre,
            'total': total,
            'participacion': participacion,
            'diferencia_anterior': diferencia_anterior,
        })

    resumen_por_empleado = []
    hoy_por_empleado = {}
    ayer_por_empleado = {}
    for item in pagos.values('empleado_id', 'empleado__nombre', 'empleado__apellidos').annotate(total=Sum('monto')).order_by('-total'):
        nombre = item.get('empleado__nombre') or ''
        apellidos = item.get('empleado__apellidos') or ''
        empleado_nombre = f'{nombre} {apellidos}'.strip() or 'Sin empleado'
        hoy_por_empleado[empleado_nombre] = item.get('total') or Decimal('0.00')
    for item in pagos_ayer.values('empleado_id', 'empleado__nombre', 'empleado__apellidos').annotate(total=Sum('monto')).order_by('-total'):
        nombre = item.get('empleado__nombre') or ''
        apellidos = item.get('empleado__apellidos') or ''
        empleado_nombre = f'{nombre} {apellidos}'.strip() or 'Sin empleado'
        ayer_por_empleado[empleado_nombre] = item.get('total') or Decimal('0.00')
    for nombre, total in sorted(hoy_por_empleado.items(), key=lambda x: x[1], reverse=True):
        total_ayer = ayer_por_empleado.get(nombre, Decimal('0.00'))
        participacion = (total / total_cobrado * Decimal('100')) if total_cobrado else Decimal('0.00')
        diferencia_anterior = total - total_ayer
        resumen_por_empleado.append({
            'nombre': nombre,
            'total': total,
            'participacion': participacion,
            'diferencia_anterior': diferencia_anterior,
        })

    return render(request, 'cobranzas/resumen_dia.html', {
        'fecha': fecha,
        'fecha_anterior': fecha - timedelta(days=1),
        'pagos': pagos.order_by('-fecha_pago'),
        'cierres': cierres.order_by('-fecha_hora'),
        'total_cobrado': total_cobrado,
        'total_efectivo': total_efectivo,
        'total_transferencia': total_transferencia,
        'total_esperado': total_esperado,
        'total_real': total_real,
        'diferencia_total': diferencia_total,
        'resumen_por_sucursal': resumen_por_sucursal,
        'resumen_por_empleado': resumen_por_empleado,
    })


@revisar_permisos_roles(['cobranzas.abrir_caja', 'cobranzas.cobrar_pedido'])
def abrir_caja(request, caja_id=None):
    """Abre una caja y registra el monto inicial."""
    caja = get_object_or_404(Caja, pk=caja_id) if caja_id else None
    form = AperturaCajaForm(request.POST or None)

    if request.method == 'POST' and form.is_valid():
        empleado = getattr(getattr(request.user, 'perfil', None), 'empleado', None) or getattr(request.user, 'empleado', None)
        if not empleado:
            messages.error(request, 'No se pudo determinar el empleado asociado a este usuario.')
            return redirect('panel_caja')

        if caja is None:
            caja = Caja.objects.create(
                sucursal=form.cleaned_data.get('sucursal') or Sucursal.objects.first(),
                nombre=form.cleaned_data.get('nombre') or f"Caja {Caja.objects.count() + 1}",
                estado='cerrada',
            )

        caja.abrir(
            empleado=empleado,
            monto_inicial=form.cleaned_data['monto_inicial'],
            observaciones=form.cleaned_data.get('observaciones', '')
        )
        AperturaCaja.objects.create(
            caja=caja,
            empleado=empleado,
            monto_inicial=form.cleaned_data['monto_inicial'],
            observaciones=form.cleaned_data.get('observaciones', '')
        )
        messages.success(request, f'Caja abierta correctamente: {caja.nombre}')
        return redirect('panel_caja')

    return render(request, 'cobranzas/abrir_caja.html', {
        'caja': caja,
        'form': form,
        'sucursales': Sucursal.objects.filter(activa=True),
    })


@revisar_permisos_roles(['cobranzas.cerrar_caja', 'cobranzas.cobrar_pedido'])
def cerrar_caja(request, caja_id):
    """Cierra una caja y registra el arqueo del día."""
    caja = get_object_or_404(Caja, pk=caja_id)
    form = CierreCajaForm(request.POST or None, initial={'monto_real': caja.saldo_actual})

    if request.method == 'POST' and form.is_valid():
        empleado = getattr(getattr(request.user, 'perfil', None), 'empleado', None) or getattr(request.user, 'empleado', None)
        if not empleado:
            messages.error(request, 'No se pudo determinar el empleado asociado a este usuario.')
            return redirect('panel_caja')

        monto_esperado = Decimal(str(caja.saldo_actual))
        monto_real = form.cleaned_data['monto_real']
        diferencia = Decimal(str(monto_real)) - monto_esperado

        caja.cerrar(
            empleado=empleado,
            monto_real=monto_real,
            observaciones=form.cleaned_data.get('observaciones', '')
        )
        CierreCaja.objects.create(
            caja=caja,
            empleado=empleado,
            monto_esperado=monto_esperado,
            monto_real=monto_real,
            diferencia=diferencia,
            observaciones=form.cleaned_data.get('observaciones', '')
        )
        messages.success(request, f'Caja cerrada correctamente: {caja.nombre}')
        return redirect('panel_caja')

    return render(request, 'cobranzas/cerrar_caja.html', {'caja': caja, 'form': form})


@revisar_permiso('cobranzas.lista_pedidos_cobranzas')
def lista_pedidos_cobranzas(request):
    """Lista de pedidos aprobados que requieren confirmación de pago o facturación."""
    estado = request.GET.get('estado')
    tipo = request.GET.get('tipo')
    qs = Pedido.objects.all()
    if estado:
        qs = qs.filter(estado=estado)
    else:
        qs = qs.filter(estado__in=[
            'aprobado', 'cobranzas', 'pendiente_cobro', 'facturado_contado', 'transferencia_en_tramite', 'pagado'
        ])
    if tipo:
        # tipo puede ser 'repuesto' o 'vehiculo' (venta_tipo)
        qs = qs.filter(venta_tipo=tipo)
    pedidos = qs.order_by('-fecha_pedido')
    return render(request, 'cobranzas/lista_pedidos_cobranzas.html', {'pedidos': pedidos})


# Estados del flujo de venta. El listado de cobranza no muestra los estados
# propios de búsqueda, abastecimiento ni importación.
ESTADOS_PEDIDO_VENTA = [
    'pendiente', 'pendiente_aprovacion', 'aprobado', 'cobranzas',
    'pendiente_cobro', 'pagado', 'facturado_contado', 'facturado',
    'transferencia_en_tramite', 'completado', 'cancelado', 'rechazado',
]
ESTADOS_PEDIDO_VENTA_CHOICES = [
    (estado, dict(Pedido.ESTADO_PEDIDO).get(estado, estado))
    for estado in ESTADOS_PEDIDO_VENTA
]
# Las opciones del combo salen del modelo para no duplicar las etiquetas.
TIPOS_VENTA_PEDIDO_CHOICES = Pedido._meta.get_field('venta_tipo').choices


def _pedidos_venta_filtrados(request):
    """Devuelve el queryset de pedidos de venta filtrado y los valores de los filtros."""
    pedidos = Pedido.objects.filter(tipo='venta').select_related(
        'cliente', 'sucursal', 'vendedor', 'moneda',
    )
    filtros = {
        'search_query': (request.GET.get('search_query') or '').strip(),
        'estado': (request.GET.get('estado') or '').strip(),
        'venta_tipo': (request.GET.get('venta_tipo') or '').strip(),
        'sucursal_id': (request.GET.get('sucursal_id') or '').strip(),
        'vendedor_id': (request.GET.get('vendedor_id') or '').strip(),
        'fecha_desde': (request.GET.get('fecha_desde') or '').strip(),
        'fecha_hasta': (request.GET.get('fecha_hasta') or '').strip(),
    }

    if filtros['search_query']:
        # El distinct evita repetir un pedido cuando coincide más de un ítem.
        pedidos = pedidos.filter(
            Q(id__icontains=filtros['search_query'])
            | Q(cliente__nombre__icontains=filtros['search_query'])
            | Q(cliente__apellidos__icontains=filtros['search_query'])
            | Q(cliente__razon_social__icontains=filtros['search_query'])
            | Q(items__repuesto__nombre__icontains=filtros['search_query'])
            | Q(items__repuesto__codigo_repuesto__icontains=filtros['search_query'])
            | Q(items__vehiculo__nombre__icontains=filtros['search_query'])
        ).distinct()
    if filtros['estado']:
        pedidos = pedidos.filter(estado=filtros['estado'])
    if filtros['venta_tipo']:
        pedidos = pedidos.filter(venta_tipo=filtros['venta_tipo'])
    if filtros['sucursal_id']:
        pedidos = pedidos.filter(sucursal_id=filtros['sucursal_id'])
    if filtros['vendedor_id']:
        pedidos = pedidos.filter(vendedor_id=filtros['vendedor_id'])
    if filtros['fecha_desde'] and parse_date(filtros['fecha_desde']):
        pedidos = pedidos.filter(fecha_pedido__date__gte=filtros['fecha_desde'])
    if filtros['fecha_hasta'] and parse_date(filtros['fecha_hasta']):
        pedidos = pedidos.filter(fecha_pedido__date__lte=filtros['fecha_hasta'])

    return pedidos.order_by('-fecha_pedido', '-id'), filtros


def _pedidos_venta_por_ids(pedidos):
    """Reconstruye el queryset por IDs para no duplicar importes por los ítems."""
    return Pedido.objects.filter(pk__in=Subquery(pedidos.order_by().values('pk')))


def _importes_pedidos_venta_por_moneda(pedidos):
    """Agrupa cantidades y totales por moneda sobre los IDs filtrados."""
    return list(
        _pedidos_venta_por_ids(pedidos)
        .values('moneda__codigo')
        .annotate(cantidad=Count('id'), total=Sum('monto_total'))
        .order_by('moneda__codigo')
    )


@revisar_permiso('cobranzas.lista_pedidos_venta')
def lista_pedidos_venta(request):
    """Lista todos los pedidos de venta con filtros y totales agrupados por moneda."""
    pedidos, filtros = _pedidos_venta_filtrados(request)
    paginator = Paginator(pedidos, 50)
    try:
        page = paginator.page(request.GET.get('page'))
    except (PageNotAnInteger, EmptyPage):
        page = paginator.page(1)

    pedidos_filtrados = _pedidos_venta_por_ids(pedidos)
    filtros_query = request.GET.copy()
    filtros_query.pop('page', None)

    return render(request, 'cobranzas/lista_pedidos_venta.html', {
        'pedidos': page,
        'resultados_encontrados': paginator.count,
        'total_pedidos': paginator.count,
        'pedidos_completados': pedidos_filtrados.filter(estado='completado').count(),
        'pedidos_en_cobranza': pedidos_filtrados.filter(
            estado__in=['cobranzas', 'pendiente_cobro', 'pagado'],
        ).count(),
        'pedidos_cancelados': pedidos_filtrados.filter(
            estado__in=['cancelado', 'rechazado'],
        ).count(),
        'importes_por_moneda': _importes_pedidos_venta_por_moneda(pedidos),
        **filtros,
        'estados': ESTADOS_PEDIDO_VENTA_CHOICES,
        'tipos_venta': TIPOS_VENTA_PEDIDO_CHOICES,
        'sucursales': Sucursal.objects.order_by('nombre'),
        # El combo solo ofrece empleados que tienen un perfil de usuario asociado.
        'vendedores': Empleado.objects.filter(
            usuario_perfil__isnull=False,
        ).order_by('nombre', 'apellidos'),
        'filtros_query': filtros_query.urlencode(),
    })


@revisar_permiso('cobranzas.lista_pedidos_venta')
def exportar_pedidos_venta_csv(request):
    """Exporta a CSV los pedidos de venta respetando los filtros activos."""
    pedidos, _ = _pedidos_venta_filtrados(request)
    response, writer = preparar_csv('pedidos_venta.csv', 'Pedidos Venta')
    writer.writerow([
        'N°', 'Fecha', 'Cliente', 'Tipo de venta', 'Vendedor', 'Sucursal',
        'Estado', 'Moneda', 'Total', 'IVA',
    ])
    for pedido in pedidos:
        writer.writerow([
            pedido.pk,
            pedido.fecha_pedido.strftime('%d/%m/%Y') if pedido.fecha_pedido else '',
            str(pedido.cliente) if pedido.cliente else '',
            pedido.get_venta_tipo_display() or '',
            pedido.vendedor.nombre if pedido.vendedor else '',
            pedido.sucursal.nombre if pedido.sucursal else '',
            pedido.get_estado_display(),
            pedido.moneda.codigo if pedido.moneda else '',
            f'{pedido.monto_total or 0:.2f}',
            f'{pedido.iva or 0:.2f}',
        ])

    writer.writerow([])
    writer.writerow(['Totales por moneda'])
    writer.writerow(['Moneda', 'Cantidad', 'Total'])
    for item in _importes_pedidos_venta_por_moneda(pedidos):
        writer.writerow([
            item['moneda__codigo'] or 'Sin moneda',
            item['cantidad'],
            f'{item["total"] or 0:.2f}',
        ])
    return response


@revisar_permiso('cobranzas.lista_pedidos_busqueda')
def lista_pedidos_busqueda(request):
    """Lista de pedidos de tipo búsqueda para seguimiento del proceso."""
    estado = request.GET.get('estado') or 'all'
    q = request.GET.get('q', '').strip()

    qs = Pedido.objects.filter(tipo='busqueda').select_related('cliente').order_by('-fecha_pedido')

    if estado and estado != 'all':
        qs = qs.filter(estado=estado)

    if q:
        qs = qs.filter(
            Q(cliente__nombre__icontains=q)
            | Q(cliente__apellidos__icontains=q)
            | Q(cliente__razon_social__icontains=q)
            | Q(cliente__ruc__icontains=q)
            | Q(cliente__documento_identidad__icontains=q)
            | Q(cliente__email__icontains=q)
            | Q(observaciones__icontains=q)
        )

    pedidos = qs.order_by('-fecha_pedido')
    return render(request, 'cobranzas/lista_pedidos_busqueda.html', {
        'pedidos': pedidos,
        'q': q,
        'estado': estado,
    })


@revisar_permiso('cobranzas.lista_pedidos_transferencia')
def lista_pedidos_transferencia(request):
    """Lista de pedidos de vehículos pagados listos para transferir la propiedad."""
    estado = request.GET.get('estado') or 'pagado'
    q = request.GET.get('q', '').strip()

    qs = Pedido.objects.filter(tipo='venta', venta_tipo='vehiculo').select_related('cliente').order_by('-fecha_pedido')

    if estado and estado != 'all':
        qs = qs.filter(estado=estado)

    if q:
        qs = qs.filter(
            Q(cliente__nombre__icontains=q)
            | Q(cliente__apellidos__icontains=q)
            | Q(cliente__razon_social__icontains=q)
            | Q(cliente__ruc__icontains=q)
            | Q(cliente__documento_identidad__icontains=q)
            | Q(cliente__email__icontains=q)
            | Q(observaciones__icontains=q)
        )

    pedidos = qs.order_by('-fecha_pedido')
    return render(request, 'cobranzas/lista_pedidos_transferencia.html', {
        'pedidos': pedidos,
        'q': q,
        'estado': estado,
    })


@revisar_permiso('cobranzas.lista_pedidos_despacho')
def lista_pedidos_despacho(request):
    """Lista de pedidos pagados de venta para confirmar la entrega del repuesto."""
    pedidos = Pedido.objects.filter(tipo='venta', estado='pagado').order_by('-fecha_pedido')
    return render(request, 'cobranzas/lista_pedidos_despacho.html', {'pedidos': pedidos})


@revisar_permiso('cobranzas.cancelar_pedido_cobranzas')
def cancelar_pedido_cobranzas(request, pedido_id):
    pedido = get_object_or_404(Pedido, pk=pedido_id)
    if request.method == 'POST':
        try:
            pedido.cancelar()
        except Exception as e:
            # Simplemente redirigimos; la plantilla debería mostrar mensajes
            pass
    return redirect('lista_pedidos_cobranzas')


def _factura_del_pedido(pedido):
    """Factura emitida del pedido (None en pedidos anteriores a la numeración)."""
    return pedido.facturas_emitidas.order_by('-id').first()


def _generar_factura_pdf_para_pedido(pedido):
    """Genera el PDF de la factura del pedido. Devuelve la ruta o None."""
    factura = _factura_del_pedido(pedido)
    if factura is not None:
        if factura.pdf:
            return factura.pdf.name
        return generar_pdf_factura(factura)

    # Pedidos facturados antes de la numeración fiscal: el PDF vive en el
    # pedido y es un **borrador** (sin número ni CDC): no hay registro en
    # el libro, así que el documento no es un comprobante aceptado.
    if pedido.factura_pdf:
        return pedido.factura_pdf.name

    from configuraciones_maestras.kude_factura import documento_borrador_desde_pedido
    from configuraciones_maestras.kude_pdf import KudePDF
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage

    pdf_bytes = KudePDF(
        documento_borrador_desde_pedido(pedido), modo_borrador=True
    ).render()
    if not pdf_bytes:
        return None
    filename = f'facturas/pedido_{pedido.id}.pdf'
    saved_path = default_storage.save(filename, ContentFile(pdf_bytes))
    pedido.factura_pdf.name = saved_path
    pedido.save(update_fields=['factura_pdf'])
    return saved_path


@revisar_permiso('cobranzas.facturar_contado_cobranzas')
def facturar_contado_cobranzas(request, pedido_id):
    """Emite la factura de un pedido ya cobrado y genera su PDF."""
    pedido = get_object_or_404(Pedido, pk=pedido_id)
    if request.method == 'POST':
        if not pedido.pago_realizado:
            messages.error(request, 'Cobre el pedido antes de emitir la factura.')
        elif pedido.facturas_emitidas.exists():
            messages.error(
                request,
                'El pedido ya tiene la factura '
                f'{pedido.facturas_emitidas.first().numero_factura}.',
            )
        else:
            try:
                factura = emitir_factura(pedido, usuario=request.user)
                messages.success(
                    request,
                    f'Factura {factura.numero_factura} emitida correctamente.',
                )
            except ValidationError as exc:
                messages.error(request, str(exc))
            except Exception as exc:
                messages.error(request, f'No se pudo emitir la factura: {exc}')
    return redirect('detalle_pedido', pedido_id=pedido.id)


@revisar_permiso('cobranzas.imprimir_comprobante_cobro')
def imprimir_comprobante_cobro(request, pedido_id):
    """Comprobante imprimible con el detalle del cobro del pedido."""
    pedido = get_object_or_404(Pedido, pk=pedido_id)
    cobro = obtener_ultimo_cobro(pedido)
    if cobro is None:
        raise Http404('No hay un cobro registrado para este pedido.')
    return render(request, 'cobranzas/comprobante_cobro.html', {
        'pedido': pedido,
        'cobro': cobro,
        'factura': _factura_del_pedido(pedido),
        'empresa': Empresa.get_empresa_activa(),
    })


@revisar_permiso('cobranzas.descargar_factura_cobranzas')
def descargar_factura_cobranzas(request, pedido_id):
    pedido = get_object_or_404(Pedido, pk=pedido_id)
    factura = _factura_del_pedido(pedido)

    if factura is not None:
        if not factura.pdf:
            if not generar_pdf_factura(factura):
                raise Http404('No se pudo generar la factura')
        try:
            file_path = factura.pdf.path
        except ValueError:
            raise Http404('Ruta de factura inválida')
        try:
            return FileResponse(
                open(file_path, 'rb'),
                content_type='application/pdf',
                filename=f'factura_{factura.numero_factura}.pdf',
            )
        except FileNotFoundError:
            raise Http404('Factura no encontrada')

    # Facturas emitidas antes de la numeración fiscal: el PDF vive en el pedido.
    if not pedido.factura_pdf:
        if pedido.estado != 'facturado_contado':
            raise Http404('Factura no disponible para este pedido')
        if not _generar_factura_pdf_para_pedido(pedido):
            raise Http404('No se pudo generar la factura')

    try:
        file_path = pedido.factura_pdf.path
    except ValueError:
        raise Http404('Ruta de factura inválida')

    try:
        return FileResponse(open(file_path, 'rb'), content_type='application/pdf', filename=f'factura_pedido_{pedido.id}.pdf')
    except FileNotFoundError:
        raise Http404('Factura no encontrada')


@revisar_permiso('cobranzas.previsualizar_factura_cobranzas')
def previsualizar_factura_cobranzas(request, pedido_id):
    pedido = get_object_or_404(Pedido, pk=pedido_id)
    factura = _factura_del_pedido(pedido)

    if factura is not None:
        return render(request, 'cobranzas/factura_preview.html', contexto_factura(factura))

    if not pedido.factura_pdf and pedido.estado != 'facturado_contado':
        raise Http404('Factura no disponible para este pedido')

    empresa = Empresa.get_empresa_activa()
    logo_path = None
    if empresa and empresa.logo:
        try:
            logo_path = empresa.logo.url
        except Exception:
            logo_path = None
    if not logo_path:
        logo_path = static('img/skpy_logo.png')

    simbolo, nombre_moneda = datos_moneda(pedido.moneda)
    context = {
        'factura': None,
        'pedido': pedido,
        'cliente': pedido.cliente,
        'items': pedido.obtener_items(),
        'empresa': empresa,
        'logo_path': logo_path,
        'fecha_emision': pedido.fecha_pedido,
        'subtotal_neto': pedido.monto_total - pedido.iva,
        'simbolo_moneda': simbolo,
        'moneda_nombre': nombre_moneda,
    }
    return render(request, 'cobranzas/factura_preview.html', context)


# --------------------------------------------------------------------------
# Libro de facturas emitidas
# --------------------------------------------------------------------------
@revisar_permiso('cobranzas.listar_facturas')
def lista_facturas(request):
    """Listado de las facturas emitidas con su número fiscal."""
    facturas = Factura.objects.select_related(
        'cliente', 'sucursal', 'empleado', 'punto_expedicion', 'pedido'
    )

    estado = (request.GET.get('estado') or '').strip().upper()
    if estado:
        facturas = facturas.filter(estado=estado)

    busqueda = (request.GET.get('q') or '').strip()
    if busqueda:
        facturas = facturas.filter(
            Q(numero_factura__icontains=busqueda)
            | Q(cliente__razon_social__icontains=busqueda)
            | Q(cliente__nombre__icontains=busqueda)
            | Q(cliente__ruc__icontains=busqueda)
        )

    desde = (request.GET.get('desde') or '').strip()
    if desde:
        facturas = facturas.filter(fecha_emision__date__gte=desde)

    hasta = (request.GET.get('hasta') or '').strip()
    if hasta:
        facturas = facturas.filter(fecha_emision__date__lte=hasta)

    context = {
        'facturas': facturas.order_by('-fecha_emision', '-id'),
        'estado_seleccionado': estado,
        'busqueda': busqueda,
        'desde': desde,
        'hasta': hasta,
        'estados_factura': Factura.ESTADO_CHOICES,
    }
    return render(request, 'cobranzas/lista_facturas.html', context)


@revisar_permiso('cobranzas.ver_factura')
def detalle_factura(request, factura_id):
    """Detalle de una factura emitida."""
    factura = get_object_or_404(
        Factura.objects.select_related(
            'cliente', 'sucursal', 'empleado', 'punto_expedicion', 'pedido'
        ),
        pk=factura_id,
    )
    from documentos_fiscales.models import DocumentoElectronico
    dte = DocumentoElectronico.objects.filter(factura=factura).first()
    puede_ver_dte = bool(
        request.user.is_superuser
        or (getattr(request.user, 'perfil', None) and request.user.perfil.tiene_permiso('documentos_fiscales.ver_dte'))
    )
    return render(request, 'cobranzas/detalle_factura.html', {
        'factura': factura,
        'dte': dte,
        'puede_ver_dte': puede_ver_dte,
    })


@revisar_permiso('cobranzas.anular_factura')
def anular_factura_cobranzas(request, factura_id):
    """Anula una factura emitida. El número fiscal queda consumido."""
    factura = get_object_or_404(Factura, pk=factura_id)
    if request.method == 'POST':
        motivo = (request.POST.get('motivo') or '').strip()
        try:
            anular_factura(factura, motivo=motivo, usuario=request.user)
            messages.success(
                request,
                f'Factura {factura.numero_factura} anulada. '
                'El número no se reutiliza.'
            )
        except ValidationError as exc:
            messages.error(request, str(exc))
        return redirect('detalle_factura', factura_id=factura.id)
    return redirect('detalle_factura', factura_id=factura.id)


@revisar_permiso('cobranzas.entregar_repuesto_cobranzas')
def entregar_repuesto_cobranzas(request, pedido_id):
    pedido = get_object_or_404(Pedido, pk=pedido_id)
    if request.method == 'POST':
        try:
            pedido.confirmar_entrega_repuesto()
        except Exception:
            pass
        if request.POST.get('next') == 'despacho':
            return redirect('lista_pedidos_despacho')
    return redirect('lista_pedidos_cobranzas')


@revisar_permiso('cobranzas.iniciar_transferencia_cobranzas')
def iniciar_transferencia_cobranzas(request, pedido_id):
    pedido = get_object_or_404(Pedido, pk=pedido_id)
    if request.method == 'POST':
        try:
            pedido.iniciar_transferencia()
        except Exception:
            pass
    if pedido.venta_tipo == 'vehiculo':
        return redirect('lista_pedidos_transferencia')
    return redirect('lista_pedidos_cobranzas')


@revisar_permiso('cobranzas.confirmar_transferencia_cobranzas')
def confirmar_transferencia_cobranzas(request, pedido_id):
    pedido = get_object_or_404(Pedido, pk=pedido_id)
    if request.method == 'POST':
        # Esperamos que el archivo se haya subido en un formulario separado
        try:
            pedido.confirmar_transferencia()
        except Exception:
            pass
    if pedido.venta_tipo == 'vehiculo':
        return redirect('lista_pedidos_transferencia')
    return redirect('lista_pedidos_cobranzas')


@revisar_permiso('cobranzas.confirmar_pago_cobranzas')
def confirmar_pago_cobranzas(request, pedido_id):
    pedido = get_object_or_404(Pedido, pk=pedido_id)
    if request.method == 'POST' and pedido.estado == 'facturado_contado':
        pedido.confirmar_pago()
        Pago.objects.create(
            tipo_pago='pedido',
            pedido=pedido,
            monto=pedido.monto_total,
            metodo_pago=request.POST.get('metodo_pago', 'Efectivo'),
            observaciones='Pago confirmado desde la vista de cobranza',
        )
    if pedido.venta_tipo == 'vehiculo':
        return redirect('detalle_pedido', pedido_id=pedido.id)
    return redirect('lista_pedidos_cobranzas')


def _lineas_cobro_desde_post(post_data, pedido):
    """Lee las líneas del formulario, con compatibilidad para el envío antiguo."""
    metodos = [metodo for metodo in post_data.getlist('metodo_pago[]') if metodo]
    if metodos:
        montos = post_data.getlist('monto[]')
        recibidos = post_data.getlist('monto_recibido[]')
        lineas = []
        for indice, metodo in enumerate(metodos):
            monto = montos[indice] if indice < len(montos) else pedido.monto_total
            recibido = recibidos[indice] if indice < len(recibidos) else monto
            lineas.append({
                'metodo_pago': metodo,
                'monto': monto,
                'monto_recibido': recibido,
            })
        return lineas

    metodo = post_data.get('metodo_pago')
    recibido = post_data.get('monto_recibido')
    if metodo is None and recibido is None and post_data.get('monto') is None:
        return []
    return [{
        'metodo_pago': metodo or 'Efectivo',
        'monto': pedido.monto_total,
        'monto_recibido': recibido if recibido not in (None, '') else pedido.monto_total,
    }]


@revisar_permisos_roles(['cobranzas.cobrar_pedido', 'cobranzas.panel_caja'])
def cobrar_pedido(request, pedido_id):
    """Registra el cobro a cliente, permitiendo varios métodos de pago."""
    pedido = get_object_or_404(Pedido, pk=pedido_id)
    error = None
    denominaciones = getattr(settings, 'DENOMINACIONES_MONEDA', ['100', '50', '20', '10', '5', '1', '0.5', '0.1'])
    metodo_pago_default = request.GET.get('metodo_pago') or request.POST.get('metodo_pago') or 'Efectivo'
    perfil = getattr(request.user, 'perfil', None)
    empleado = getattr(perfil, 'empleado', None) or getattr(request.user, 'empleado', None)

    cajas_abiertas = Caja.objects.filter(estado='abierta').select_related('sucursal').order_by('sucursal__nombre', 'nombre')
    sucursal_id = request.POST.get('sucursal') or request.GET.get('sucursal') or (cajas_abiertas.first().sucursal_id if cajas_abiertas.exists() else None)
    sucursal = Sucursal.objects.filter(pk=sucursal_id).first() if sucursal_id else None
    cajas_disponibles = cajas_abiertas.filter(sucursal=sucursal) if sucursal else cajas_abiertas
    caja_seleccionada = None
    caja_id = request.POST.get('caja') or request.GET.get('caja') or (cajas_disponibles.first().id if cajas_disponibles.exists() else None)
    if caja_id:
        caja_seleccionada = cajas_abiertas.filter(pk=caja_id).first()

    total = str(pedido.monto_total or '0')
    if request.method == 'POST':
        lineas = _lineas_cobro_desde_post(request.POST, pedido)
        sucursal = Sucursal.objects.filter(pk=request.POST.get('sucursal')).first()
        caja_seleccionada = Caja.objects.filter(
            pk=request.POST.get('caja'), estado='abierta',
        ).select_related('sucursal').first()
        cajas_disponibles = cajas_abiertas.filter(sucursal=sucursal) if sucursal else cajas_abiertas

        if not caja_seleccionada:
            error = 'Debe seleccionar una caja abierta para registrar el cobro.'
        elif not empleado:
            error = 'No hay un empleado asociado a este usuario para registrar el cobro.'
        else:
            try:
                resultado = registrar_cobro_pedido(
                    pedido=pedido,
                    caja=caja_seleccionada,
                    sucursal=sucursal or caja_seleccionada.sucursal,
                    empleado=empleado,
                    lineas=lineas,
                    observaciones=f'Caja: {caja_seleccionada.nombre}',
                )
                messages.success(
                    request,
                    f'Cobro registrado en {caja_seleccionada.nombre} - '
                    f'{caja_seleccionada.sucursal}. Vuelto: Gs. {resultado["vuelto"]}.',
                )
                return redirect('detalle_pedido', pedido_id=pedido.id)
            except ValidationError as exc:
                error = str(exc)
            except (ArithmeticError, TypeError, ValueError):
                error = 'Valor de monto inválido.'
    else:
        lineas = [{
            'metodo_pago': metodo_pago_default,
            'monto': total,
            'monto_recibido': total,
        }]

    context = {
        'pedido': pedido,
        'cliente': pedido.cliente,
        'error': error,
        'denominaciones': denominaciones,
        'metodo_pago': metodo_pago_default,
        'lineas': lineas,
        'total_pedido': total,
        'empleado': empleado,
        'sucursales': Sucursal.objects.filter(activa=True).order_by('nombre'),
        'cajas': cajas_disponibles if sucursal else cajas_abiertas,
        'sucursal_seleccionada': sucursal,
        'caja_seleccionada': caja_seleccionada,
    }
    return render(request, 'cobranzas/cobrar_pedido.html', context)


@revisar_permiso('cobranzas.facturar_pedido_cobranzas')
def facturar_pedido_cobranzas(request, pedido_id):
    pedido = get_object_or_404(Pedido, pk=pedido_id)
    if request.method == 'POST':
        if pedido.estado != 'pagado':
            pedido.confirmar_pago()
        pedido.marcar_facturado()
    return redirect('lista_pedidos_cobranzas')


# --------------------------------------------------------------------------
# Reporte de flujo de caja mensual (B2)
# --------------------------------------------------------------------------

@revisar_permiso('cobranzas.panel_caja')
def reporte_flujo_caja_mensual(request):
    """
    Reporte de flujo de caja mensual: monto cobrado y cantidad de pagos por
    año y mes (cobranzas.Pago). El año se selecciona con el parámetro ``anio``.
    """
    return render(request, 'cobranzas/reporte_flujo_caja_mensual.html', _contexto_flujo_caja_mensual(request))


@revisar_permiso('cobranzas.panel_caja')
def exportar_reporte_flujo_caja_mensual_pdf(request):
    """Exporta el reporte de flujo de caja mensual a PDF."""
    return exportar_reporte_a_pdf(
        request,
        'cobranzas/reporte_flujo_caja_mensual_pdf.html',
        _contexto_flujo_caja_mensual(request),
        'reporte_flujo_caja_mensual.pdf',
    )


def _contexto_flujo_caja_mensual(request):
    """Contexto compartido por el reporte de flujo y su PDF."""
    meses_largo = [
        'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
        'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre',
    ]
    anio_raw = request.GET.get('anio', '').strip()
    try:
        anio = int(anio_raw) if anio_raw else timezone.localdate().year
    except ValueError:
        anio = timezone.localdate().year

    pagos = Pago.objects.filter(fecha_pago__year=anio)
    por_mes = {
        (item['fecha_pago__year'], item['fecha_pago__month']): item
        for item in (
            pagos
            .values('fecha_pago__year', 'fecha_pago__month')
            .annotate(total=Sum('monto'), cantidad=Count('id'))
            .order_by('fecha_pago__year', 'fecha_pago__month')
        )
    }

    meses = []
    for mes in range(1, 13):
        item = por_mes.get((anio, mes), {'total': Decimal('0.00'), 'cantidad': 0})
        meses.append({
            'mes': mes,
            'mes_label': meses_largo[mes - 1],
            'total': item['total'],
            'cantidad': item['cantidad'],
        })

    return {
        'anio': anio,
        'meses': meses,
        'total_anual': pagos.aggregate(t=Sum('monto'))['t'] or 0,
        'pagos_anuales': pagos.count(),
    }


permisos_iniciales = [
    {
        'codename': 'cobranzas.lista_pedidos_cobranzas',
        'nombre': 'Listar Pedidos en Cobranzas',
        'descripcion': 'Permite ver la lista de todos los pedidos en cobranzas.'
    },
    {
        'codename': 'cobranzas.lista_pedidos_busqueda',
        'nombre': 'Buscar Pedidos en Cobranzas',
        'descripcion': 'Permite buscar pedidos en cobranzas.'
    },
    {
        'codename': 'cobranzas.lista_pedidos_transferencia',
        'nombre': 'Listar Pedidos en Transferencia',
        'descripcion': 'Permite ver la lista de todos los pedidos en transferencia.'
    },
    {
        'codename': 'cobranzas.lista_pedidos_despacho',
        'nombre': 'Listar Pedidos en Despacho',
        'descripcion': 'Permite ver la lista de todos los pedidos en despacho.'
    },
    {
        'codename': 'cobranzas.cancelar_pedido_cobranzas',
        'nombre': 'Cancelar Pedido en Cobranzas',
        'descripcion': 'Permite cancelar pedidos en cobranzas.'
    },
    {
        'codename': 'cobranzas.facturar_contado_cobranzas',
        'nombre': 'Facturar Contado en Cobranzas',
        'descripcion': 'Permite facturar pedidos al contado en cobranzas.'
    },
    {
        'codename': 'cobranzas.descargar_factura_cobranzas',
        'nombre': 'Descargar Factura en Cobranzas',
        'descripcion': 'Permite descargar la factura de pedidos en cobranzas.'
    },
    {
        'codename': 'cobranzas.cobrar_pedido',
        'nombre': 'Cobrar Pedido',
        'descripcion': 'Permite registrar el cobro de un pedido en cobranzas.'
    },
    {
        'codename': 'cobranzas.agregar_venta',
        'nombre': 'Agregar Venta',
        'descripcion': 'Permite registrar nuevas ventas en cobranzas.'
    },
    {
        'codename': 'cobranzas.previsualizar_factura_cobranzas',
        'nombre': 'Previsualizar Factura en Cobranzas',
        'descripcion': 'Permite previsualizar la factura de pedidos en cobranzas.'
    },
    {
        'codename': 'cobranzas.entregar_repuesto_cobranzas',
        'nombre': 'Entregar Repuesto en Cobranzas',
        'descripcion': 'Permite registrar la entrega de repuestos en cobranzas.'
    },
    {
        'codename': 'cobranzas.iniciar_transferencia_cobranzas',
        'nombre': 'Iniciar Transferencia en Cobranzas',
        'descripcion': 'Permite iniciar el proceso de transferencia de pedidos en cobranzas.'
    },
    {
        'codename': 'cobranzas.confirmar_transferencia_cobranzas',
        'nombre': 'Confirmar Transferencia en Cobranzas',
        'descripcion': 'Permite confirmar el proceso de transferencia de pedidos en cobranzas.'
    },
    {
        'codename': 'cobranzas.confirmar_pago_cobranzas',
        'nombre': 'Confirmar Pago en Cobranzas',
        'descripcion': 'Permite confirmar el pago de pedidos en cobranzas.'
    },
    {
        'codename': 'cobranzas.facturar_pedido_cobranzas',
        'nombre': 'Facturar Pedido en Cobranzas',
        'descripcion': 'Permite facturar pedidos en cobranzas.'
    },
    {
        'codename': 'cobranzas.reporte_flujo_caja_mensual',
        'nombre': 'Reporte de Flujo de Caja Mensual',
        'descripcion': 'Permite ver el flujo de caja mensual: monto cobrado y cantidad de pagos por año y mes.'
    }

]
