from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from configuraciones_maestras.csv import preparar_csv
from configuraciones_maestras.pdf import exportar_reporte_a_pdf
from seguridad_usuarios.decorators import revisar_permiso

from . import choices as c
from .models import DocumentoElectronico, EventoDocumento, InutilizacionNumeracion


def _solo_superusuario(request):
    if not request.user.is_superuser:
        messages.error(request, 'Solo un superusuario puede registrar respuestas manuales de SIFEN.')
        return redirect('home')
    return None


def _filtrar_dte(request, qs=None):
    qs = (qs or DocumentoElectronico.objects.all()).select_related('punto_expedicion', 'factura').order_by('-fecha_emision', '-id')
    tipo = request.GET.get('tipo', '').strip()
    estado = request.GET.get('estado', '').strip()
    q = request.GET.get('q', '').strip()
    fecha_desde = request.GET.get('fecha_desde', '').strip()
    fecha_hasta = request.GET.get('fecha_hasta', '').strip()
    if tipo:
        qs = qs.filter(tipo_documento=tipo)
    if estado:
        qs = qs.filter(estado=estado)
    if q:
        qs = qs.filter(
            Q(numero_formateado__icontains=q) | Q(cdc__icontains=q)
            | Q(receptor_nombre__icontains=q) | Q(receptor_ruc__icontains=q)
            | Q(receptor_documento__icontains=q)
        )
    if fecha_desde:
        qs = qs.filter(fecha_emision__date__gte=fecha_desde)
    if fecha_hasta:
        qs = qs.filter(fecha_emision__date__lte=fecha_hasta)
    filtros = {
        'tipo': tipo, 'estado': estado, 'q': q,
        'fecha_desde': fecha_desde, 'fecha_hasta': fecha_hasta,
    }
    return qs, filtros


def _kpis_dte(qs):
    return {
        'total': qs.count(),
        'aprobados': qs.filter(estado__in=[c.EstadoDocumento.APROBADO, c.EstadoDocumento.APROBADO_OBS]).count(),
        'pendientes': qs.filter(estado__in=[c.EstadoDocumento.BORRADOR, c.EstadoDocumento.GENERADO, c.EstadoDocumento.FIRMADO, c.EstadoDocumento.ENVIADO]).count(),
        'rechazados': qs.filter(estado=c.EstadoDocumento.RECHAZADO).count(),
        'cancelados': qs.filter(estado=c.EstadoDocumento.CANCELADO).count(),
        'inutilizados': qs.filter(estado=c.EstadoDocumento.INUTILIZADO).count(),
        'totales_moneda': list(qs.values('moneda').annotate(total=Sum('total_general'), cantidad=Count('id')).order_by('moneda')),
    }


def _contexto_lista_dte(request, qs, titulo, filtro_estado_fijo=None):
    qs, filtros = _filtrar_dte(request, qs)
    kpis = _kpis_dte(qs)
    paginator = Paginator(qs, 50)
    page_obj = paginator.get_page(request.GET.get('page'))
    query_sin_page = request.GET.copy()
    query_sin_page.pop('page', None)
    perfil = getattr(request.user, 'perfil', None)
    puede_emitir = bool(request.user.is_superuser or (perfil and perfil.tiene_permiso('documentos_fiscales.emitir_dte')))
    return {
        'documentos': page_obj.object_list,
        'page_obj': page_obj,
        'titulo': titulo,
        'tipos': c.TipoDocumento.choices,
        'estados': c.EstadoDocumento.choices,
        'filtros': filtros,
        'kpis': kpis,
        'query_sin_page': query_sin_page.urlencode(),
        'filtro_estado_fijo': filtro_estado_fijo,
        'puede_emitir': puede_emitir,
    }


@revisar_permiso('documentos_fiscales.ver_dte')
def lista_dte(request):
    ctx = _contexto_lista_dte(request, DocumentoElectronico.objects.all(), 'Documentos fiscales')
    return render(request, 'documentos_fiscales/lista_dte.html', ctx)


