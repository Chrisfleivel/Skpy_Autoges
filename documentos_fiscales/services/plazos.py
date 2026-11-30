"""Plazos de eventos SIFEN (Manual Técnico v150, cap. 4/11)."""

from datetime import date, timedelta

from documentos_fiscales import choices as c

HORAS_CANCELACION_FE = 48        # Factura electrónica
HORAS_CANCELACION_OTROS = 168    # AFE, NCE, NDE, NRE
DIAS_RECEPTOR = 45               # conformidad / disconformidad / desconocimiento


def _fecha_referencia_cancelacion(documento):
    """Fecha de referencia para el plazo de cancelación.

    Usa ``fecha_aprobacion`` si existe; si no, ``fecha_emision``. Esto permite
    operar en modo local/simulado sin respuesta real de SIFEN.
    """
    return documento.fecha_aprobacion or documento.fecha_emision


def limite_cancelacion(documento):
    ref = _fecha_referencia_cancelacion(documento)
    if ref is None:
        return None
    horas = (
        HORAS_CANCELACION_FE
        if documento.tipo_documento == c.TipoDocumento.FACTURA
        else HORAS_CANCELACION_OTROS
    )
    return ref + timedelta(hours=horas)


def limite_inutilizacion(fecha_consumo: date, vigente_hasta: date | None = None) -> date:
    """Hasta el día 15 del mes siguiente al consumo de la numeración.

    Si el timbrado tiene fin de vigencia, el límite no puede superarlo.
    """
    anho = fecha_consumo.year + (1 if fecha_consumo.month == 12 else 0)
    mes = 1 if fecha_consumo.month == 12 else fecha_consumo.month + 1
    limite = date(anho, mes, 15)
    return min(limite, vigente_hasta) if vigente_hasta else limite
