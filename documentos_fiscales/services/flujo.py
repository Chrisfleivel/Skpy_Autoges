"""Acciones de flujo DTE (generar, firmar, enviar, consultar).

En SIMULADO, el envío resuelve de forma inmediata para desarrollo local.
En WS real (futuro), el flujo es asíncrono: recibe-lote -> consulta-lote/consulta CDC.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from documentos_fiscales import choices as c
from documentos_fiscales.services.estados import transicionar
from documentos_fiscales.services.firma import firmar_xml
from documentos_fiscales.services.sifen import get_sifen_client, registrar_respuesta_sifen
from documentos_fiscales.services.xml_builder import construir_xml


@transaction.atomic
def generar_xml_dte(doc, *, usuario=None):
    if doc.estado not in {c.EstadoDocumento.BORRADOR, c.EstadoDocumento.RECHAZADO, c.EstadoDocumento.GENERADO}:
        raise ValidationError(f"No se puede generar XML en estado {doc.estado}.")
    if not doc.cdc:
        doc.asegurar_cod_seguridad()
        doc.generar_cdc()
    resultado = construir_xml(doc)
    doc.xml_generado = resultado.xml
    doc.save(update_fields=["xml_generado", "cdc", "cod_seguridad"])
    if doc.estado != c.EstadoDocumento.GENERADO:
        transicionar(doc, c.EstadoDocumento.GENERADO, interno=True, xml_generado=resultado.xml)
    return resultado


@transaction.atomic
def firmar_dte(doc, *, usuario=None):
    if doc.estado != c.EstadoDocumento.GENERADO:
        raise ValidationError("Solo se puede firmar un DTE con XML generado.")
    if not doc.xml_generado:
        raise ValidationError("El DTE no tiene XML generado.")
    xml_firmado = firmar_xml(doc.xml_generado)
    transicionar(doc, c.EstadoDocumento.FIRMADO, interno=True, xml_firmado=xml_firmado)
    return doc


@transaction.atomic
def enviar_dte(doc, *, usuario=None):
    if doc.estado != c.EstadoDocumento.FIRMADO:
        raise ValidationError("Solo se puede enviar un DTE firmado.")
    client = get_sifen_client()
    backend = str(getattr(settings, "SIFEN_BACKEND", "SIMULADO")).upper()

    # Lote asignado en la misma transacción que el cambio a ENVIADO.
    resp_lote = client.enviar_lote([doc])
    lote_id = resp_lote.lote_id or resp_lote.protocolo or f"LOTE-{doc.pk}-{int(timezone.now().timestamp())}"
    transicionar(doc, c.EstadoDocumento.ENVIADO, interno=True, lote_sifen=str(lote_id)[:50])

    if backend == "SIMULADO":
        # Simulado: resolver respuesta inmediata por la vía única.
        estado_resp = resp_lote.estado if resp_lote.estado in {
            c.EstadoDocumento.APROBADO, c.EstadoDocumento.APROBADO_OBS, c.EstadoDocumento.RECHAZADO
        } else c.EstadoDocumento.APROBADO
        # Si el lote trajo resultado por CDC, usarlo.
        for r in resp_lote.resultados:
            if r.get("cdc") and doc.cdc and r.get("cdc") == doc.cdc:
                estado_resp = r.get("estado", estado_resp)
                resp_lote.codigo = r.get("codigo", resp_lote.codigo)
                resp_lote.mensaje = r.get("mensaje", resp_lote.mensaje)
                resp_lote.protocolo = r.get("protocolo", resp_lote.protocolo)
                break
        registrar_respuesta_sifen(
            doc,
            estado=estado_resp,
            codigo=resp_lote.codigo or "0",
            mensaje=resp_lote.mensaje or "Simulado: aprobado",
            protocolo=resp_lote.protocolo or f"SIM-{doc.cdc or doc.pk}",
            origen=c.OrigenRespuestaSifen.SIMULADO,
            fecha_respuesta=timezone.now(),
        )
    return doc


@transaction.atomic
def consultar_dte(doc, *, usuario=None):
    if doc.estado != c.EstadoDocumento.ENVIADO:
        raise ValidationError("Solo se puede consultar un DTE enviado.")
    client = get_sifen_client()
    backend = str(getattr(settings, "SIFEN_BACKEND", "SIMULADO")).upper()

    # Preferir consulta por lote si existe; si no, consulta por CDC.
    if doc.lote_sifen:
        resp = client.consultar_lote(doc.lote_sifen)
    else:
        resp = client.consultar_cdc(doc.cdc)

    # Aplicar respuesta si viene estado final.
    if backend == "SIMULADO" and not resp.estado:
        resp.estado = c.EstadoDocumento.APROBADO

    if resp.estado in {c.EstadoDocumento.APROBADO, c.EstadoDocumento.APROBADO_OBS, c.EstadoDocumento.RECHAZADO}:
        registrar_respuesta_sifen(
            doc,
            estado=resp.estado,
            codigo=resp.codigo,
            mensaje=resp.mensaje,
            protocolo=resp.protocolo or doc.protocolo,
            origen=getattr(resp, "origen", c.OrigenRespuestaSifen.SIMULADO),
            fecha_respuesta=timezone.now(),
        )
    return doc
