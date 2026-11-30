"""Adaptador SIFEN.

``registrar_respuesta_sifen`` es el único camino a APROBADO/APROBADO_OBS/RECHAZADO
para DTE, y también aplica respuestas a eventos e inutilizaciones.

Flujo asíncrono (guía 2024): recibe-lote (hasta 50 DE) -> consulta-lote -> consulta CDC.
En modo SIMULADO se puede resolver de forma inmediata para desarrollo local.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from documentos_fiscales import choices as c
from documentos_fiscales.models import DocumentoElectronico, EventoDocumento, InutilizacionNumeracion
from documentos_fiscales.services.estados import transicionar


class SifenError(Exception):
    pass


@dataclass
class RespuestaSifen:
    estado: str = ""
    codigo: str = ""
    mensaje: str = ""
    protocolo: str = ""
    fecha_respuesta=None
    origen: str = c.OrigenRespuestaSifen.SIMULADO
    raw: str = ""
    lote_id: str = ""
    resultados: list[dict] = field(default_factory=list)


class SifenClient:
    def enviar_lote(self, documentos):
        raise NotImplementedError

    def consultar_lote(self, lote_id):
        raise NotImplementedError

    def consultar_cdc(self, cdc):
        raise NotImplementedError

    def enviar_evento(self, evento):
        raise NotImplementedError


class SifenSimulado(SifenClient):
    """Backend local para pruebas. No puede usarse en ambiente PROD."""

    def __init__(self):
        if str(getattr(settings, "SIFEN_AMBIENTE", "TEST")).upper() == "PROD":
            raise SifenError("SifenSimulado no puede usarse con SIFEN_AMBIENTE=PROD.")

    def enviar_lote(self, documentos):
        docs = list(documentos)
        if len(docs) > 50:
            return RespuestaSifen(estado="", codigo="0301", mensaje="Lote no encolado: más de 50 DE.", origen=c.OrigenRespuestaSifen.SIMULADO)
        lote_id = f"SIM-LOTE-{int(timezone.now().timestamp())}"
        resultados = []
        for doc in docs:
            resultados.append({
                "cdc": getattr(doc, "cdc", "") or "",
                "estado": c.EstadoDocumento.APROBADO,
                "codigo": "0260",
                "mensaje": "Simulado: aprobado",
                "protocolo": f"SIM-{getattr(doc, 'cdc', '') or doc.pk}",
            })
        return RespuestaSifen(
            estado=c.EstadoDocumento.APROBADO,
            codigo="0300",
            mensaje="Simulado: lote recibido con éxito",
            protocolo=lote_id,
            lote_id=lote_id,
            origen=c.OrigenRespuestaSifen.SIMULADO,
            resultados=resultados,
        )

    def consultar_lote(self, lote_id):
        return RespuestaSifen(
            estado=c.EstadoDocumento.APROBADO,
            codigo="0362",
            mensaje=f"Simulado: procesamiento de lote {lote_id} concluido",
            protocolo=str(lote_id or ""),
            lote_id=str(lote_id or ""),
            origen=c.OrigenRespuestaSifen.SIMULADO,
            resultados=[],
        )

    def consultar_cdc(self, cdc):
        return RespuestaSifen(
            estado=c.EstadoDocumento.APROBADO,
            codigo="0422",
            mensaje="Simulado: CDC encontrado",
            protocolo=f"SIM-{cdc}",
            origen=c.OrigenRespuestaSifen.SIMULADO,
        )

    def enviar_evento(self, evento):
        return RespuestaSifen(estado=c.EstadoEvento.ACEPTADO, codigo="0", mensaje="Simulado: evento aceptado", origen=c.OrigenRespuestaSifen.SIMULADO)


class SifenWS(SifenClient):
    """Stub para integración real futura (WS asíncronos SIFEN)."""

    def _no_impl(self, nombre):
        raise SifenError(
            f"Backend SIFEN WS no implementado para {nombre}. "
            "Configurá SIFEN_BACKEND=SIMULADO para pruebas locales."
        )

    def enviar_lote(self, documentos):
        docs = list(documentos)
        if len(docs) > 50:
            raise SifenError("El lote no puede superar 50 DE (guía asíncrona SIFEN).")
        self._no_impl("recibe-lote")

    def consultar_lote(self, lote_id):
        self._no_impl("consulta-lote")

    def consultar_cdc(self, cdc):
        self._no_impl("consulta")

    def enviar_evento(self, evento):
        self._no_impl("evento")


def get_sifen_client():
    backend = str(getattr(settings, "SIFEN_BACKEND", "SIMULADO")).upper()
    if backend == "WS":
        return SifenWS()
    return SifenSimulado()


def _normalizar_estado_dte(estado):
    estado = (estado or "").strip().upper()
    validos = {c.EstadoDocumento.APROBADO, c.EstadoDocumento.APROBADO_OBS, c.EstadoDocumento.RECHAZADO}
    if estado not in validos:
        raise ValidationError(f"Estado de respuesta inválido: {estado}. Debe ser APROBADO, APROBADO_OBS o RECHAZADO.")
    return estado


def _normalizar_estado_evento(estado):
    estado = (estado or "").strip().upper()
    validos = {c.EstadoEvento.ACEPTADO, c.EstadoEvento.RECHAZADO}
    if estado not in validos:
        raise ValidationError(f"Estado de evento inválido: {estado}. Debe ser ACEPTADO o RECHAZADO.")
    return estado


@transaction.atomic
def registrar_respuesta_sifen(documento, *, estado, codigo="", mensaje="", protocolo="", origen=None, fecha_respuesta=None):
    """Único camino para aplicar respuesta SIFEN a un DTE."""
    if not isinstance(documento, DocumentoElectronico):
        documento = DocumentoElectronico.objects.get(pk=getattr(documento, "pk", documento))
    estado = _normalizar_estado_dte(estado)
    origen = origen or c.OrigenRespuestaSifen.SIMULADO
    fecha_respuesta = fecha_respuesta or timezone.now()

    if documento.estado != c.EstadoDocumento.ENVIADO:
        raise ValidationError("Solo se puede registrar respuesta para DTE en estado ENVIADO.")

    transicionar(
        documento,
        estado,
        interno=True,
        codigo_respuesta=str(codigo or "")[:10],
        mensaje_respuesta=mensaje or "",
        protocolo=protocolo or "",
        fecha_respuesta=fecha_respuesta,
        origen_respuesta=origen,
        fecha_aprobacion=fecha_respuesta if estado in c.ESTADOS_APROBADOS else documento.fecha_aprobacion,
    )
    return documento


@transaction.atomic
def registrar_respuesta_evento(evento, *, estado, codigo="", mensaje="", protocolo="", origen=None, fecha_respuesta=None):
    """Aplica respuesta SIFEN a evento de cancelación/inutilización."""
    if not isinstance(evento, EventoDocumento):
        evento = EventoDocumento.objects.get(pk=getattr(evento, "pk", evento))
    estado = _normalizar_estado_evento(estado)
    origen = origen or c.OrigenRespuestaSifen.SIMULADO
    fecha_respuesta = fecha_respuesta or timezone.now()

    if evento.estado != c.EstadoEvento.PENDIENTE:
        raise ValidationError("El evento no está pendiente.")

    evento.estado = estado
    evento.codigo_respuesta = str(codigo or "")[:10]
    evento.mensaje_respuesta = mensaje or ""
    evento.protocolo = protocolo or ""
    evento.fecha_respuesta = fecha_respuesta
    evento.origen_respuesta = origen
    evento.save()

    if evento.tipo == c.TipoEvento.CANCELACION and estado == c.EstadoEvento.ACEPTADO and evento.documento_id:
        doc = evento.documento
        if doc.estado in c.ESTADOS_APROBADOS:
            transicionar(doc, c.EstadoDocumento.CANCELADO, interno=True)
    return evento


@transaction.atomic
def registrar_respuesta_inutilizacion(inutilizacion, *, estado, codigo="", mensaje="", protocolo="", origen=None, fecha_respuesta=None):
    if not isinstance(inutilizacion, InutilizacionNumeracion):
        inutilizacion = InutilizacionNumeracion.objects.get(pk=getattr(inutilizacion, "pk", inutilizacion))
    estado = _normalizar_estado_evento(estado)
    origen = origen or c.OrigenRespuestaSifen.SIMULADO
    fecha_respuesta = fecha_respuesta or timezone.now()

    if inutilizacion.estado != c.EstadoEvento.PENDIENTE:
        raise ValidationError("La inutilización no está pendiente.")

    inutilizacion.estado = estado
    inutilizacion.codigo_respuesta = str(codigo or "")[:10]
    inutilizacion.mensaje_respuesta = mensaje or ""
    inutilizacion.protocolo = protocolo or ""
    inutilizacion.fecha_respuesta = fecha_respuesta
    inutilizacion.origen_respuesta = origen
    inutilizacion.save()
    return inutilizacion
