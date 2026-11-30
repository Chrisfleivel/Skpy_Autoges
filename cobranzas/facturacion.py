"""
Emisión de facturas de venta con numeración fiscal (DNIT/SIFEN).

La factura emitida queda registrada en `configuraciones_maestras.Factura` con
su número fiscal (``AAA-BBB-CCC-DDDDDDDDDD``). El registro en la base es la
fuente de verdad: el PDF es un derivado que se puede regenerar sin perder el
número asignado.

Reglas:

* La reserva del correlativo y la creación del registro ocurren en la **misma
  transacción** que la transición de estado del pedido. Si algo falla (por
  ejemplo, stock insuficiente), no se consume ningún número.
* El correlativo **no se libera** al anular una factura: un número emitido
  nunca se reutiliza.
"""
from __future__ import annotations

import logging

from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone
from django_fsm import TransitionNotAllowed

from core.models import HistorialEstado
from configuraciones_maestras.models import Empresa, Factura, TasaCambio
from configuraciones_maestras.numeracion import (
    numero_completo,
    reservar_numero,
    resolver_punto_expedicion,
)

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# Auxiliares
# --------------------------------------------------------------------------
def _empleado_de(usuario):
    """Empleado asociado al usuario que opera el sistema."""
    if usuario is None:
        return None
    perfil = getattr(usuario, 'perfil', None)
    return getattr(perfil, 'empleado', None)


def _sucursal_de(pedido, punto, empleado):
    """Sucursal que queda registrada en la factura."""
    candidatos = (
        getattr(pedido, 'sucursal', None),
        getattr(punto, 'sucursal', None),
        getattr(empleado, 'sucursal', None),
    )
    for candidato in candidatos:
        if candidato is not None:
            return candidato
    raise ValidationError(
        'No se pudo determinar la sucursal de la factura. '
        'Indicá la sucursal del pedido o configurá una en el punto de expedición.'
    )


def _tasa_de(fecha, moneda_origen='USD', moneda_destino='PYG'):
    """Tasa de cambio vigente en la fecha indicada (si existe)."""
    return TasaCambio.objects.filter(
        moneda_origen=moneda_origen,
        moneda_destino=moneda_destino,
        fecha__lte=fecha,
    ).order_by('-fecha').first()


def _logo_de(empresa):
    """Ruta del logo para el PDF (logo de la empresa o el por defecto)."""
    if empresa and empresa.logo:
        try:
            return Path(empresa.logo.path).as_uri()
        except (ValueError, NotImplementedError):
            pass
    logo_por_defecto = Path(settings.BASE_DIR) / 'static' / 'img' / 'skpy_logo.png'
    if logo_por_defecto.exists():
        return logo_por_defecto.as_uri()
    return None


#: Símbolo con el que se imprime cada moneda en la factura.
SIMBOLOS_MONEDA = {
    'PYG': 'Gs.',
    'USD': 'US$',
}


def datos_moneda(moneda):
    """Devuelve el símbolo y el nombre de la moneda para la factura."""
    if moneda is None:
        return 'Gs.', 'guaraníes'
    codigo = (getattr(moneda, 'codigo', '') or '').upper()
    simbolo = SIMBOLOS_MONEDA.get(codigo, codigo or 'Gs.')
    nombre = (getattr(moneda, 'nombre', '') or codigo or 'guaraníes').lower()
    return simbolo, nombre


