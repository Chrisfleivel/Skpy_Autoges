"""Servicios de emisión de DTE.

Crea el expediente DTE enlazado a la factura existente. La factura sigue siendo
la fuente de verdad contable; el DTE guarda el estado SIFEN.
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from documentos_fiscales import choices as c
from documentos_fiscales.models import (
    DatosAutofactura,
    DatosNotaCreditoDebito,
    DatosRemision,
    DetalleVehiculo,
    DocumentoElectronico,
    ItemDocumento,
    VinculoAduanero,
)
from documentos_fiscales.services.numeracion import formatear_numero_dte, validar_fecha_emision, reservar_numero_tipo


def _ambiente_actual():
    return getattr(settings, 'SIFEN_AMBIENTE', 'TEST')


def crear_dte_desde_factura(factura, *, usuario=None):
    """Crea o devuelve el DTE enlazado a una factura emitida."""
    existente = getattr(factura, 'documento_electronico', None)
    if existente:
        return existente

    punto = factura.punto_expedicion
    if punto is None:
        # intentar resolver por sucursal
        from configuraciones_maestras.models import PuntoExpedicion
        punto = PuntoExpedicion.objects.filter(sucursal=factura.sucursal, activo=True).first()
    if punto is None:
        raise ValidationError('No se encontró punto de expedición para crear el DTE de la factura.')

    validar_fecha_emision(punto, factura.fecha_emision)

    cliente = factura.cliente
    receptor_nombre = (
        getattr(cliente, 'razon_social', '') or
        getattr(cliente, 'nombre_completo', '') or
        str(cliente)
    )
    receptor_ruc = (getattr(cliente, 'ruc', '') or '').strip()
    receptor_dv = ''
    if '-' in receptor_ruc:
        receptor_ruc, receptor_dv = receptor_ruc.split('-', 1)
    receptor_doc = getattr(cliente, 'numero_documento', '') or getattr(cliente, 'documento', '') or ''

    doc = DocumentoElectronico(
        tipo_documento=c.TipoDocumento.FACTURA,
        estado=c.EstadoDocumento.BORRADOR,
        ambiente=_ambiente_actual(),
        punto_expedicion=punto,
        factura=factura,
        numero=factura.secuencia,
        numero_formateado=formatear_numero_dte(punto, factura.secuencia),
        fecha_emision=factura.fecha_emision or timezone.now(),
        tipo_emision=c.TipoEmision.NORMAL,
        tipo_transaccion=c.TipoTransaccion.VENTA,
        condicion_operacion=c.CondicionOperacion.CONTADO if factura.tipo == 'CONTADO' else c.CondicionOperacion.CREDITO,
        moneda=getattr(factura.moneda, 'codigo', 'PYG') or 'PYG',
        tipo_cambio=(getattr(getattr(factura, 'tipo_cambio', None), 'tasa', None) or Decimal('1')),
        receptor_naturaleza=c.NaturalezaReceptor.CONTRIBUYENTE if receptor_ruc else c.NaturalezaReceptor.NO_CONTRIBUYENTE,
        receptor_tipo_contribuyente=c.TipoContribuyente.PERSONA_JURIDICA if receptor_ruc else c.TipoContribuyente.PERSONA_FISICA,
        receptor_nombre=receptor_nombre[:255],
        receptor_ruc=receptor_ruc[:20],
        receptor_dv=receptor_dv[:2],
        receptor_documento=receptor_doc[:20],
        receptor_email=(getattr(cliente, 'email', '') or '')[:254],
        receptor_direccion=(getattr(cliente, 'direccion', '') or '')[:255],
        cod_seguridad=factura.cod_seguridad or '',
        cdc=factura.cdc or '',
        total_iva=factura.iva or Decimal('0'),
        total_general=factura.total or Decimal('0'),
        creado_por=getattr(usuario, 'pk', None) and usuario or None,
    )
    # Totales básicos; si hay pedido, desglosar
    pedido = getattr(factura, 'pedido', None)
    if pedido:
        try:
            subtotal, iva = pedido.desglose_iva()
            doc.total_iva = iva or Decimal('0')
            doc.total_general = pedido.monto_total or factura.total or Decimal('0')
            # Aproximación: asignar a gravada 10 por defecto, se refina con ítems
            doc.total_gravada_10 = doc.total_general
            doc.total_iva_10 = doc.total_iva
        except Exception:
            doc.total_gravada_10 = doc.total_general
            doc.total_iva_10 = doc.total_iva
    else:
        doc.total_gravada_10 = doc.total_general
        doc.total_iva_10 = doc.total_iva

    doc.full_clean(exclude=['origen_content_type', 'origen_object_id'])
    doc.save()

    # Ítems desde pedido si existe
    if pedido:
        _crear_items_desde_pedido(doc, pedido)
    return doc


def _crear_items_desde_pedido(doc, pedido):
    for i, item in enumerate(pedido.items.all().order_by('id'), start=1):
        descripcion = getattr(item, 'descripcion', '') or str(item)
        cantidad = getattr(item, 'cantidad', 1) or 1
        precio = getattr(item, 'precio_unitario', None) or getattr(item, 'subtotal', 0) or 0
        subtotal = getattr(item, 'subtotal', None) or (Decimal(str(cantidad)) * Decimal(str(precio)))
        tasa = getattr(item, 'tasa_iva', 10) or 10
        repuesto = getattr(item, 'repuesto', None)
        unidad = '77'
        if repuesto is not None:
            um = getattr(repuesto, 'unidad_medida', None)
            unidad = (getattr(um, 'codigo_sifen', '') or '77') if um else '77'
        obj = ItemDocumento.objects.create(
            documento=doc,
            orden=i,
            codigo=(getattr(repuesto, 'codigo_repuesto', '') or '')[:60],
            descripcion=str(descripcion)[:255],
            unidad_medida=str(unidad)[:10],
            cantidad=Decimal(str(cantidad)),
            precio_unitario=Decimal(str(precio)),
            afectacion_iva=int(tasa),
            subtotal=Decimal(str(subtotal)),
        )
        vehiculo = getattr(item, 'vehiculo', None)
        if vehiculo:
            color = getattr(vehiculo, 'color', '') or ''
            # colorfield puede devolver objeto; normalizar a string
            color = str(color)
            DetalleVehiculo.objects.create(
                item=obj,
                chasis=getattr(vehiculo, 'codigo_chasis', '') or '',
                color=color[:40],
                fabricante=(getattr(getattr(vehiculo, 'marca', None), 'nombre', '') or '')[:80],
                modelo=(getattr(getattr(vehiculo, 'modelo', None), 'nombre', '') or '')[:80],
                anho_fabricacion=getattr(vehiculo, 'año', None) or getattr(vehiculo, 'anio', None),
                numero_motor=(getattr(vehiculo, 'nro_motor', '') or '')[:40],
                capacidad_motor=getattr(vehiculo, 'cilindrada_cc', None),
                cilindraje=getattr(vehiculo, 'cilindrada_cc', None),
                tipo_combustible=_map_combustible(getattr(vehiculo, 'combustible', '')),
            )


def _map_combustible(valor):
    v = (valor or '').strip().lower()
    if 'diesel' in v or 'diésel' in v:
        return 2
    if 'etanol' in v:
        return 3
    if 'gnv' in v:
        return 4
    if 'flex' in v:
        return 5
    if 'nafta' in v or 'gasolina' in v:
        return 1
    if 'elect' in v or 'hibr' in v:
        return 9
    return 1 if not v else 9


def crear_nota_credito_desde_dte(doc_original, *, usuario, motivo, descripcion=''):
    """Crea una NC electrónica en BORRADOR asociada a un DTE aprobado.

    Se usa, entre otros casos, cuando venció el plazo de cancelación del DTE.
    No envía a SIFEN; solo crea el expediente para revisión/emisión.
    """
    from documentos_fiscales.services.estados import bloqueo_cancelacion

    if not isinstance(doc_original, DocumentoElectronico):
        doc_original = DocumentoElectronico.objects.get(pk=getattr(doc_original, 'pk', doc_original))
    if not doc_original.esta_aprobado:
        raise ValidationError('Solo se puede emitir nota de crédito desde un DTE aprobado.')
    bloqueo = bloqueo_cancelacion(doc_original)
    # Permitir NC cuando el bloqueo indica plazo vencido/nota de crédito.
    # Si no hay bloqueo, igual permitimos NC explícita (caso de ajuste), pero la UI actual
    # la ofrece principalmente ante plazo vencido.
    if bloqueo and 'nota de crédito' not in bloqueo.lower() and 'plazo' not in bloqueo.lower():
        raise ValidationError(bloqueo)

    motivo = int(motivo)
    motivos_validos = {m for m, _ in c.MotivoNotaCredito.choices}
    if motivo not in motivos_validos:
        raise ValidationError('Motivo de nota de crédito inválido.')

    punto = doc_original.punto_expedicion
    validar_fecha_emision(punto, timezone.now())
    numero = reservar_numero_tipo(punto, c.TipoDocumento.NOTA_CREDITO)

    doc_nc = DocumentoElectronico(
        tipo_documento=c.TipoDocumento.NOTA_CREDITO,
        estado=c.EstadoDocumento.BORRADOR,
        ambiente=_ambiente_actual(),
        punto_expedicion=punto,
        factura=doc_original.factura,
        numero=numero,
        numero_formateado=formatear_numero_dte(punto, numero),
        fecha_emision=timezone.now(),
        tipo_emision=c.TipoEmision.NORMAL,
        tipo_transaccion=doc_original.tipo_transaccion,
        condicion_operacion=doc_original.condicion_operacion,
        moneda=doc_original.moneda or 'PYG',
        tipo_cambio=doc_original.tipo_cambio or Decimal('1'),
        receptor_naturaleza=doc_original.receptor_naturaleza,
        receptor_tipo_contribuyente=doc_original.receptor_tipo_contribuyente,
        receptor_nombre=doc_original.receptor_nombre,
        receptor_ruc=doc_original.receptor_ruc,
        receptor_dv=doc_original.receptor_dv,
        receptor_documento=doc_original.receptor_documento,
        receptor_email=doc_original.receptor_email,
        receptor_direccion=doc_original.receptor_direccion,
        total_exenta=doc_original.total_exenta,
        total_gravada_5=doc_original.total_gravada_5,
        total_gravada_10=doc_original.total_gravada_10,
        total_iva_5=doc_original.total_iva_5,
        total_iva_10=doc_original.total_iva_10,
        total_iva=doc_original.total_iva,
        total_general=doc_original.total_general,
        creado_por=getattr(usuario, 'pk', None) and usuario or None,
        observacion=(descripcion or '')[:3000],
    )
    doc_nc.full_clean(exclude=['origen_content_type', 'origen_object_id'])
    doc_nc.save()

    DatosNotaCreditoDebito.objects.create(
        documento=doc_nc,
        documento_asociado=doc_original,
        cdc_asociado=doc_original.cdc or '',
        timbrado_asociado=str(doc_original.punto_expedicion.timbrado).zfill(8),
        establecimiento_asociado=str(doc_original.punto_expedicion.establecimiento).zfill(3),
        punto_asociado=str(doc_original.punto_expedicion.punto_expedicion).zfill(3),
        numero_asociado=f"{int(doc_original.numero or 0):07d}",
        fecha_asociado=(doc_original.fecha_emision.date() if doc_original.fecha_emision else None),
        motivo_nc=motivo,
        descripcion_motivo=(descripcion or '')[:255],
    )

    for item in doc_original.items.all().order_by('orden', 'id'):
        nuevo = ItemDocumento.objects.create(
            documento=doc_nc,
            orden=item.orden,
            codigo=item.codigo,
            descripcion=item.descripcion,
            unidad_medida=item.unidad_medida,
            cantidad=item.cantidad,
            precio_unitario=item.precio_unitario,
            descuento=item.descuento,
            afectacion_iva=item.afectacion_iva,
            subtotal=item.subtotal,
        )
        det = getattr(item, 'vehiculo', None)
        if det:
            DetalleVehiculo.objects.create(
                item=nuevo,
                tipo_operacion=det.tipo_operacion,
                chasis=det.chasis,
                color=det.color,
                potencia=det.potencia,
                capacidad_motor=det.capacidad_motor,
                capacidad_pasajeros=det.capacidad_pasajeros,
                peso_neto=det.peso_neto,
                peso_bruto=det.peso_bruto,
                fabricante=det.fabricante,
                tipo_combustible=det.tipo_combustible,
                numero_motor=det.numero_motor,
                numero_serie=det.numero_serie,
                anho_fabricacion=det.anho_fabricacion,
                modelo=det.modelo,
                cilindraje=det.cilindraje,
            )
    return doc_nc


def crear_nota_debito_desde_dte(dte_origen, *, usuario=None, motivo_nd=None, descripcion_motivo=''):
    """Genera un DTE de Nota de Débito electrónica asociado a un DTE aprobado."""
    if dte_origen.estado not in {c.EstadoDocumento.APROBADO, c.EstadoDocumento.APROBADO_OBS}:
        raise ValidationError('Solo se puede emitir nota de débito desde un DTE aprobado.')
    if not dte_origen.cdc:
        raise ValidationError('El DTE origen no tiene CDC.')

    punto = dte_origen.punto_expedicion
    fecha_emision = timezone.now()
    validar_fecha_emision(punto, fecha_emision)
    numero = reservar_numero_tipo(punto, c.TipoDocumento.NOTA_DEBITO)

    motivo_nd = int(motivo_nd) if motivo_nd is not None else int(getattr(c.MotivoNotaDebito, 'AJUSTE_PRECIO', 8))
    if motivo_nd not in dict(c.MotivoNotaDebito.choices):
        raise ValidationError(f'Motivo de nota de débito inválido: {motivo_nd}.')

    from configuraciones_maestras.models import Empresa
    from configuraciones_maestras.kude_factura import _texto, _emisor
    empresa = Empresa.get_empresa_activa()
    emisor_obj = _emisor(empresa, timbrado=str(getattr(punto, 'timbrado', '') or '').zfill(8))
    ruc_parts = _texto(getattr(empresa, 'ruc', '')).split('-')
    emisor = {
        'nombre': _texto(getattr(empresa, 'nombre', '')),
        'ruc_completo': _texto(getattr(empresa, 'ruc', '')),
        'ruc': ruc_parts[0] if ruc_parts else '',
        'dv': ruc_parts[1] if len(ruc_parts) > 1 else '0',
        'direccion': _texto(getattr(empresa, 'direccion', '')),
        'telefono': _texto(getattr(empresa, 'telefono', '')),
        'email': _texto(getattr(empresa, 'email', '')),
    }
    timbrado = str(getattr(punto, 'timbrado', '') or '').zfill(8)

    dte = DocumentoElectronico.objects.create(
        tipo_documento=c.TipoDocumento.NOTA_DEBITO,
        estado=c.EstadoDocumento.BORRADOR,
        ambiente=_ambiente_actual(),
        punto_expedicion=punto,
        numero=numero,
        numero_formateado=formatear_numero_dte(punto, numero),
        fecha_emision=fecha_emision,
        receptor_nombre=dte_origen.receptor_nombre,
        receptor_ruc=dte_origen.receptor_ruc,
        receptor_dv=dte_origen.receptor_dv,
        receptor_documento=dte_origen.receptor_documento,
        receptor_tipo_documento=dte_origen.receptor_tipo_documento,
        receptor_direccion=dte_origen.receptor_direccion,
        receptor_email=dte_origen.receptor_email,
        receptor_tipo_contribuyente=dte_origen.receptor_tipo_contribuyente,
        receptor_naturaleza=dte_origen.receptor_naturaleza,
        condicion_operacion=dte_origen.condicion_operacion,
        moneda=dte_origen.moneda,
        tipo_cambio=dte_origen.tipo_cambio or Decimal("1"),
        total_gravada_10=dte_origen.total_gravada_10,
        total_gravada_5=dte_origen.total_gravada_5,
        total_exenta=dte_origen.total_exenta,
        total_iva_10=dte_origen.total_iva_10,
        total_iva_5=dte_origen.total_iva_5,
        total_iva=dte_origen.total_iva,
        total_general=dte_origen.total_general,
        creado_por=usuario,
    )
    dte.generar_cdc()
    dte.save(update_fields=['cod_seguridad', 'cdc'])

    _copiar_items_dte(dte_origen, dte)

    punto_o = dte_origen.punto_expedicion
    DatosNotaCreditoDebito.objects.create(
        documento=dte,
        documento_asociado=dte_origen,
        cdc_asociado=dte_origen.cdc or '',
        timbrado_asociado=str(getattr(punto_o, 'timbrado', '') or '').zfill(8),
        establecimiento_asociado=str(getattr(punto_o, 'establecimiento', '001')).zfill(3),
        punto_asociado=str(getattr(punto_o, 'punto_expedicion', '001')).zfill(3),
        numero_asociado=dte_origen.numero_formateado or str(dte_origen.numero or ''),
        fecha_asociado=dte_origen.fecha_emision.date() if dte_origen.fecha_emision else None,
        motivo_nd=motivo_nd,
        descripcion_motivo=descripcion_motivo or '',
    )
    return dte


def _copiar_items_dte(origen, destino):
    for item in origen.items.all().order_by('orden', 'id'):
        nuevo = ItemDocumento.objects.create(
            documento=destino,
            orden=item.orden,
            codigo=item.codigo,
            descripcion=item.descripcion,
            unidad_medida=item.unidad_medida or '77',
            cantidad=item.cantidad,
            precio_unitario=item.precio_unitario,
            descuento=item.descuento,
            afectacion_iva=item.afectacion_iva,
            subtotal=item.subtotal,
        )
        # Copiar detalle vehículo si existe
        if hasattr(item, 'detalle_vehiculo') and item.detalle_vehiculo_id:
            det = item.detalle_vehiculo
            DetalleVehiculo.objects.create(
                documento=destino, item=nuevo,
                tipo_operacion=det.tipo_operacion, chasis=det.chasis, color=det.color,
                potencia=det.potencia, capacidad_motor=det.capacidad_motor,
                capacidad_pasajeros=det.capacidad_pasajeros, peso_neto=det.peso_neto,
                peso_bruto=det.peso_bruto, fabricante=det.fabricante,
                tipo_combustible=det.tipo_combustible, numero_motor=det.numero_motor,
                numero_serie=det.numero_serie, anho_fabricacion=det.anho_fabricacion,
                modelo=det.modelo, cilindraje=det.cilindraje,
            )


def _resolver_punto_y_emisor(*, punto=None, sucursal=None, empleado=None, fecha_emision=None):
    from configuraciones_maestras.kude_factura import _texto
    from configuraciones_maestras.models import Empresa
    from configuraciones_maestras.numeracion import resolver_punto_expedicion

    empresa = Empresa.get_empresa_activa()
    if punto is None:
        punto = resolver_punto_expedicion(sucursal=sucursal, empleado=empleado)
    fecha_emision = fecha_emision or timezone.now()
    validar_fecha_emision(punto, fecha_emision)
    ruc_parts = _texto(getattr(empresa, 'ruc', '')).split('-')
    emisor = {
        'nombre': _texto(getattr(empresa, 'nombre', '')),
        'ruc_completo': _texto(getattr(empresa, 'ruc', '')),
        'ruc': ruc_parts[0] if ruc_parts else '',
        'dv': ruc_parts[1] if len(ruc_parts) > 1 else '0',
        'direccion': _texto(getattr(empresa, 'direccion', '')),
        'telefono': _texto(getattr(empresa, 'telefono', '')),
        'email': _texto(getattr(empresa, 'email', '')),
    }
    timbrado = str(getattr(punto, 'timbrado', '') or '').zfill(8)
    return punto, empresa, emisor, timbrado, fecha_emision


def _crear_dte_base(*, tipo_documento, punto, emisor, timbrado, numero, fecha_emision, usuario=None, **kwargs):
    dte = DocumentoElectronico.objects.create(
        tipo_documento=tipo_documento,
        estado=c.EstadoDocumento.BORRADOR,
        ambiente=_ambiente_actual(),
        punto_expedicion=punto,
        numero=numero,
        numero_formateado=formatear_numero_dte(punto, numero),
        fecha_emision=fecha_emision,
        creado_por=usuario,
        **kwargs,
    )
    dte.generar_cdc()
    dte.save(update_fields=['cod_seguridad', 'cdc'])
    return dte


def _agregar_item_dte(dte, *, orden, descripcion, cantidad, precio_unitario, descuento=Decimal('0'),
                      afectacion_iva=10, codigo='', unidad_medida='77'):
    cantidad = Decimal(str(cantidad or 0))
    precio_unitario = Decimal(str(precio_unitario or 0))
    descuento = Decimal(str(descuento or 0))
    subtotal = (cantidad * precio_unitario - descuento).quantize(Decimal('0.01'))
    return ItemDocumento.objects.create(
        documento=dte,
        orden=orden,
        codigo=(codigo or '')[:60],
        descripcion=(descripcion or 'Ítem')[:255],
        unidad_medida=(unidad_medida or '77')[:10],
        cantidad=cantidad,
        precio_unitario=precio_unitario,
        descuento=descuento,
        afectacion_iva=int(afectacion_iva or 0),
        subtotal=subtotal,
    )


def _recalcular_totales_dte(dte):
    total_g10 = total_g5 = total_ex = iva10 = iva5 = Decimal('0')
    for it in dte.items.all():
        sub = Decimal(it.subtotal or 0)
        af = int(it.afectacion_iva or 0)
        if af == 10:
            total_g10 += sub
            iva10 += (sub / Decimal('11')).quantize(Decimal('0.01'))
        elif af == 5:
            total_g5 += sub
            iva5 += (sub / Decimal('21')).quantize(Decimal('0.01'))
        else:
            total_ex += sub
    total_iva = (iva10 + iva5).quantize(Decimal('0.01'))
    total_general = (total_g10 + total_g5 + total_ex).quantize(Decimal('0.01'))
    dte.total_gravada_10 = total_g10
    dte.total_gravada_5 = total_g5
    dte.total_exenta = total_ex
    dte.total_iva_10 = iva10
    dte.total_iva_5 = iva5
    dte.total_iva = total_iva
    dte.total_general = total_general
    dte.save(update_fields=[
        'total_gravada_10', 'total_gravada_5', 'total_exenta',
        'total_iva_10', 'total_iva_5', 'total_iva', 'total_general',
    ])
    return dte


def crear_autofactura_dte(*, usuario=None, punto=None, sucursal=None, empleado=None,
                          vendedor_nombre, vendedor_numero_documento,
                          vendedor_tipo_documento=c.TipoDocumentoIdentidad.CEDULA,
                          vendedor_naturaleza=c.NaturalezaVendedor.NO_CONTRIBUYENTE,
                          vendedor_direccion='', vendedor_numero_casa='0',
                          vendedor_departamento='1', vendedor_departamento_desc='CAPITAL',
                          vendedor_distrito='', vendedor_distrito_desc='',
                          vendedor_ciudad='1', vendedor_ciudad_desc='ASUNCION (DISTRITO)',
                          direccion_transaccion='', departamento_transaccion='1',
                          departamento_transaccion_desc='CAPITAL',
                          distrito_transaccion='', distrito_transaccion_desc='',
                          ciudad_transaccion='1', ciudad_transaccion_desc='ASUNCION (DISTRITO)',
                          descripcion='', items=None, compra=None, vehiculo=None,
                          condicion_operacion=c.CondicionOperacion.CONTADO,
                          moneda='PYG', tipo_cambio=None, fecha_emision=None):
    """Crea un DTE de Autofactura electrónica (AFE, SIFEN iTiDE=4)."""
    if not vendedor_nombre:
        raise ValidationError('Indicá el nombre del vendedor.')
    if not vendedor_numero_documento:
        raise ValidationError('Indicá el documento del vendedor.')

    punto, empresa, emisor, timbrado, fecha_emision = _resolver_punto_y_emisor(
        punto=punto, sucursal=sucursal, empleado=empleado, fecha_emision=fecha_emision,
    )
    numero = reservar_numero_tipo(punto, c.TipoDocumento.AUTOFACTURA)

    dte = _crear_dte_base(
        tipo_documento=c.TipoDocumento.AUTOFACTURA,
        punto=punto, emisor=emisor, timbrado=timbrado, numero=numero,
        fecha_emision=fecha_emision, usuario=usuario,
        receptor_nombre=(vendedor_nombre or '')[:255],
        receptor_documento=(vendedor_numero_documento or '')[:20],
        receptor_tipo_documento=int(vendedor_tipo_documento or c.TipoDocumentoIdentidad.CEDULA),
        receptor_direccion=(vendedor_direccion or '')[:255],
        receptor_naturaleza=int(c.NaturalezaReceptor.NO_CONTRIBUYENTE),
        receptor_tipo_contribuyente=2,
        condicion_operacion=int(condicion_operacion or c.CondicionOperacion.CONTADO),
        moneda=(moneda or 'PYG')[:3],
        tipo_cambio=tipo_cambio or Decimal("1"),
    )

    DatosAutofactura.objects.create(
        documento=dte,
        compra=compra,
        vehiculo=vehiculo,
        descripcion=(descripcion or '')[:255],
        naturaleza_vendedor=int(vendedor_naturaleza or c.NaturalezaVendedor.NO_CONTRIBUYENTE),
        tipo_documento_vendedor=int(vendedor_tipo_documento or c.TipoDocumentoIdentidad.CEDULA),
        numero_documento_vendedor=(vendedor_numero_documento or '')[:20],
        nombre_vendedor=(vendedor_nombre or '')[:60],
        direccion_vendedor=(vendedor_direccion or '-')[:255],
        numero_casa_vendedor=(vendedor_numero_casa or '0')[:10],
        departamento_vendedor=(vendedor_departamento or '1')[:2],
        departamento_vendedor_desc=(vendedor_departamento_desc or 'CAPITAL')[:30],
        distrito_vendedor=(vendedor_distrito or '')[:4],
        distrito_vendedor_desc=(vendedor_distrito_desc or '')[:30],
        ciudad_vendedor=(vendedor_ciudad or '1')[:5],
        ciudad_vendedor_desc=(vendedor_ciudad_desc or 'ASUNCION (DISTRITO)')[:30],
        direccion_proveedor=(direccion_transaccion or emisor.get('direccion', '') or '-')[:255],
        departamento_proveedor=(departamento_transaccion or '1')[:2],
        departamento_proveedor_desc=(departamento_transaccion_desc or 'CAPITAL')[:30],
        distrito_proveedor=(distrito_transaccion or '')[:4],
        distrito_proveedor_desc=(distrito_transaccion_desc or '')[:30],
        ciudad_proveedor=(ciudad_transaccion or '1')[:5],
        ciudad_proveedor_desc=(ciudad_transaccion_desc or 'ASUNCION (DISTRITO)')[:30],
    )

    for idx, item in enumerate(items or [], start=1):
        _agregar_item_dte(
            dte, orden=idx,
            codigo=item.get('codigo', ''),
            descripcion=item.get('descripcion', 'Ítem'),
            cantidad=item.get('cantidad', 1),
            precio_unitario=item.get('precio_unitario', 0),
            descuento=item.get('descuento', 0),
            afectacion_iva=item.get('afectacion_iva', 10),
            unidad_medida=item.get('unidad_medida', '77'),
        )
    if not (items or []):
        _agregar_item_dte(dte, orden=1, descripcion=descripcion or 'Operación autofactura', cantidad=1,
                          precio_unitario=0, afectacion_iva=10)
    _recalcular_totales_dte(dte)

    if vehiculo:
        DetalleVehiculo.objects.get_or_create(
            documento=dte, vehiculo=vehiculo,
            defaults={
                'tipo_operacion': 1,
                'chasis': getattr(vehiculo, 'vin', '') or '',
                'color': getattr(vehiculo, 'color', '') or '',
                'anho_fabricacion': getattr(vehiculo, 'anio', None),
                'modelo': str(vehiculo.modelo) if getattr(vehiculo, 'modelo_id', None) else '',
                'fabricante': str(vehiculo.marca) if getattr(vehiculo, 'marca_id', None) else '',
                'cilindraje': str(getattr(vehiculo, 'cilindrada', '') or ''),
            },
        )
        VinculoAduanero.objects.get_or_create(documento=dte, vehiculo=vehiculo, defaults={'chasis': getattr(vehiculo, 'vin', '') or ''})

    return dte


def crear_nota_remision_dte(*, usuario=None, punto=None, sucursal=None, empleado=None,
                            motivo, responsable, fecha_inicio_traslado=None, fecha_fin_traslado=None,
                            direccion_entrega='', ciudad_entrega='', kilometros=1,
                            motivo_descripcion='',
                            receptor_nombre='', receptor_ruc='', receptor_dv='',
                            receptor_documento='', receptor_tipo_documento=c.TipoDocumentoIdentidad.CEDULA,
                            receptor_direccion='', receptor_naturaleza=c.NaturalezaReceptor.CONTRIBUYENTE,
                            receptor_tipo_contribuyente=1,
                            transportista_nombre='', transportista_ruc='',
                            chofer_nombre='', chofer_documento='',
                            vehiculo_tipo=None, vehiculo_marca='', vehiculo_chapa='',
                            despacho=None, factura_asociada=None, fecha_futura_factura=None,
                            items=None, condicion_operacion=c.CondicionOperacion.CONTADO,
                            moneda='PYG', tipo_cambio=None, fecha_emision=None):
    """Crea un DTE de Nota de Remisión electrónica (NRE, SIFEN iTiDE=7)."""
    motivo = int(motivo)
    responsable = int(responsable)
    if motivo not in dict(c.MotivoRemision.choices):
        raise ValidationError(f'Motivo de remisión inválido: {motivo}.')
    if responsable not in dict(c.ResponsableRemision.choices):
        raise ValidationError(f'Responsable de remisión inválido: {responsable}.')

    punto, empresa, emisor, timbrado, fecha_emision = _resolver_punto_y_emisor(
        punto=punto, sucursal=sucursal, empleado=empleado, fecha_emision=fecha_emision,
    )
    numero = reservar_numero_tipo(punto, c.TipoDocumento.NOTA_REMISION)

    receptor_nombre = receptor_nombre or (str(getattr(factura_asociada, 'cliente', '')) if factura_asociada else '') or 'DESTINATARIO'
    receptor_ruc = receptor_ruc or (getattr(getattr(factura_asociada, 'cliente', None), 'ruc', '') or '')

    dte = _crear_dte_base(
        tipo_documento=c.TipoDocumento.NOTA_REMISION,
        punto=punto, emisor=emisor, timbrado=timbrado, numero=numero,
        fecha_emision=fecha_emision, usuario=usuario,
        receptor_nombre=(receptor_nombre or '')[:255],
        receptor_ruc=(receptor_ruc or '')[:20],
        receptor_dv=(receptor_dv or '')[:2],
        receptor_documento=(receptor_documento or '')[:20],
        receptor_tipo_documento=int(receptor_tipo_documento or c.TipoDocumentoIdentidad.CEDULA),
        receptor_direccion=(receptor_direccion or direccion_entrega or '-')[:255],
        receptor_naturaleza=int(receptor_naturaleza or c.NaturalezaReceptor.CONTRIBUYENTE),
        receptor_tipo_contribuyente=int(receptor_tipo_contribuyente or 1),
        condicion_operacion=int(condicion_operacion or c.CondicionOperacion.CONTADO),
        moneda=(moneda or 'PYG')[:3],
        tipo_cambio=tipo_cambio or Decimal("1"),
    )

    DatosRemision.objects.create(
        documento=dte,
        motivo=motivo,
        motivo_descripcion=(motivo_descripcion or '')[:60],
        responsable=responsable,
        kilometros=max(1, int(kilometros or 1)),
        fecha_inicio_traslado=fecha_inicio_traslado or fecha_emision,
        fecha_fin_traslado=fecha_fin_traslado,
        direccion_entrega=(direccion_entrega or '')[:255],
        ciudad_entrega=(ciudad_entrega or '')[:120],
        transportista_nombre=(transportista_nombre or '')[:255],
        transportista_ruc=(transportista_ruc or '')[:20],
        chofer_nombre=(chofer_nombre or '')[:255],
        chofer_documento=(chofer_documento or '')[:20],
        vehiculo_tipo=vehiculo_tipo,
        vehiculo_marca=(vehiculo_marca or '')[:60],
        vehiculo_chapa=(vehiculo_chapa or '')[:20],
        despacho=despacho,
        factura_asociada=factura_asociada,
        fecha_futura_factura=fecha_futura_factura,
    )

    for idx, item in enumerate(items or [], start=1):
        item_obj = _agregar_item_dte(
            dte, orden=idx,
            codigo=item.get('codigo', ''),
            descripcion=item.get('descripcion', 'Ítem'),
            cantidad=item.get('cantidad', 1),
            precio_unitario=item.get('precio_unitario', 0),
            descuento=item.get('descuento', 0),
            afectacion_iva=item.get('afectacion_iva', 10),
            unidad_medida=item.get('unidad_medida', '77'),
        )
        vehiculo_item = item.get('vehiculo')
        if vehiculo_item is not None:
            DetalleVehiculo.objects.get_or_create(
                documento=dte, vehiculo=vehiculo_item,
                defaults={
                    'tipo_operacion': 1,
                    'chasis': getattr(vehiculo_item, 'vin', '') or '',
                    'color': getattr(vehiculo_item, 'color', '') or '',
                    'anho_fabricacion': getattr(vehiculo_item, 'anio', None),
                    'modelo': str(vehiculo_item.modelo) if getattr(vehiculo_item, 'modelo_id', None) else '',
                    'fabricante': str(vehiculo_item.marca) if getattr(vehiculo_item, 'marca_id', None) else '',
                    'cilindraje': str(getattr(vehiculo_item, 'cilindrada', '') or ''),
                },
            )
            VinculoAduanero.objects.get_or_create(
                documento=dte, item=item_obj, vehiculo=vehiculo_item, despacho=despacho,
                defaults={'chasis': getattr(vehiculo_item, 'vin', '') or ''},
            )

    if not (items or []):
        _agregar_item_dte(dte, orden=1, descripcion='Traslado de mercaderías', cantidad=1, precio_unitario=0, afectacion_iva=10)

    _recalcular_totales_dte(dte)
    if despacho:
        VinculoAduanero.objects.get_or_create(documento=dte, despacho=despacho)
    return dte
