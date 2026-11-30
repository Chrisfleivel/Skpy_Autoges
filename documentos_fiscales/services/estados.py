"""Máquina de estados de DTE con CAS (sin select_for_update).

Transiciones internas de SIFEN (APROBADO, APROBADO_OBS, RECHAZADO) solo pueden
aplicarse mediante ``aplicar_respuesta_sifen``.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from documentos_fiscales import choices as c
from documentos_fiscales.services.plazos import limite_cancelacion

E = c.EstadoDocumento

TRANSICIONES = {
    E.BORRADOR: {E.GENERADO, E.CANCELADO, E.INUTILIZADO},
    E.GENERADO: {E.BORRADOR, E.FIRMADO, E.INUTILIZADO},
    E.FIRMADO: {E.ENVIADO, E.INUTILIZADO},
    E.ENVIADO: set(),  # solo respuesta SIFEN
    E.RECHAZADO: {E.BORRADOR, E.INUTILIZADO},
    E.APROBADO: set(),  # cancelación por evento; estado cambia solo por respuesta de evento
    E.APROBADO_OBS: set(),
    E.CANCELADO: set(),
    E.INUTILIZADO: set(),
}

TRANSICIONES_INTERNAS_SIFEN = {E.APROBADO, E.APROBADO_OBS, E.RECHAZADO}
TRANSICIONES_RESPUESTA_EVENTO_CANCELACION = {E.CANCELADO}


def puede_transicionar(documento, nuevo_estado, *, interno=False):
    actual = documento.estado
    if actual == nuevo_estado:
        return True
    if nuevo_estado in TRANSICIONES_INTERNAS_SIFEN:
        return interno and actual == E.ENVIADO
    if nuevo_estado == E.CANCELADO and interno:
        return actual in c.ESTADOS_APROBADOS
    return nuevo_estado in TRANSICIONES.get(actual, set())


@transaction.atomic
def transicionar(documento, nuevo_estado, *, interno=False, motivo='', usuario=None, **campos_extra):
    """Cambia estado con compare-and-swap. No acepta estados de respuesta SIFEN desde vistas."""
    if nuevo_estado in TRANSICIONES_INTERNAS_SIFEN and not interno:
        raise ValidationError('Este estado solo puede ser aplicado por una respuesta de SIFEN.')
    if nuevo_estado == E.CANCELADO and not interno:
        raise ValidationError('La cancelación aprobada solo puede aplicarse por respuesta de SIFEN.')

    actual = documento.estado
    if not puede_transicionar(documento, nuevo_estado, interno=interno):
        raise ValidationError(f'No se puede pasar de {actual} a {nuevo_estado}.')

    update_fields = {'estado': nuevo_estado}
    update_fields.update(campos_extra)
    qs = type(documento).objects.filter(pk=documento.pk, estado=actual)
    actualizados = qs.update(**update_fields)
    if not actualizados:
        documento.refresh_from_db(fields=['estado'])
        raise ValidationError(
            f'El documento cambió de estado concurrentemente (actual: {documento.estado}).'
        )
    for k, v in update_fields.items():
        setattr(documento, k, v)
    return documento


def bloqueo_cancelacion(documento):
    """Devuelve motivo de bloqueo o None si puede solicitar cancelación."""
    if not documento.esta_aprobado:
        if documento.estado == E.ENVIADO:
            return 'El DTE está enviado sin respuesta. Esperá la respuesta de SIFEN antes de anular.'
        if documento.estado == E.RECHAZADO:
            return 'El DTE fue rechazado. Solo corresponde inutilizar el número.'
        if documento.es_no_enviado_con_numero:
            return 'El DTE no fue enviado: no se cancela en SIFEN; corresponde inutilizar el número.'
        return 'Solo se pueden cancelar DTE aprobados por SIFEN.'
    limite = limite_cancelacion(documento)
    if limite and timezone.now() > limite:
        return 'Venció el plazo de cancelación. Corresponde emitir una nota de crédito.'
    notas_vigentes = False
    if hasattr(documento, 'notas_asociadas'):
        notas_vigentes = documento.notas_asociadas.exclude(documento__estado=E.CANCELADO).exists()
    if notas_vigentes:
        return 'Hay notas asociadas vigentes. Cancelá primero la última nota asociada.'
    return None


def acciones_permitidas(documento):
    acciones = []
    e = documento.estado
    if e in {E.BORRADOR, E.RECHAZADO}:
        acciones.append('editar')
        acciones.append('generar_xml')
    if e == E.GENERADO:
        acciones.append('firmar')
        acciones.append('volver_borrador')
    if e == E.FIRMADO:
        acciones.append('enviar')
    if e == E.ENVIADO:
        acciones.append('consultar')
    if documento.esta_aprobado:
        bloqueo = bloqueo_cancelacion(documento)
        if bloqueo is None:
            acciones.append('solicitar_cancelacion')
            acciones.append('emitir_nota_credito')
            acciones.append('emitir_nota_debito')
        else:
            if 'nota de crédito' in bloqueo.lower() or 'plazo' in bloqueo.lower():
                acciones.append('emitir_nota_credito')
                acciones.append('emitir_nota_debito')
    if e == E.RECHAZADO:
        acciones.append('inutilizar')
    if documento.es_no_enviado_con_numero:
        acciones.append('inutilizar')
    return acciones