# --------------------------------------------------------------------------
# Registro de la factura
# --------------------------------------------------------------------------
@transaction.atomic
def _registrar_factura(pedido, *, usuario=None, sucursal=None, tipo='CONTADO'):
    """Reserva el correlativo y crea el registro de la factura."""
    if pedido.tipo != 'venta':
        raise ValidationError('Solo se pueden facturar pedidos de venta.')

    if pedido.facturas_emitidas.exists():
        raise ValidationError(
            f'El pedido #{pedido.pk} ya tiene la factura '
            f'{pedido.facturas_emitidas.first().numero_factura}.'
        )

    empleado = pedido.vendedor or _empleado_de(usuario)
    if empleado is None:
        raise ValidationError(
            'No se pudo determinar el empleado responsable de la factura. '
            'Asigná un vendedor al pedido.'
        )

    # 1) Transición de estado. Puede fallar (stock insuficiente) y en ese
    #    caso se revierte toda la transacción: no se quema ningún correlativo.
    try:
        pedido.facturar_pedido_venta_contado()
    except TransitionNotAllowed as exc:
        raise ValidationError(
            f'El pedido #{pedido.pk} está en estado "{pedido.get_estado_display()}" '
            'y no se puede facturar.'
        ) from exc

    # 2) Punto de expedición y correlativo.
    punto = resolver_punto_expedicion(
        sucursal=sucursal or pedido.sucursal,
        empleado=empleado,
    )
    secuencia = reservar_numero(punto)

    # 3) Registro de la factura.
    total = pedido.monto_total or Decimal('0.00')
    iva = pedido.iva or Decimal('0.00')
    subtotal = total - iva
    fecha_emision = timezone.now()

    factura = Factura(
        cliente=pedido.cliente,
        sucursal=_sucursal_de(pedido, punto, empleado),
        empleado=empleado,
        numero_factura=numero_completo(punto, secuencia),
        tipo=tipo,
        fecha_emision=fecha_emision,
        subtotal=subtotal,
        iva=iva,
        total=total,
        saldo_pendiente=Decimal('0.00') if tipo == 'CONTADO' else total,
        estado='PENDIENTE',
        punto_expedicion=punto,
        timbrado=punto.timbrado,
        establecimiento=punto.establecimiento,
        punto=punto.punto_expedicion,
        secuencia=secuencia,
        pedido=pedido,
        moneda=pedido.moneda,
        tipo_cambio=_tasa_de(fecha_emision.date()),
        tipo_factura=tipo if tipo in ('CONTADO','CREDITO','AFE') else 'CONTADO',
    )
    # El código de seguridad se genera primero: forma parte del CDC.
    factura.generar_cod_seguridad()
    factura.generar_cdc()
    factura.save()

    HistorialEstado.objects.create(
        content_type=ContentType.objects.get_for_model(Factura),
        object_id=factura.pk,
        estado_anterior='',
        estado_nuevo=factura.estado,
        usuario=usuario,
        nota=f'Emisión de la factura {factura.numero_factura} para el pedido #{pedido.pk}.',
    )

    # DTE enlazado (fase SIFEN). Se crea en la misma transacción.
    try:
        from documentos_fiscales.services.emision import crear_dte_desde_factura
        crear_dte_desde_factura(factura, usuario=usuario)
    except Exception:
        # No bloquear la emisión de factura si el módulo fiscal falla por datos
        # incompletos en desarrollo; la factura registrada sigue siendo la fuente
        # de verdad. Se puede crear el DTE luego.
        import logging
        logging.getLogger(__name__).exception('No se pudo crear DTE para factura %s', factura.pk)

    return factura


# --------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------
def contexto_factura(factura):
    """Datos que se imprimen en la factura."""
    pedido = factura.pedido
    empresa = Empresa.get_empresa_activa()
    simbolo, nombre_moneda = datos_moneda(factura.moneda)
    return {
        'factura': factura,
        'pedido': pedido,
        'cliente': factura.cliente,
        'items': pedido.obtener_items() if pedido else [],
        'empresa': empresa,
        'logo_path': _logo_de(empresa),
        'fecha_emision': factura.fecha_emision,
        'subtotal_neto': factura.subtotal,
        'simbolo_moneda': simbolo,
        'moneda_nombre': nombre_moneda,
    }


def _guardar_pdf(factura, pdf_bytes):
    """Guarda el PDF y lo enlaza con la factura y con el pedido."""
    nombre = f'facturas/factura_{factura.numero_factura}.pdf'
    almacen = default_storage
    anterior = factura.pdf.name if factura.pdf else None

    # Se intenta liberar el PDF anterior para reutilizar el mismo nombre. Si el
    # archivo está en uso (en Windows el almacenamiento lo bloquea mientras
    # está abierto) el guardado usa un nombre alternativo en vez de fallar.
    for candidato in {nombre, anterior} - {None, ''}:
        try:
            if almacen.exists(candidato):
                almacen.delete(candidato)
        except OSError:
            pass

    ruta = almacen.save(nombre, ContentFile(pdf_bytes))

    factura.pdf.name = ruta
    factura.save(update_fields=['pdf'])

    if factura.pedido_id:
        factura.pedido.factura_pdf.name = ruta
        factura.pedido.save(update_fields=['factura_pdf'])

    return ruta


def generar_pdf_factura(factura):
    """Renderiza el KuDE de la factura registrada y lo guarda.

    Devuelve la ruta o ``None`` si el render falló: la factura queda
    registrada sin PDF (el registro es la fuente de verdad y el PDF es
    derivado).
    """
    from configuraciones_maestras.kude_factura import documento_desde_factura
    from configuraciones_maestras.kude_pdf import KudePDF

    try:
        pdf_bytes = KudePDF(documento_desde_factura(factura)).render()
    except Exception as exc:
        logger.warning(
            'No se pudo renderizar el KuDE de la factura %s: %s',
            factura.numero_factura, exc)
        return None
    if not pdf_bytes:
        return None
    return _guardar_pdf(factura, pdf_bytes)