@revisar_permiso('documentos_fiscales.ver_dte')
def lista_dte_pendientes(request):
    qs = DocumentoElectronico.objects.filter(
        estado__in=[c.EstadoDocumento.BORRADOR, c.EstadoDocumento.GENERADO, c.EstadoDocumento.FIRMADO, c.EstadoDocumento.ENVIADO]
    )
    ctx = _contexto_lista_dte(request, qs, 'Documentos fiscales pendientes / en proceso', filtro_estado_fijo='pendientes')
    return render(request, 'documentos_fiscales/lista_dte.html', ctx)


@revisar_permiso('documentos_fiscales.ver_dte')
def lista_dte_rechazados(request):
    qs = DocumentoElectronico.objects.filter(estado=c.EstadoDocumento.RECHAZADO)
    ctx = _contexto_lista_dte(request, qs, 'Documentos fiscales rechazados', filtro_estado_fijo='rechazados')
    return render(request, 'documentos_fiscales/lista_dte.html', ctx)


@revisar_permiso('documentos_fiscales.ver_dte')
def detalle_dte(request, pk):
    doc = get_object_or_404(
        DocumentoElectronico.objects.select_related('punto_expedicion', 'factura', 'creado_por'),
        pk=pk,
    )
    eventos = doc.eventos.select_related('creado_por').order_by('-creado')
    items = doc.items.order_by('orden', 'id')
    perfil = getattr(request.user, 'perfil', None)
    puede_emitir = bool(request.user.is_superuser or (perfil and perfil.tiene_permiso('documentos_fiscales.emitir_dte')))
    puede_cancelar = bool(request.user.is_superuser or (perfil and perfil.tiene_permiso('documentos_fiscales.cancelar_inutilizar')))
    from documentos_fiscales.services.estados import bloqueo_cancelacion, acciones_permitidas
    bloqueo = bloqueo_cancelacion(doc)
    acciones = acciones_permitidas(doc)
    return render(request, 'documentos_fiscales/detalle_dte.html', {
        'doc': doc,
        'eventos': eventos,
        'items': items,
        'puede_emitir': puede_emitir,
        'puede_cancelar': puede_cancelar,
        'bloqueo_cancelacion': bloqueo,
        'acciones_dte': acciones,
    })


@revisar_permiso('documentos_fiscales.ver_dte')
def descargar_xml_dte(request, pk):
    doc = get_object_or_404(DocumentoElectronico, pk=pk)
    contenido = doc.xml_firmado or doc.xml_generado
    if not contenido:
        messages.error(request, 'El DTE no tiene XML generado.')
        return redirect('documentos_fiscales:detalle_dte', pk=pk)
    resp = HttpResponse(contenido, content_type='application/xml; charset=utf-8')
    nombre = (doc.numero_formateado or f'dte-{doc.pk}').replace('/', '-')
    resp['Content-Disposition'] = f'attachment; filename="{nombre}.xml"'
    return resp


@revisar_permiso('documentos_fiscales.ver_dte')
def lista_eventos(request):
    eventos = EventoDocumento.objects.select_related('documento', 'creado_por').order_by('-creado')[:200]
    return render(request, 'documentos_fiscales/lista_eventos.html', {'eventos': eventos})


@revisar_permiso('documentos_fiscales.ver_dte')
def lista_inutilizaciones(request):
    inutilizaciones = InutilizacionNumeracion.objects.select_related('punto_expedicion', 'creado_por').order_by('-creado')[:200]
    return render(request, 'documentos_fiscales/lista_inutilizaciones.html', {'inutilizaciones': inutilizaciones})


