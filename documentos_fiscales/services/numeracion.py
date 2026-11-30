"""Numeración para DTE por tipo de documento.

Las facturas usan ``configuraciones_maestras.numeracion.reservar_numero``.
Los demás tipos usan ``SecuenciaDocumentoTipo`` con reserva atómica
``UPDATE ... SET ultimo_numero = ultimo_numero + 1`` dentro de la misma
transacción.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from configuraciones_maestras.numeracion import INTENTOS_BLOQUEO, ESPERA_BLOQUEO, _reintentar_bloqueo
from documentos_fiscales import choices as c
from documentos_fiscales.models import SecuenciaDocumentoTipo

LIMITE_SECUENCIAL_CDC = 9_999_999


def obtener_o_crear_secuencia(punto, tipo_documento, *, rango_desde=1, rango_hasta=9_999_999):
    obj, _ = SecuenciaDocumentoTipo.objects.get_or_create(
        punto=punto,
        tipo_documento=tipo_documento,
        defaults={'rango_desde': rango_desde, 'rango_hasta': rango_hasta, 'ultimo_numero': rango_desde - 1},
    )
    return obj


@transaction.atomic
def _reservar_secuencia_tipo(secuencia_id):
    seq = SecuenciaDocumentoTipo.objects.get(pk=secuencia_id)
    if not seq.activo:
        raise ValidationError(f'La secuencia {seq.get_tipo_documento_display()} está inactiva.')
    actualizados = SecuenciaDocumentoTipo.objects.filter(
        pk=seq.pk,
        ultimo_numero__lt=seq.rango_hasta,
    ).update(ultimo_numero=F('ultimo_numero') + 1)
    if not actualizados:
        # Releer para dar mensaje preciso
        seq.refresh_from_db(fields=['ultimo_numero', 'rango_hasta'])
        if seq.ultimo_numero >= seq.rango_hasta:
            raise ValidationError(
                f'La secuencia {seq.get_tipo_documento_display()} agotó su rango ({seq.rango_hasta}).'
            )
        raise ValidationError('No se pudo reservar el número. Intentá nuevamente.')
    # La lectura posterior ocurre dentro de la misma transacción.
    seq.refresh_from_db(fields=['ultimo_numero'])
    if seq.ultimo_numero < seq.rango_desde:
        raise ValidationError('El número reservado quedó fuera del rango configurado.')
    if seq.ultimo_numero > LIMITE_SECUENCIAL_CDC:
        raise ValidationError(
            f'El secuencial {seq.ultimo_numero} supera {LIMITE_SECUENCIAL_CDC:,} '
            'y el CDC/XML truncaría a 7 dígitos.'
        )
    return seq.ultimo_numero


def reservar_numero_tipo(punto, tipo_documento):
    """Reserva el siguiente número para un tipo de DTE distinto de factura."""
    if tipo_documento == c.TipoDocumento.FACTURA:
        raise ValidationError('Las facturas usan la numeración de PuntoExpedicion.')
    seq = obtener_o_crear_secuencia(punto, tipo_documento)
    return _reintentar_bloqueo(lambda: _reservar_secuencia_tipo(seq.pk))


def formatear_numero_dte(punto, numero):
    return f"{punto.establecimiento}-{punto.punto_expedicion}-{str(numero).zfill(7)}"


def validar_fecha_emision(punto, fecha_emision):
    if not fecha_emision:
        return
    fecha = fecha_emision.date() if hasattr(fecha_emision, 'date') else fecha_emision
    if timezone.is_aware(fecha_emision):
        fecha = timezone.localtime(fecha_emision).date()
    if punto.inicio_vigencia and fecha < punto.inicio_vigencia:
        raise ValidationError('La fecha de emisión no puede ser anterior al inicio de vigencia del timbrado.')
    fin = getattr(punto, 'fin_vigencia', None)
    if fin and fecha > fin:
        raise ValidationError('La fecha de emisión no puede ser posterior al fin de vigencia del timbrado.')