# --------------------------------------------------------------------------
# API principal
# --------------------------------------------------------------------------
def emitir_factura(pedido, *, usuario=None, sucursal=None, tipo='CONTADO'):
    """Emite la factura de un pedido de venta.

    Cambia el pedido a ``facturado_contado``, reserva el correlativo en el
    punto de expedición correspondiente y registra la factura. El PDF se
    genera después de confirmar la transacción: si el render falla, la
    factura sigue existiendo y se puede regenerar.
    """
    factura = _registrar_factura(pedido, usuario=usuario, sucursal=sucursal, tipo=tipo)
    generar_pdf_factura(factura)
    return factura


def anular_factura(factura, *, motivo, usuario=None):
    """Anula una factura emitida.

    El número queda consumido: el correlativo nunca retrocede.
    Si la factura tiene DTE, se aplican las reglas del flujo fiscal.
    """
    if factura.esta_anulada:
        raise ValidationError(
            f'La factura {factura.numero_factura} ya estaba anulada.'
        )

    motivo = (motivo or '').strip()
    if not motivo:
        raise ValidationError('Indicá el motivo de la anulación.')

    dte = getattr(factura, 'documento_electronico', None)
    if dte is not None:
        from documentos_fiscales import choices as c
        from documentos_fiscales.services.estados import bloqueo_cancelacion
        from documentos_fiscales.services.eventos import solicitar_inutilizacion_dte

        if dte.estado == c.EstadoDocumento.ENVIADO:
            raise ValidationError('El DTE está enviado sin respuesta. Esperá la respuesta de SIFEN antes de anular.')
        if dte.esta_aprobado:
            bloqueo = bloqueo_cancelacion(dte)
            if bloqueo:
                raise ValidationError(bloqueo)
            raise ValidationError(
                'El DTE está aprobado. Usá la cancelación del documento fiscal (evento pendiente) desde Documentos fiscales.'
            )
        if dte.es_no_enviado_con_numero or dte.estado == c.EstadoDocumento.RECHAZADO:
            solicitar_inutilizacion_dte(dte, motivo, usuario)

    estado_anterior = factura.estado
    factura.estado = 'ANULADA'
    factura.fecha_anulacion = timezone.now()
    factura.motivo_anulacion = motivo
    factura.save(update_fields=['estado', 'fecha_anulacion', 'motivo_anulacion'])

    HistorialEstado.objects.create(
        content_type=ContentType.objects.get_for_model(Factura),
        object_id=factura.pk,
        estado_anterior=estado_anterior,
        estado_nuevo='ANULADA',
        usuario=usuario,
        nota=motivo,
    )

    return factura


def registrar_factura_previa(pedido, *, punto=None, usuario=None):
    """Registra la factura de un pedido facturado antes de la numeración fiscal.

    No hace la transición de estado (el pedido ya está facturado): solo
    reserva el correlativo y crea el registro, para que el libro de facturas
    quede completo y sin huecos.
    """
    if pedido.facturas_emitidas.exists():
        return None

    empleado = pedido.vendedor
    if empleado is None:
        from seguridad_usuarios.models import Empleado
        empleado = Empleado.objects.order_by('id').first()
    if empleado is None:
        raise ValidationError(
            f'No hay ningún empleado para registrar la factura del pedido #{pedido.pk}.'
        )

    if punto is None:
        punto = resolver_punto_expedicion(
            sucursal=pedido.sucursal,
            empleado=empleado,
        )
    secuencia = reservar_numero(punto)

    total = pedido.monto_total or Decimal('0.00')
    iva = pedido.iva or Decimal('0.00')
    fecha_emision = pedido.fecha_pedido or timezone.now()

    factura = Factura(
        cliente=pedido.cliente,
        sucursal=_sucursal_de(pedido, punto, empleado),
        empleado=empleado,
        numero_factura=numero_completo(punto, secuencia),
        tipo='CONTADO',
        fecha_emision=fecha_emision,
        subtotal=total - iva,
        iva=iva,
        total=total,
        saldo_pendiente=Decimal('0.00'),
        estado='PENDIENTE',
        punto_expedicion=punto,
        timbrado=punto.timbrado,
        establecimiento=punto.establecimiento,
        punto=punto.punto_expedicion,
        secuencia=secuencia,
        pedido=pedido,
        moneda=pedido.moneda,
        tipo_cambio=_tasa_de(fecha_emision.date()),
        tipo_factura='CONTADO',
    )
    # El código de seguridad se genera primero: forma parte del CDC.
    factura.generar_cod_seguridad()
    factura.generar_cdc()
    factura.save()

    HistorialEstado.objects.create(
        content_type=ContentType.objects.get_for_model(Factura),
        object_id=factura.pk,
        estado_anterior='',
        estado_nuevo=factura.estado,
        usuario=usuario,
        nota=f'Regularización de la factura del pedido #{pedido.pk}.',
    )

    return factura