@revisar_permiso('documentos_fiscales.cancelar_inutilizar')
def crear_inutilizacion(request):
    from .forms import InutilizacionForm
    if request.method == 'POST':
        form = InutilizacionForm(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.creado_por = request.user
            obj.save()
            messages.success(request, 'Solicitud de inutilización registrada como pendiente.')
            return redirect('documentos_fiscales:lista_inutilizaciones')
    else:
        form = InutilizacionForm()
    return render(request, 'documentos_fiscales/form_inutilizacion.html', {'form': form})


@revisar_permiso('documentos_fiscales.cancelar_inutilizar')
def solicitar_cancelacion_dte(request, pk):
    doc = get_object_or_404(DocumentoElectronico, pk=pk)
    if request.method != 'POST':
        return render(request, 'documentos_fiscales/confirmar_cancelacion.html', {'doc': doc})
    motivo = (request.POST.get('motivo') or '').strip()
    try:
        from .services.eventos import solicitar_cancelacion
        solicitar_cancelacion(doc, motivo, request.user)
        messages.success(request, 'Evento de cancelación registrado como pendiente.')
    except Exception as exc:
        messages.error(request, str(exc))
    return redirect('documentos_fiscales:detalle_dte', pk=pk)


@revisar_permiso('documentos_fiscales.cancelar_inutilizar')
def inutilizar_dte(request, pk):
    doc = get_object_or_404(DocumentoElectronico, pk=pk)
    if request.method != 'POST':
        return render(request, 'documentos_fiscales/confirmar_inutilizacion.html', {'doc': doc})
    motivo = (request.POST.get('motivo') or '').strip()
    try:
        from .services.eventos import solicitar_inutilizacion_dte
        solicitar_inutilizacion_dte(doc, motivo, request.user)
        messages.success(request, 'Solicitud de inutilización registrada como pendiente.')
    except Exception as exc:
        messages.error(request, str(exc))
    return redirect('documentos_fiscales:detalle_dte', pk=pk)


@revisar_permiso('documentos_fiscales.registrar_respuesta_manual')
def registrar_respuesta_manual(request, pk):
    bloqueo = _solo_superusuario(request)
    if bloqueo:
        return bloqueo
    doc = get_object_or_404(DocumentoElectronico, pk=pk)
    if request.method != 'POST':
        return render(request, 'documentos_fiscales/form_respuesta_manual.html', {'doc': doc})
    try:
        from .services.sifen import registrar_respuesta_sifen
        registrar_respuesta_sifen(
            doc,
            estado=request.POST.get('estado'),
            codigo=request.POST.get('codigo', ''),
            mensaje=request.POST.get('mensaje', ''),
            protocolo=request.POST.get('protocolo', ''),
            origen=request.POST.get('origen') or c.OrigenRespuestaSifen.SIMULADO,
            fecha_respuesta=timezone.now(),
        )
        messages.success(request, 'Respuesta SIFEN registrada.')
    except Exception as exc:
        messages.error(request, str(exc))
    return redirect('documentos_fiscales:detalle_dte', pk=pk)


@revisar_permiso('documentos_fiscales.registrar_respuesta_manual')
def registrar_respuesta_evento_manual(request, pk):
    bloqueo = _solo_superusuario(request)
    if bloqueo:
        return bloqueo
    evento = get_object_or_404(EventoDocumento, pk=pk)
    if request.method != 'POST':
        return render(request, 'documentos_fiscales/form_respuesta_evento.html', {'evento': evento})
    try:
        from .services.sifen import registrar_respuesta_evento
        registrar_respuesta_evento(
            evento,
            estado=request.POST.get('estado'),
            codigo=request.POST.get('codigo', ''),
            mensaje=request.POST.get('mensaje', ''),
            protocolo=request.POST.get('protocolo', ''),
            origen=request.POST.get('origen') or c.OrigenRespuestaSifen.SIMULADO,
            fecha_respuesta=timezone.now(),
        )
        messages.success(request, 'Respuesta del evento registrada.')
    except Exception as exc:
        messages.error(request, str(exc))
    return redirect('documentos_fiscales:lista_eventos')


@revisar_permiso('documentos_fiscales.registrar_respuesta_manual')
def registrar_respuesta_inutilizacion_manual(request, pk):
    bloqueo = _solo_superusuario(request)
    if bloqueo:
        return bloqueo
    inutilizacion = get_object_or_404(InutilizacionNumeracion, pk=pk)
    if request.method != 'POST':
        return render(request, 'documentos_fiscales/form_respuesta_inutilizacion.html', {'inutilizacion': inutilizacion})
    try:
        from .services.sifen import registrar_respuesta_inutilizacion
        registrar_respuesta_inutilizacion(
            inutilizacion,
            estado=request.POST.get('estado'),
            codigo=request.POST.get('codigo', ''),
            mensaje=request.POST.get('mensaje', ''),
            protocolo=request.POST.get('protocolo', ''),
            origen=request.POST.get('origen') or c.OrigenRespuestaSifen.SIMULADO,
            fecha_respuesta=timezone.now(),
        )
        messages.success(request, 'Respuesta de inutilización registrada.')
    except Exception as exc:
        messages.error(request, str(exc))
    return redirect('documentos_fiscales:lista_inutilizaciones')


@revisar_permiso('documentos_fiscales.ver_dte')
def expediente_vehiculo(request, vehiculo_id):
    from inventario.models import Vehiculo
    vehiculo = get_object_or_404(Vehiculo, pk=vehiculo_id)
    from .models import VinculoAduanero, DetalleVehiculo
    doc_ids = set(
        VinculoAduanero.objects.filter(vehiculo=vehiculo).values_list('documento_id', flat=True)
    )
    doc_ids.update(
        DetalleVehiculo.objects.filter(item__documento__isnull=False, chasis=vehiculo.codigo_chasis)
        .values_list('item__documento_id', flat=True)
    )
    # También por factura asociada a pedido con item vehiculo? Mejor incluir por CDC/vinculos directos.
    documentos = DocumentoElectronico.objects.filter(id__in=doc_ids).order_by('fecha_emision', 'id')
    adjuntos = []
    try:
        if getattr(vehiculo, 'embarque_item_id', None):
            embarque = vehiculo.embarque_item.embarque
            adjuntos = embarque.documentos.all()
    except Exception:
        pass
    return render(request, 'documentos_fiscales/expediente_vehiculo.html', {
        'vehiculo': vehiculo,
        'documentos': documentos,
        'adjuntos_aduaneros': adjuntos,
    })


@revisar_permiso('documentos_fiscales.emitir_dte')
def generar_xml_dte_view(request, pk):
    doc = get_object_or_404(DocumentoElectronico, pk=pk)
    if request.method != 'POST':
        return redirect('documentos_fiscales:detalle_dte', pk=pk)
    try:
        from .services.flujo import generar_xml_dte
        resultado = generar_xml_dte(doc, usuario=request.user)
        if resultado.advertencias:
            for a in resultado.advertencias:
                messages.warning(request, a)
        messages.success(request, 'XML generado.')
    except Exception as exc:
        messages.error(request, str(exc))
    return redirect('documentos_fiscales:detalle_dte', pk=pk)


@revisar_permiso('documentos_fiscales.emitir_dte')
def firmar_dte_view(request, pk):
    doc = get_object_or_404(DocumentoElectronico, pk=pk)
    if request.method != 'POST':
        return redirect('documentos_fiscales:detalle_dte', pk=pk)
    try:
        from .services.flujo import firmar_dte
        firmar_dte(doc, usuario=request.user)
        messages.success(request, 'DTE firmado (simulado si corresponde).')
    except Exception as exc:
        messages.error(request, str(exc))
    return redirect('documentos_fiscales:detalle_dte', pk=pk)


@revisar_permiso('documentos_fiscales.emitir_dte')
def enviar_dte_view(request, pk):
    doc = get_object_or_404(DocumentoElectronico, pk=pk)
    if request.method != 'POST':
        return redirect('documentos_fiscales:detalle_dte', pk=pk)
    try:
        from .services.flujo import enviar_dte
        enviar_dte(doc, usuario=request.user)
        doc.refresh_from_db()
        messages.success(request, f'DTE enviado. Estado actual: {doc.get_estado_display()}.')
    except Exception as exc:
        messages.error(request, str(exc))
    return redirect('documentos_fiscales:detalle_dte', pk=pk)


@revisar_permiso('documentos_fiscales.emitir_dte')
def consultar_dte_view(request, pk):
    doc = get_object_or_404(DocumentoElectronico, pk=pk)
    if request.method != 'POST':
        return redirect('documentos_fiscales:detalle_dte', pk=pk)
    try:
        from .services.flujo import consultar_dte
        consultar_dte(doc, usuario=request.user)
        doc.refresh_from_db()
        messages.success(request, f'Consulta realizada. Estado: {doc.get_estado_display()}.')
    except Exception as exc:
        messages.error(request, str(exc))
    return redirect('documentos_fiscales:detalle_dte', pk=pk)


@revisar_permiso('documentos_fiscales.emitir_dte')
def emitir_nota_credito_view(request, pk):
    doc = get_object_or_404(DocumentoElectronico, pk=pk)
    from documentos_fiscales.services.estados import bloqueo_cancelacion, acciones_permitidas
    bloqueo = bloqueo_cancelacion(doc)
    acciones = acciones_permitidas(doc)
    if 'emitir_nota_credito' not in acciones and not request.user.is_superuser:
        messages.error(request, 'Este DTE no admite emisión de nota de crédito en su estado actual.')
        return redirect('documentos_fiscales:detalle_dte', pk=pk)

    if request.method == 'POST':
        motivo = request.POST.get('motivo_nc')
        descripcion = (request.POST.get('descripcion') or '').strip()
        try:
            from .services.emision import crear_nota_credito_desde_dte
            nc = crear_nota_credito_desde_dte(doc, usuario=request.user, motivo=motivo, descripcion=descripcion)
            messages.success(request, f'Nota de crédito {nc.numero_formateado} creada en borrador.')
            return redirect('documentos_fiscales:detalle_dte', pk=nc.pk)
        except Exception as exc:
            messages.error(request, str(exc))

    return render(request, 'documentos_fiscales/form_emitir_nc.html', {
        'doc': doc,
        'bloqueo': bloqueo,
        'motivos_nc': c.MotivoNotaCredito.choices,
    })


@revisar_permiso('documentos_fiscales.emitir_dte')
def emitir_nota_debito_view(request, pk):
    doc = get_object_or_404(DocumentoElectronico, pk=pk)
    from documentos_fiscales.services.estados import bloqueo_cancelacion, acciones_permitidas
    bloqueo = bloqueo_cancelacion(doc)
    acciones = acciones_permitidas(doc)
    if 'emitir_nota_debito' not in acciones and not request.user.is_superuser:
        messages.error(request, 'Este DTE no admite emisión de nota de débito en su estado actual.')
        return redirect('documentos_fiscales:detalle_dte', pk=pk)

    if request.method == 'POST':
        motivo = request.POST.get('motivo_nd')
        descripcion = (request.POST.get('descripcion') or '').strip()
        try:
            from .services.emision import crear_nota_debito_desde_dte
            nd = crear_nota_debito_desde_dte(doc, usuario=request.user, motivo_nd=motivo, descripcion_motivo=descripcion)
            messages.success(request, f'Nota de débito {nd.numero_formateado} creada en borrador.')
            return redirect('documentos_fiscales:detalle_dte', pk=nd.pk)
        except Exception as exc:
            messages.error(request, str(exc))

    return render(request, 'documentos_fiscales/form_emitir_nd.html', {
        'doc': doc,
        'bloqueo': bloqueo,
        'motivos_nd': c.MotivoNotaDebito.choices,
    })


@revisar_permiso('documentos_fiscales.ver_dte')
def exportar_dte_csv(request):
    qs, filtros = _filtrar_dte(request, DocumentoElectronico.objects.all())
    nombre = f"dte_{timezone.localdate().strftime('%Y%m%d')}.csv"
    response, writer = preparar_csv(nombre, 'Documentos fiscales (DTE)')
    writer.writerow(['Tipo', 'Número', 'CDC', 'Fecha emisión', 'Receptor', 'RUC/Doc', 'Moneda', 'Total', 'Estado', 'Ambiente'])
    for d in qs.iterator():
        fecha = ''
        if d.fecha_emision:
            try:
                fecha = timezone.localtime(d.fecha_emision).strftime('%d/%m/%Y %H:%M')
            except Exception:
                fecha = d.fecha_emision.strftime('%d/%m/%Y %H:%M')
        writer.writerow([
            d.get_tipo_documento_display(),
            d.numero_formateado or '',
            d.cdc or '',
            fecha,
            d.receptor_nombre or '',
            d.receptor_ruc or d.receptor_documento or '',
            d.moneda or '',
            d.total_general,
            d.get_estado_display(),
            d.get_ambiente_display(),
        ])
    # Totales por moneda
    writer.writerow([])
    writer.writerow(['Moneda', 'Cantidad', 'Total'])
    for t in qs.values('moneda').annotate(total=Sum('total_general'), cantidad=Count('id')).order_by('moneda'):
        writer.writerow([t['moneda'] or '', t['cantidad'], t['total']])
    return response


@revisar_permiso('documentos_fiscales.ver_dte')
def exportar_dte_pdf(request):
    qs, filtros = _filtrar_dte(request, DocumentoElectronico.objects.all())
    kpis = _kpis_dte(qs)
    context = {
        'documentos': list(qs[:500]),
        'titulo': 'Documentos fiscales (DTE)',
        'filtros': filtros,
        'kpis': kpis,
        'fecha_reporte': timezone.localdate(),
    }
    return exportar_reporte_a_pdf(request, 'documentos_fiscales/reporte_dte_pdf.html', context, f"dte_{timezone.localdate().strftime('%Y%m%d')}.pdf")


@revisar_permiso('documentos_fiscales.emitir_dte')
def accion_lote_dte(request):
    if request.method != 'POST':
        return redirect('documentos_fiscales:lista_dte')
    ids = request.POST.getlist('ids')
    accion = request.POST.get('accion', '')
    qs = DocumentoElectronico.objects.filter(pk__in=ids)
    ok, err = 0, []
    for doc in qs:
        try:
            if accion == 'generar':
                from .services.flujo import generar_xml_dte
                generar_xml_dte(doc, usuario=request.user)
            elif accion == 'firmar':
                from .services.flujo import firmar_dte
                firmar_dte(doc, usuario=request.user)
            elif accion == 'enviar':
                from .services.flujo import enviar_dte
                enviar_dte(doc, usuario=request.user)
            elif accion == 'consultar':
                from .services.flujo import consultar_dte
                consultar_dte(doc, usuario=request.user)
            else:
                err.append(f'{doc}: acción no soportada')
                continue
            ok += 1
        except Exception as exc:
            err.append(f'{doc}: {exc}')
    if ok:
        messages.success(request, f'Acción "{accion}" aplicada a {ok} documento(s).')
    for e in err[:10]:
        messages.warning(request, e)
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or 'documentos_fiscales:lista_dte'
    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect('documentos_fiscales:lista_dte')


@revisar_permiso('documentos_fiscales.emitir_dte')
def emitir_autofactura_view(request):
    from decimal import Decimal, InvalidOperation
    if request.method == 'POST':
        try:
            from .services.emision import crear_autofactura_dte
            monto = Decimal(str(request.POST.get('monto') or '0').replace(',', '.'))
            dte = crear_autofactura_dte(
                usuario=request.user,
                vendedor_nombre=(request.POST.get('vendedor_nombre') or '').strip(),
                vendedor_numero_documento=(request.POST.get('vendedor_numero_documento') or '').strip(),
                vendedor_tipo_documento=int(request.POST.get('vendedor_tipo_documento') or c.TipoDocumentoIdentidad.CEDULA),
                vendedor_naturaleza=int(request.POST.get('vendedor_naturaleza') or c.NaturalezaVendedor.NO_CONTRIBUYENTE),
                vendedor_direccion=(request.POST.get('vendedor_direccion') or '').strip(),
                descripcion=(request.POST.get('descripcion') or '').strip(),
                items=[{
                    'descripcion': (request.POST.get('descripcion') or 'Operación autofactura').strip(),
                    'cantidad': 1,
                    'precio_unitario': monto,
                    'afectacion_iva': int(request.POST.get('afectacion_iva') or 10),
                    'unidad_medida': '77',
                }],
                moneda=(request.POST.get('moneda') or 'PYG').strip()[:3],
            )
            messages.success(request, f'Autofactura {dte.numero_formateado} creada en borrador.')
            return redirect('documentos_fiscales:detalle_dte', pk=dte.pk)
        except Exception as exc:
            messages.error(request, str(exc))

    return render(request, 'documentos_fiscales/form_emitir_afe.html', {
        'tipos_documento': c.TipoDocumentoIdentidad.choices,
        'naturalezas': c.NaturalezaVendedor.choices,
    })


@revisar_permiso('documentos_fiscales.emitir_dte')
def emitir_nota_remision_view(request):
    from decimal import Decimal
    if request.method == 'POST':
        try:
            from .services.emision import crear_nota_remision_dte
            cantidad = Decimal(str(request.POST.get('cantidad') or '1').replace(',', '.'))
            fecha_inicio_raw = (request.POST.get('fecha_inicio_traslado') or '').strip()
            fecha_inicio_traslado = None
            if fecha_inicio_raw:
                from django.utils.dateparse import parse_datetime
                from django.utils.timezone import is_naive, make_aware
                fecha_inicio_traslado = parse_datetime(fecha_inicio_raw)
                if fecha_inicio_traslado and is_naive(fecha_inicio_traslado):
                    fecha_inicio_traslado = make_aware(fecha_inicio_traslado)
            dte = crear_nota_remision_dte(
                usuario=request.user,
                motivo=int(request.POST.get('motivo') or c.MotivoRemision.TRASLADO_VENTA),
                responsable=int(request.POST.get('responsable') or c.ResponsableRemision.EMISOR),
                fecha_inicio_traslado=fecha_inicio_traslado,
                direccion_entrega=(request.POST.get('direccion_entrega') or '').strip(),
                ciudad_entrega=(request.POST.get('ciudad_entrega') or '').strip(),
                kilometros=int(request.POST.get('kilometros') or 1),
                motivo_descripcion=(request.POST.get('motivo_descripcion') or '').strip(),
                receptor_nombre=(request.POST.get('receptor_nombre') or '').strip(),
                receptor_ruc=(request.POST.get('receptor_ruc') or '').strip(),
                receptor_documento=(request.POST.get('receptor_documento') or '').strip(),
                receptor_direccion=(request.POST.get('receptor_direccion') or '').strip(),
                transportista_nombre=(request.POST.get('transportista_nombre') or '').strip(),
                transportista_ruc=(request.POST.get('transportista_ruc') or '').strip(),
                chofer_nombre=(request.POST.get('chofer_nombre') or '').strip(),
                chofer_documento=(request.POST.get('chofer_documento') or '').strip(),
                vehiculo_chapa=(request.POST.get('vehiculo_chapa') or '').strip(),
                vehiculo_marca=(request.POST.get('vehiculo_marca') or '').strip(),
                items=[{
                    'descripcion': (request.POST.get('descripcion_item') or 'Mercadería trasladada').strip(),
                    'cantidad': cantidad,
                    'precio_unitario': Decimal('0'),
                    'afectacion_iva': 10,
                    'unidad_medida': '77',
                }],
            )
            messages.success(request, f'Nota de remisión {dte.numero_formateado} creada en borrador.')
            return redirect('documentos_fiscales:detalle_dte', pk=dte.pk)
        except Exception as exc:
            messages.error(request, str(exc))

    return render(request, 'documentos_fiscales/form_emitir_nre.html', {
        'motivos': c.MotivoRemision.choices,
        'responsables': c.ResponsableRemision.choices,
    })
