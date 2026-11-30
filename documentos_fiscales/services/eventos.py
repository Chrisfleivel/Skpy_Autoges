from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from documentos_fiscales import choices as c
from documentos_fiscales.models import EventoDocumento, InutilizacionNumeracion
from documentos_fiscales.services.estados import bloqueo_cancelacion
from documentos_fiscales.services.plazos import limite_inutilizacion


@transaction.atomic
def solicitar_cancelacion(documento, motivo, usuario):
    """Registra evento de cancelación. Solo para DTE aprobados."""
    bloqueo = bloqueo_cancelacion(documento)
    if bloqueo:
        raise ValidationError(bloqueo)
    motivo = (motivo or '').strip()
    if not motivo:
        raise ValidationError('Indicá el motivo de la cancelación.')
    return EventoDocumento.objects.create(
        documento=documento,
        tipo=c.TipoEvento.CANCELACION,
        estado=c.EstadoEvento.PENDIENTE,
        motivo=motivo,
        creado_por=usuario,
    )


@transaction.atomic
def solicitar_inutilizacion_dte(documento, motivo, usuario):
    """Inutiliza el número de un DTE no enviado con número o rechazado.

    No crea evento de cancelación. Un documento nunca enviado/aprobado no se
    cancela en SIFEN: se inutiliza su número.
    """
    motivo = (motivo or '').strip()
    if not motivo:
        raise ValidationError('Indicá el motivo de la inutilización.')
    if not documento.numero:
        raise ValidationError('El documento no tiene número asignado para inutilizar.')
    if documento.estado == c.EstadoDocumento.ENVIADO:
        raise ValidationError('El DTE está enviado sin respuesta. Esperá la respuesta de SIFEN.')
    if documento.esta_aprobado:
        raise ValidationError('Un DTE aprobado debe cancelarse, no inutilizarse.')
    if documento.estado in {c.EstadoDocumento.CANCELADO, c.EstadoDocumento.INUTILIZADO}:
        raise ValidationError('El documento ya está en un estado final.')

    fecha_consumo = (documento.fecha_emision or timezone.now())
    fecha_consumo = fecha_consumo.date() if hasattr(fecha_consumo, 'date') else fecha_consumo
    fin_vigencia = getattr(documento.punto_expedicion, 'fin_vigencia', None)
    fecha_limite = limite_inutilizacion(fecha_consumo, fin_vigencia)

    inutilizacion = InutilizacionNumeracion.objects.create(
        punto_expedicion=documento.punto_expedicion,
        tipo_documento=documento.tipo_documento,
        numero_desde=documento.numero,
        numero_hasta=documento.numero,
        motivo=motivo,
        fecha_consumo=fecha_consumo,
        fecha_limite=fecha_limite,
        estado=c.EstadoEvento.PENDIENTE,
        creado_por=usuario,
    )

    # Marcar el DTE como INUTILIZADO localmente? El número queda inutilizado;
    # el estado del DTE refleja que su numeración fue inutilizada.
    from documentos_fiscales.services.estados import transicionar
    if documento.estado in {c.EstadoDocumento.BORRADOR, c.EstadoDocumento.GENERADO, c.EstadoDocumento.FIRMADO, c.EstadoDocumento.RECHAZADO}:
        transicionar(documento, c.EstadoDocumento.INUTILIZADO, interno=True)
    return inutilizacion


@transaction.atomic
def crear_inutilizacion_rango(punto, tipo_documento, numero_desde, numero_hasta, motivo, usuario, fecha_consumo=None):
    motivo = (motivo or '').strip()
    if not motivo:
        raise ValidationError('Indicá el motivo de la inutilización.')
    fecha_consumo = fecha_consumo or timezone.localdate()
    fin_vigencia = getattr(punto, 'fin_vigencia', None)
    fecha_limite = limite_inutilizacion(fecha_consumo, fin_vigencia)
    obj = InutilizacionNumeracion(
        punto_expedicion=punto,
        tipo_documento=tipo_documento,
        numero_desde=numero_desde,
        numero_hasta=numero_hasta,
        motivo=motivo,
        fecha_consumo=fecha_consumo,
        fecha_limite=fecha_limite,
        estado=c.EstadoEvento.PENDIENTE,
        creado_por=usuario,
    )
    obj.full_clean()
    obj.save()
    return obj
