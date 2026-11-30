"""Construcción de XML DE (SIFEN v150).

Alineado al ejemplo v150 (`documentos_fiscales/xsd/v150/Extructura xml_DE.xml`)
y a los esquemas XSD v150 descargados de SET/e-Kuatia. La validación contra XSD
se ejecuta solo si `siRecepDE_v150.xsd` está presente.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from xml.etree import ElementTree as ET

from django.conf import settings
from django.utils import timezone

from documentos_fiscales import choices as c

XSD_DIR = Path(__file__).resolve().parents[1] / "xsd" / "v150"
NS_SIFEN = "http://ekuatia.set.gov.py/sifen/xsd"
NS_XSI = "http://www.w3.org/2001/XMLSchema-instance"

ET.register_namespace("", NS_SIFEN)
ET.register_namespace("xsi", NS_XSI)


@dataclass
class ResultadoXml:
    xml: str
    validado_xsd: bool
    advertencias: list[str]


def _q(tag: str) -> str:
    return f"{{{NS_SIFEN}}}{tag}"


def _sub(parent, tag, text=None, **attrs):
    attrib = {k: str(v) for k, v in attrs.items() if v is not None}
    el = ET.SubElement(parent, _q(tag), attrib)
    if text is not None:
        el.text = str(text)
    return el


def _dec(valor) -> Decimal:
    return valor if isinstance(valor, Decimal) else Decimal(str(valor or 0))


def _monto(valor, decimales=0) -> str:
    q = Decimal("1").scaleb(-decimales)
    return f"{_dec(valor).quantize(q, rounding=ROUND_HALF_UP):.{decimales}f}"


def _fecha_sifen(dt) -> str:
    if dt is None:
        dt = timezone.now()
    if timezone.is_aware(dt):
        dt = timezone.localtime(dt)
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


def _fecha_simple(dt) -> str:
    if dt is None:
        return ""
    if hasattr(dt, "date") and not isinstance(dt, type(timezone.now().date())):
        try:
            d = dt.date()
        except Exception:
            d = dt
    else:
        d = dt
    if hasattr(d, "strftime"):
        return d.strftime("%Y-%m-%d")
    return str(d)


def _texto(valor, max_len=None) -> str:
    s = str(valor or "").strip()
    return s[:max_len] if max_len else s


def _ruc_partes(ruc_raw: str) -> tuple[str, str]:
    ruc = _texto(ruc_raw).replace(".", "")
    if "-" in ruc:
        base, dv = ruc.split("-", 1)
    else:
        limpio = ruc.replace("-", "")
        base, dv = (limpio[:-1], limpio[-1:]) if limpio else ("", "0")
    base = base.lstrip("0") or "0"
    return base, dv or "0"


def _digito_verificador_ruc(base: str) -> str:
    # SIFEN usa DV módulo 11 base 11; si ya lo tenemos, no recalcular.
    k, total = 2, 0
    for ch in reversed(str(int(base))):
        total += int(ch) * k
        k = 2 if k > 10 else k + 1
    resto = total % 11
    dv = 11 - resto if resto > 1 else 0
    return str(dv)


TIPO_DOC_DESC = dict(c.TipoDocumento.choices)
TIPO_EMI_DESC = dict(c.TipoEmision.choices)
COND_OPE_DESC = {1: "Contado", 2: "Crédito"}
TIPO_TRA_DESC = {1: "Venta de mercadería", 2: "Prestación de servicios", 12: "Importación"}
TIPO_IMP_DESC = {1: "IVA", 2: "ISC", 3: "Renta", 4: "Ninguno", 5: "IVA - Renta"}
TIPO_PAGO_DESC = {
    1: "Efectivo", 2: "Cheque", 3: "Tarjeta de crédito", 4: "Tarjeta de débito",
    5: "Transferencia", 6: "Giro", 7: "Billetera electrónica", 8: "Tarjeta empresarial",
    9: "Vale", 10: "Retención", 11: "Pago por anticipo", 12: "Valor fiscal",
    13: "Valor comercial", 14: "Compensación", 15: "Ahorro", 16: "Pago bancario",
    17: "Pago Móvil", 18: "Donación", 19: "Promoción", 20: "Consumo Interno",
    21: "Pago Electrónico", 99: "Otro",
}
MONEDA_DESC = {"PYG": "Guarani", "USD": "Dolar americano", "EUR": "Euro"}
AFEC_IVA_DESC = {1: "Gravado IVA", 2: "Exonerado", 3: "Exento", 4: "Gravado parcial"}
MOTIVO_NOTA_DESC = getattr(c, "MOTIVO_NOTA_DESC_SIFEN", getattr(c, "MOTIVO_NC_DESC_SIFEN", dict(c.MotivoNotaCredito.choices)))
MOTIVO_REMISION_DESC = getattr(c, "MOTIVO_REMISION_DESC_SIFEN", dict(c.MotivoRemision.choices))
RESPONSABLE_REMISION_DESC = getattr(c, "RESPONSABLE_REMISION_DESC_SIFEN", dict(c.ResponsableRemision.choices))


TIPOS_CON_BUILDER_V150 = {
    c.TipoDocumento.FACTURA,
    c.TipoDocumento.NOTA_CREDITO,
    c.TipoDocumento.NOTA_DEBITO,
    c.TipoDocumento.AUTOFACTURA,
    c.TipoDocumento.NOTA_REMISION,
}


def construir_xml(doc) -> ResultadoXml:
    """Construye el XML del DE y valida contra XSD v150 si está disponible."""
    if doc.tipo_documento not in TIPOS_CON_BUILDER_V150:
        return _construir_generico(doc)

    advertencias: list[str] = []
    punto = doc.punto_expedicion
    empresa = punto.empresa
    fecha_emision = doc.fecha_emision or timezone.now()

    rDE = ET.Element(_q("rDE"), {
        f"{{{NS_XSI}}}schemaLocation": "http://ekuatia.set.gov.py/sifen/xsd siRecepDE_v150.xsd",
    })
    _sub(rDE, "dVerFor", "150")

    cdc = doc.cdc or f"DE{doc.pk}"
    de = _sub(rDE, "DE", Id=cdc)
    _sub(de, "dDVId", (cdc[-1:] if cdc else "0"))
    fecha_firma = timezone.localtime(fecha_emision) if timezone.is_aware(fecha_emision) else fecha_emision
    _sub(de, "dFecFirma", fecha_firma.strftime("%Y-%m-%dT%H:%M:%S"))
    _sub(de, "dSisFact", "1")

    _construir_g_opede(de, doc)
    _construir_g_timb(de, doc, punto)
    _construir_g_datgral(de, doc, punto, empresa, fecha_emision)
    _construir_g_dtipde(de, doc, advertencias)
    _construir_g_totsub(de, doc)
    _construir_g_camdeasoc(de, doc, advertencias)

    # Firma y QR van después de DE, dentro de rDE.
    _construir_signature_simulada(rDE, doc)
    _construir_g_camfufd(rDE, doc, advertencias)

    xml = ET.tostring(rDE, encoding="unicode", xml_declaration=True)
    validado, adv_xsd = _validar_xsd_si_existe(xml, doc.tipo_documento)
    advertencias.extend(adv_xsd)
    return ResultadoXml(xml=xml, validado_xsd=validado, advertencias=advertencias)


def _construir_g_opede(de, doc):
    g = _sub(de, "gOpeDE")
    _sub(g, "iTipEmi", str(int(doc.tipo_emision)))
    _sub(g, "dDesTipEmi", TIPO_EMI_DESC.get(int(doc.tipo_emision), "Normal"))
    _sub(g, "dCodSeg", _texto(doc.cod_seguridad).zfill(9)[-9:])
    if doc.observacion:
        _sub(g, "dInfoEmi", _texto(doc.observacion, 3000))
    # dInfoFisc opcional; no lo enviamos vacío.


def _construir_g_timb(de, doc, punto):
    g = _sub(de, "gTimb")
    tipo = doc.tipo_documento
    _sub(g, "iTiDE", str(int(c.TIPO_DOCUMENTO_SIFEN[tipo])))
    _sub(g, "dDesTiDE", TIPO_DOC_DESC.get(tipo, tipo))
    _sub(g, "dNumTim", str(punto.timbrado).zfill(8))
    _sub(g, "dEst", str(punto.establecimiento).zfill(3))
    _sub(g, "dPunExp", str(punto.punto_expedicion).zfill(3))
    _sub(g, "dNumDoc", f"{int(doc.numero or 0):07d}")
    fe_ini = punto.inicio_vigencia or (doc.fecha_emision.date() if doc.fecha_emision else None)
    if fe_ini:
        _sub(g, "dFeIniT", _fecha_simple(fe_ini))


def _construir_g_datgral(de, doc, punto, empresa, fecha_emision):
    g = _sub(de, "gDatGralOpe")
    _sub(g, "dFeEmiDE", _fecha_sifen(fecha_emision))

    g_ope = _sub(g, "gOpeCom")
    tipo_tra = int(getattr(doc, "tipo_transaccion", 1) or 1)
    _sub(g_ope, "iTipTra", str(tipo_tra))
    _sub(g_ope, "dDesTipTra", TIPO_TRA_DESC.get(tipo_tra, "Venta de mercadería"))
    _sub(g_ope, "iTImp", "1")
    _sub(g_ope, "dDesTImp", TIPO_IMP_DESC[1])
    moneda = _texto(doc.moneda or "PYG", 3).upper()
    _sub(g_ope, "cMoneOpe", moneda)
    _sub(g_ope, "dDesMoneOpe", MONEDA_DESC.get(moneda, moneda))
    if moneda != "PYG" and _dec(getattr(doc, "tipo_cambio", 1)) > 0:
        _sub(g_ope, "dCondTiCam", "1")
        _sub(g_ope, "dTiCam", _monto(doc.tipo_cambio, 4))

    _construir_g_emis(g, doc, punto, empresa)
    _construir_g_datrec(g, doc)


def _cod_o_default(valor, default, max_len):
    s = _texto(valor)
    return s[:max_len] if s.isdigit() else str(default)


def _construir_g_emis(g_dat, doc, punto, empresa):
    g = _sub(g_dat, "gEmis")
    ruc_base, dv = _ruc_partes(getattr(empresa, "ruc", ""))
    _sub(g, "dRucEm", ruc_base)
    _sub(g, "dDVEmi", dv)
    _sub(g, "iTipCont", str(int(getattr(doc, "receptor_tipo_contribuyente", 2) or 2)))
    # cTipReg opcional
    _sub(g, "dNomEmi", _texto(getattr(empresa, "razon_social", "") or getattr(empresa, "nombre", ""), 255))
    nom_fan = _texto(getattr(empresa, "nombre_comercial", "") or getattr(empresa, "nombre", ""), 255)
    if nom_fan:
        _sub(g, "dNomFanEmi", nom_fan)
    _sub(g, "dDirEmi", _texto(getattr(punto, "direccion", "") or getattr(empresa, "direccion", ""), 255) or "-")
    num_cas = _texto(getattr(punto, "numero_casa", "") or "0", 6) or "0"
    _sub(g, "dNumCas", num_cas)

    # Catálogos SIFEN: se usan códigos configurados si el valor es numérico; si no, defaults seguros.
    dep_cod = _cod_o_default(getattr(punto, "departamento_geo", ""), "1", 2)
    dep_desc = _texto(getattr(punto, "departamento_geo_desc", "") or getattr(punto, "departamento_geo", "") or "CAPITAL", 30)
    if dep_desc.isdigit():
        dep_desc = "CAPITAL"
    ciu_cod = _cod_o_default(getattr(punto, "ciudad", ""), "1", 5)
    ciu_desc = _texto(getattr(punto, "ciudad_desc", "") or getattr(punto, "ciudad", "") or "ASUNCION (DISTRITO)", 30)
    if ciu_desc.isdigit():
        ciu_desc = "ASUNCION (DISTRITO)"
    _sub(g, "cDepEmi", dep_cod)
    _sub(g, "dDesDepEmi", dep_desc)
    dis_cod = _texto(getattr(punto, "distrito", "") or "")
    dis_desc = _texto(getattr(punto, "distrito_desc", "") or "")
    if dis_cod.isdigit():
        _sub(g, "cDisEmi", dis_cod[:4])
        _sub(g, "dDesDisEmi", dis_desc or dis_cod[:4])
    _sub(g, "cCiuEmi", ciu_cod)
    _sub(g, "dDesCiuEmi", ciu_desc)

    tel = _texto(getattr(empresa, "telefono", "") or getattr(punto, "telefono", "") or "000000", 15)
    _sub(g, "dTelEmi", tel)
    email = _texto(getattr(empresa, "email", "") or "sin-correo@empresa.com", 80)
    _sub(g, "dEmailE", email)
    g_act = _sub(g, "gActEco")
    act_cod = _texto(getattr(empresa, "actividad_economica_codigo", "") or "", 8)
    act_desc = _texto(getattr(empresa, "actividad_economica", "") or getattr(empresa, "actividades_economicas", "") or "Actividad económica", 300)
    # actividades_economicas puede ser multilinea; tomar la primera línea
    if "\n" in act_desc:
        act_desc = act_desc.splitlines()[0].strip() or act_desc
    if not act_cod:
        act_cod = "62010"
    _sub(g_act, "cActEco", act_cod)
    _sub(g_act, "dDesActEco", act_desc)


def _construir_g_datrec(g_dat, doc):
    g = _sub(g_dat, "gDatRec")
    nat = int(getattr(doc, "receptor_naturaleza", c.NaturalezaReceptor.CONTRIBUYENTE) or 1)
    _sub(g, "iNatRec", str(nat))
    _sub(g, "iTiOpe", str(int(getattr(doc, "tipo_transaccion", 1) or 1)))
    _sub(g, "cPaisRec", "PRY")
    _sub(g, "dDesPaisRe", "Paraguay")
    if nat == c.NaturalezaReceptor.CONTRIBUYENTE:
        _sub(g, "iTiContRec", str(int(doc.receptor_tipo_contribuyente or c.TipoContribuyente.PERSONA_FISICA)))
        ruc_base, dv = _ruc_partes(doc.receptor_ruc or "")
        if ruc_base and ruc_base != "0":
            _sub(g, "dRucRec", ruc_base)
            _sub(g, "dDVRec", dv)
    else:
        tipo_doc = int(getattr(doc, "receptor_tipo_documento", c.TipoDocumentoIdentidad.CEDULA) or c.TipoDocumentoIdentidad.CEDULA)
        _sub(g, "iTipIDRec", str(tipo_doc))
        _sub(g, "dDTipIDRec", dict(c.TipoDocumentoIdentidad.choices).get(tipo_doc, "Otro"))
        _sub(g, "dNumIDRec", _texto(doc.receptor_documento or "0", 20))
    _sub(g, "dNomRec", _texto(doc.receptor_nombre or "SIN NOMBRE", 255))
    if doc.receptor_direccion:
        _sub(g, "dDirRec", _texto(doc.receptor_direccion, 255))
    if doc.receptor_email:
        _sub(g, "dEmailRec", _texto(doc.receptor_email, 80))


def _construir_g_dtipde(de, doc, advertencias):
    g = _sub(de, "gDtipDE")

    tipo = doc.tipo_documento
    es_fe_nc_nd = tipo in {c.TipoDocumento.FACTURA, c.TipoDocumento.NOTA_CREDITO, c.TipoDocumento.NOTA_DEBITO}
    es_afe = tipo == c.TipoDocumento.AUTOFACTURA
    es_nre = tipo == c.TipoDocumento.NOTA_REMISION

    # gCamFE para FE/NC/NDE
    if es_fe_nc_nd:
        g_fe = _sub(g, "gCamFE")
        ind_pres = 1  # operación presencial por defecto
        _sub(g_fe, "iIndPres", str(ind_pres))
        _sub(g_fe, "dDesIndPres", "Operación presencial")

    # gCamAE / gCamNCDE / gCamNRE antes de gCamCond según schema
    if es_afe:
        _construir_g_camae(g, doc, advertencias)
    if tipo in {c.TipoDocumento.NOTA_CREDITO, c.TipoDocumento.NOTA_DEBITO}:
        _construir_g_camncde(g, doc)
    if es_nre:
        _construir_g_camnre(g, doc, advertencias)

    # gCamCond (minOccurs 0 en schema; NRE puede omitirlo, pero es útil si hay condición)
    if not es_nre or getattr(doc, "condicion_operacion", None):
        g_cond = _sub(g, "gCamCond")
        cond = int(getattr(doc, "condicion_operacion", c.CondicionOperacion.CONTADO) or 1)
        _sub(g_cond, "iCondOpe", str(cond))
        _sub(g_cond, "dDCondOpe", COND_OPE_DESC.get(cond, "Contado"))
        if cond == c.CondicionOperacion.CREDITO:
            g_cred = _sub(g_cond, "gPagCred")
            _sub(g_cred, "iCondCred", "1")
            _sub(g_cred, "dDCondCred", "Plazo")
        else:
            g_pago = _sub(g_cond, "gPaConEIni")
            _sub(g_pago, "iTiPago", "1")
            _sub(g_pago, "dDesTiPag", TIPO_PAGO_DESC[1])
            _sub(g_pago, "dMonTiPag", _monto(doc.total_general, 0))
            moneda = _texto(doc.moneda or "PYG", 3).upper()
            _sub(g_pago, "cMoneTiPag", moneda)
            _sub(g_pago, "dDMoneTiPag", MONEDA_DESC.get(moneda, moneda))

    items = list(doc.items.all().order_by("orden", "id"))
    if not items:
        advertencias.append("El DTE no tiene ítems; se generó un ítem genérico para cumplir el esquema.")
        items = [None]
    for idx, item in enumerate(items, start=1):
        _construir_item(g, item, idx)


def _construir_g_camncde(g_dtip, doc):
    nota = getattr(doc, "datos_nota", None)
    g_nc = _sub(g_dtip, "gCamNCDE")
    if doc.tipo_documento == c.TipoDocumento.NOTA_DEBITO:
        motivo_default = int(getattr(c.MotivoNotaDebito, "AJUSTE_PRECIO", 8))
        motivo = int(getattr(nota, "motivo_nd", motivo_default) or motivo_default) if nota else motivo_default
    else:
        motivo_default = int(getattr(c.MotivoNotaCredito, "DEVOLUCION_AJUSTE_PRECIOS", 1))
        motivo = int(getattr(nota, "motivo_nc", motivo_default) or motivo_default) if nota else motivo_default
    if motivo not in MOTIVO_NOTA_DESC:
        motivo = motivo_default
    _sub(g_nc, "iMotEmi", str(motivo))
    _sub(g_nc, "dDesMotEmi", MOTIVO_NOTA_DESC.get(motivo, "Ajuste de precio"))


def _geo_por_defecto(doc):
    """Devuelve geo por defecto desde punto/empresa, con fallback seguro.

    Usa descripciones/códigos del punto o la empresa cuando existen; si no,
    cae a valores válidos para XSD v150 (Asunción/Capital).
    """
    punto = getattr(doc, "punto_expedicion", None)
    empresa = getattr(punto, "empresa", None) if punto else None
    fuentes = [punto, empresa]
    def _pick(*attrs, default=""):
        for obj in fuentes:
            if not obj:
                continue
            for attr in attrs:
                val = _texto(getattr(obj, attr, "") or "")
                if val:
                    return val
        return _texto(default)

    return {
        "direccion": _pick("direccion", default="-")[:255],
        "ciudad_cod": _pick("ciudad", "ciudad_codigo", "codigo_ciudad", default="1")[:5],
        "ciudad_desc": _pick("ciudad_desc", "ciudad_nombre", "nombre_ciudad", default="ASUNCION (DISTRITO)")[:30],
        "dep_cod": _pick("departamento_geo", "departamento", "departamento_codigo", "codigo_departamento", default="1")[:2],
        "dep_desc": _pick("departamento_desc", "departamento_nombre", "nombre_departamento", default="CAPITAL")[:30],
        "distrito_cod": _pick("distrito", "distrito_codigo", "codigo_distrito", default="")[:4],
        "distrito_desc": _pick("distrito_desc", "distrito_nombre", "nombre_distrito", default="DISTRITO")[:30],
    }


def _construir_g_camae(g_dtip, doc, advertencias):
    """Campos de Autofactura electrónica (gCamAE, SIFEN v150)."""
    ae = getattr(doc, "datos_autofactura", None)
    geo = _geo_por_defecto(doc)
    g = _sub(g_dtip, "gCamAE")
    nat = int(getattr(ae, "naturaleza_vendedor", c.NaturalezaVendedor.NO_CONTRIBUYENTE) or 1) if ae else 1
    if nat not in (1, 2):
        nat = 1
    _sub(g, "iNatVen", str(nat))
    _sub(g, "dDesNatVen", "No contribuyente" if nat == 1 else "Extranjero")

    tipo_doc = int(getattr(ae, "tipo_documento_vendedor", c.TipoDocumentoIdentidad.CEDULA) or 1) if ae else 1
    _sub(g, "iTipIDVen", str(tipo_doc))
    _sub(g, "dDTipIDVen", dict(c.TipoDocumentoIdentidad.choices).get(tipo_doc, "Otro"))
    _sub(g, "dNumIDVen", _texto(getattr(ae, "numero_documento_vendedor", "") or doc.receptor_documento or "0", 20))
    _sub(g, "dNomVen", _texto(getattr(ae, "nombre_vendedor", "") or doc.receptor_nombre or "SIN NOMBRE", 60))
    _sub(g, "dDirVen", _texto(getattr(ae, "direccion_vendedor", "") or doc.receptor_direccion or geo["direccion"], 255))
    _sub(g, "dNumCasVen", _texto(getattr(ae, "numero_casa_vendedor", "") or "0", 10))
    _sub(g, "cDepVen", _texto(getattr(ae, "departamento_vendedor", "") or geo["dep_cod"], 2))
    _sub(g, "dDesDepVen", _texto(getattr(ae, "departamento_vendedor_desc", "") or geo["dep_desc"], 30))
    dist_ven = _texto(getattr(ae, "distrito_vendedor", "") or geo["distrito_cod"], 4)
    if dist_ven:
        _sub(g, "cDisVen", dist_ven)
        _sub(g, "dDesDisVen", _texto(getattr(ae, "distrito_vendedor_desc", "") or geo["distrito_desc"], 30))
    _sub(g, "cCiuVen", _texto(getattr(ae, "ciudad_vendedor", "") or geo["ciudad_cod"], 5))
    _sub(g, "dDesCiuVen", _texto(getattr(ae, "ciudad_vendedor_desc", "") or geo["ciudad_desc"], 30))
    _sub(g, "dDirProv", _texto(getattr(ae, "direccion_proveedor", "") or geo["direccion"], 255))
    _sub(g, "cDepProv", _texto(getattr(ae, "departamento_proveedor", "") or geo["dep_cod"], 2))
    _sub(g, "dDesDepProv", _texto(getattr(ae, "departamento_proveedor_desc", "") or geo["dep_desc"], 30))
    dist_prov = _texto(getattr(ae, "distrito_proveedor", "") or geo["distrito_cod"], 4)
    if dist_prov:
        _sub(g, "cDisProv", dist_prov)
        _sub(g, "dDesDisProv", _texto(getattr(ae, "distrito_proveedor_desc", "") or geo["distrito_desc"], 30))
    _sub(g, "cCiuProv", _texto(getattr(ae, "ciudad_proveedor", "") or geo["ciudad_cod"], 5))
    _sub(g, "dDesCiuProv", _texto(getattr(ae, "ciudad_proveedor_desc", "") or geo["ciudad_desc"], 30))
    if not ae:
        advertencias.append("AFE sin DatosAutofactura: se usaron valores por defecto/configurados para gCamAE.")


def _construir_g_camnre(g_dtip, doc, advertencias):
    """Campos de Nota de Remisión Electrónica (gCamNRE, SIFEN v150)."""
    rem = getattr(doc, "datos_remision", None)
    g = _sub(g_dtip, "gCamNRE")
    motivo = int(getattr(rem, "motivo", 1) or 1) if rem else 1
    if motivo not in MOTIVO_REMISION_DESC and motivo != 99:
        motivo = 1
    _sub(g, "iMotEmiNR", str(motivo))
    desc_motivo = MOTIVO_REMISION_DESC.get(motivo)
    if not desc_motivo:
        desc_motivo = _texto(getattr(rem, "motivo_descripcion", "") or "Otro", 60)
    _sub(g, "dDesMotEmiNR", desc_motivo[:60])

    resp = int(getattr(rem, "responsable", 1) or 1) if rem else 1
    if resp not in RESPONSABLE_REMISION_DESC:
        resp = 1
    _sub(g, "iRespEmiNR", str(resp))
    _sub(g, "dDesRespEmiNR", RESPONSABLE_REMISION_DESC[resp])

    km = int(getattr(rem, "kilometros", 1) or 1) if rem else 1
    km = max(1, min(99999, km))
    _sub(g, "dKmR", str(km))
    fecha_emision = getattr(rem, "fecha_inicio_traslado", None) if rem else None
    if fecha_emision:
        _sub(g, "dFecEm", _fecha_simple(fecha_emision))
    if not rem:
        advertencias.append("NRE sin DatosRemision: se usaron valores por defecto para gCamNRE.")


def _construir_item(g_dtip, item, idx):
    g_item = _sub(g_dtip, "gCamItem")
    if item is None:
        _sub(g_item, "dCodInt", str(idx))
        _sub(g_item, "dDesProSer", "Ítem")
        _sub(g_item, "cUniMed", "77")
        _sub(g_item, "dDesUniMed", "UNI")
        _sub(g_item, "dCantProSer", "1")
        g_val = _sub(g_item, "gValorItem")
        _sub(g_val, "dPUniProSer", _monto(0, 4))
        _sub(g_val, "dTotBruOpeItem", _monto(0, 4))
        g_res = _sub(g_val, "gValorRestaItem")
        _sub(g_res, "dDescItem", "0")
        _sub(g_res, "dPorcDesIt", "0")
        _sub(g_res, "dDescGloItem", "0")
        _sub(g_res, "dAntPreUniIt", "0")
        _sub(g_res, "dAntGloPreUniIt", "0")
        _sub(g_res, "dTotOpeItem", _monto(0, 4))
        g_iva = _sub(g_item, "gCamIVA")
        _sub(g_iva, "iAfecIVA", "1")
        _sub(g_iva, "dDesAfecIVA", "Gravado IVA")
        _sub(g_iva, "dPropIVA", "100")
        _sub(g_iva, "dTasaIVA", "10")
        _sub(g_iva, "dBasGravIVA", "0")
        _sub(g_iva, "dLiqIVAItem", "0")
        _sub(g_iva, "dBasExe", "0")
        return

    cantidad = _dec(item.cantidad or 0)
    precio = _dec(item.precio_unitario or 0)
    descuento = _dec(getattr(item, "descuento", 0) or 0)
    total_bruto = cantidad * precio
    total_ope = _dec(getattr(item, "subtotal", None) if getattr(item, "subtotal", None) is not None else (total_bruto - descuento))
    tasa = int(getattr(item, "afectacion_iva", 10) or 10)
    if tasa not in (0, 5, 10):
        tasa = 10
    afec = 3 if tasa == 0 else 1

    _sub(g_item, "dCodInt", _texto(item.codigo or str(getattr(item, "orden", idx)), 20))
    _sub(g_item, "dDesProSer", _texto(item.descripcion, 120))
    _sub(g_item, "cUniMed", _texto(getattr(item, "unidad_medida", "77") or "77", 4))
    _sub(g_item, "dDesUniMed", "UNI")
    _sub(g_item, "dCantProSer", _monto(cantidad, 4))

    g_val = _sub(g_item, "gValorItem")
    _sub(g_val, "dPUniProSer", _monto(precio, 4))
    _sub(g_val, "dTotBruOpeItem", _monto(total_bruto, 4))
    g_res = _sub(g_val, "gValorRestaItem")
    porc = (descuento / total_bruto * Decimal("100")) if total_bruto else Decimal("0")
    _sub(g_res, "dDescItem", _monto(descuento, 4))
    _sub(g_res, "dPorcDesIt", _monto(porc, 8))
    _sub(g_res, "dDescGloItem", "0")
    _sub(g_res, "dAntPreUniIt", "0")
    _sub(g_res, "dAntGloPreUniIt", "0")
    _sub(g_res, "dTotOpeItem", _monto(total_ope, 4))

    g_iva = _sub(g_item, "gCamIVA")
    _sub(g_iva, "iAfecIVA", str(afec))
    _sub(g_iva, "dDesAfecIVA", AFEC_IVA_DESC.get(afec, "Gravado IVA"))
    _sub(g_iva, "dPropIVA", "100")
    _sub(g_iva, "dTasaIVA", str(tasa))
    if tasa == 10:
        liq = (total_ope / Decimal("11")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        base = total_ope - liq
    elif tasa == 5:
        liq = (total_ope / Decimal("21")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        base = total_ope - liq
    else:
        liq = Decimal("0")
        base = Decimal("0")
    _sub(g_iva, "dBasGravIVA", _monto(base, 0))
    _sub(g_iva, "dLiqIVAItem", _monto(liq, 0))
    _sub(g_iva, "dBasExe", "0" if tasa else _monto(total_ope, 0))


def _construir_g_totsub(de, doc):
    g = _sub(de, "gTotSub")
    exentas = _dec(doc.total_exenta)
    grav5 = _dec(doc.total_gravada_5)
    grav10 = _dec(doc.total_gravada_10)
    iva5 = _dec(doc.total_iva_5)
    iva10 = _dec(doc.total_iva_10)
    total_iva = _dec(doc.total_iva)
    total_ope = _dec(doc.total_general)

    # Si no hay desglose, derivar una aproximación desde ítems/totales.
    if not (exentas or grav5 or grav10) and total_ope:
        grav10 = total_ope
        if not iva10 and total_iva:
            iva10 = total_iva

    total_desc = Decimal("0")
    total_desc_glotem = Decimal("0")
    total_ant_item = Decimal("0")
    total_ant = Decimal("0")
    porc_desc_total = Decimal("0")
    desc_total = Decimal("0")
    anticipo = Decimal("0")
    redon = Decimal("0")

    base5 = (grav5 - iva5) if grav5 else Decimal("0")
    base10 = (grav10 - iva10) if grav10 else Decimal("0")

    _sub(g, "dSubExe", _monto(exentas, 0))
    _sub(g, "dSubExo", "0")
    _sub(g, "dSub5", _monto(grav5, 0))
    _sub(g, "dSub10", _monto(grav10, 0))
    _sub(g, "dTotOpe", _monto(total_ope, 0))
    _sub(g, "dTotDesc", _monto(total_desc, 0))
    _sub(g, "dTotDescGlotem", _monto(total_desc_glotem, 0))
    _sub(g, "dTotAntItem", _monto(total_ant_item, 0))
    _sub(g, "dTotAnt", _monto(total_ant, 0))
    _sub(g, "dPorcDescTotal", _monto(porc_desc_total, 8))
    _sub(g, "dDescTotal", _monto(desc_total, 0))
    _sub(g, "dAnticipo", _monto(anticipo, 0))
    _sub(g, "dRedon", _monto(redon, 0))
    _sub(g, "dTotGralOpe", _monto(total_ope, 0))
    _sub(g, "dIVA5", _monto(iva5, 0))
    _sub(g, "dIVA10", _monto(iva10, 0))
    _sub(g, "dTotIVA", _monto(total_iva, 0))
    _sub(g, "dBaseGrav5", _monto(base5, 0))
    _sub(g, "dBaseGrav10", _monto(base10, 0))
    _sub(g, "dTBasGraIVA", _monto(base5 + base10, 0))


def _construir_g_camdeasoc(de, doc, advertencias):
    """Agrega documentos asociados (gCamDEAsoc) para NC/NDE y otros casos."""
    nota = getattr(doc, "datos_nota", None)
    if not nota:
        return

    # Documento electrónico asociado (preferido)
    aso = getattr(nota, "documento_asociado", None)
    cdc_aso = _texto(getattr(nota, "cdc_asociado", "") or getattr(aso, "cdc", ""))
    timbrado = _texto(getattr(nota, "timbrado_asociado", "") or getattr(getattr(aso, "punto_expedicion", None), "timbrado", ""))
    est = _texto(getattr(nota, "establecimiento_asociado", "") or getattr(getattr(aso, "punto_expedicion", None), "establecimiento", ""))
    pexp = _texto(getattr(nota, "punto_asociado", "") or getattr(getattr(aso, "punto_expedicion", None), "punto_expedicion", ""))
    num = _texto(getattr(nota, "numero_asociado", "") or getattr(aso, "numero", ""))
    fecha_aso = getattr(nota, "fecha_asociado", None) or (getattr(aso, "fecha_emision", None).date() if getattr(aso, "fecha_emision", None) else None)

    g = _sub(de, "gCamDEAsoc")
    if cdc_aso:
        _sub(g, "iTipDocAso", "1")
        _sub(g, "dDesTipDocAso", "Electrónico")
        _sub(g, "dCdCDERef", cdc_aso)
    else:
        # Documento impreso u otro no electrónico
        _sub(g, "iTipDocAso", "2")
        _sub(g, "dDesTipDocAso", "Impreso")
        if timbrado:
            _sub(g, "dNTimDI", timbrado.zfill(8))
        if est:
            _sub(g, "dEstDocAso", str(est).zfill(3))
        if pexp:
            _sub(g, "dPExpDocAso", str(pexp).zfill(3))
        if num:
            # dNumDocAso puede ser alfanumérico en impreso; mantener dígitos si posible
            try:
                _sub(g, "dNumDocAso", f"{int(num):07d}")
            except Exception:
                _sub(g, "dNumDocAso", str(num)[:7])
        # Para impreso, SIFEN pide tipo de doc impreso y fecha
        tipo_aso = c.TIPO_DOCUMENTO_SIFEN.get(getattr(aso, "tipo_documento", c.TipoDocumento.FACTURA), "1")
        _sub(g, "iTipoDocAso", str(int(tipo_aso)))
        _sub(g, "dDTipoDocAso", TIPO_DOC_DESC.get(getattr(aso, "tipo_documento", c.TipoDocumento.FACTURA), "Factura"))
        if fecha_aso:
            _sub(g, "dFecEmiDI", _fecha_simple(fecha_aso))
        else:
            advertencias.append("NC sin CDC asociado ni fecha de documento impreso asociado.")


def _construir_signature_simulada(rde, doc):
    """Inserta una firma simulada estructuralmente válida para XSD.

    No es una firma XAdES real. Solo permite que el XML sea estructuralmente
    completo en ambiente de desarrollo/simulado.
    """
    ds = "http://www.w3.org/2000/09/xmldsig#"
    ET.register_namespace("ds", ds)
    sig = ET.SubElement(rde, f"{{{ds}}}Signature")
    signed_info = ET.SubElement(sig, f"{{{ds}}}SignedInfo")
    ET.SubElement(signed_info, f"{{{ds}}}CanonicalizationMethod", {
        "Algorithm": "http://www.w3.org/2001/10/xml-exc-c14n#"
    })
    ET.SubElement(signed_info, f"{{{ds}}}SignatureMethod", {
        "Algorithm": "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
    })
    ref = ET.SubElement(signed_info, f"{{{ds}}}Reference", {"URI": f"#{doc.cdc or 'DE'}"})
    transforms = ET.SubElement(ref, f"{{{ds}}}Transforms")
    ET.SubElement(transforms, f"{{{ds}}}Transform", {"Algorithm": "http://www.w3.org/2000/09/xmldsig#enveloped-signature"})
    ET.SubElement(transforms, f"{{{ds}}}Transform", {"Algorithm": "http://www.w3.org/2001/10/xml-exc-c14n#"})
    ET.SubElement(ref, f"{{{ds}}}DigestMethod", {"Algorithm": "http://www.w3.org/2001/04/xmlenc#sha256"})
    digest = hashlib.sha256((doc.cdc or str(doc.pk)).encode("utf-8")).digest()
    import base64
    ET.SubElement(ref, f"{{{ds}}}DigestValue").text = base64.b64encode(digest).decode("ascii")
    # SignatureValue base64 válido (no es firma real)
    dummy_sig = hashlib.sha256(f"SIMULADO:{doc.cdc}:{doc.pk}".encode("utf-8")).digest() * 8
    ET.SubElement(sig, f"{{{ds}}}SignatureValue").text = base64.b64encode(dummy_sig).decode("ascii")
    key_info = ET.SubElement(sig, f"{{{ds}}}KeyInfo")
    x509 = ET.SubElement(key_info, f"{{{ds}}}X509Data")
    # Certificado dummy base64 válido para pasar validación estructural de XSD; no es un cert real.
    dummy_cert = base64.b64encode(b"SIMULADO-SIN-VALIDEZ-FISCAL").decode("ascii")
    ET.SubElement(x509, f"{{{ds}}}X509Certificate").text = dummy_cert


def _construir_g_camfufd(rde, doc, advertencias):
    g = _sub(rde, "gCamFuFD")
    _sub(g, "dCarQR", _generar_qr_url(doc, advertencias))


def _generar_qr_url(doc, advertencias):
    """Genera URL de QR. En simulado usa endpoint de test y hash determinista."""
    base = "https://ekuatia.set.gov.py/consultas-test/qr"
    ambiente = str(getattr(settings, "SIFEN_AMBIENTE", "TEST")).upper()
    if ambiente == "PROD" and str(getattr(settings, "SIFEN_BACKEND", "SIMULADO")).upper() != "SIMULADO":
        base = "https://ekuatia.set.gov.py/consultas/qr"
    cdc = doc.cdc or ""
    fecha = doc.fecha_emision or timezone.now()
    if timezone.is_aware(fecha):
        fecha = timezone.localtime(fecha)
    d_fe = fecha.strftime("%Y-%m-%dT%H:%M:%S").encode("utf-8").hex()
    ruc_rec = _texto(doc.receptor_ruc).replace("-", "").replace(".", "")
    if not ruc_rec:
        ruc_rec = _texto(doc.receptor_documento) or "0"
    total = _monto(doc.total_general, 0)
    iva = _monto(doc.total_iva, 0)
    try:
        c_items = doc.items.count()
    except Exception:
        c_items = 0
    import base64
    digest = base64.b64encode(hashlib.sha256((cdc or "0").encode("utf-8")).digest()).decode("ascii")
    digest_hex = digest.encode("utf-8").hex()
    id_csc = _texto(getattr(settings, "SIFEN_ID_CSC", "") or "0001")
    # cHashQR = sha256 sobre concatenación de valores (aproximación determinista)
    hash_src = f"150{cdc}{d_fe}{ruc_rec}{total}{iva}{c_items}{digest_hex}{id_csc}"
    c_hash_qr = hashlib.sha256(hash_src.encode("utf-8")).hexdigest()
    params = (
        f"nVersion=150&Id={cdc}&dFeEmiDE={d_fe}&dRucRec={ruc_rec}"
        f"&dTotGralOpe={total}&dTotIVA={iva}&cItems={c_items}"
        f"&DigestValue={digest_hex}&IdCSC={id_csc}&cHashQR={c_hash_qr}"
    )
    if str(getattr(settings, "SIFEN_BACKEND", "SIMULADO")).upper() == "SIMULADO":
        advertencias.append("QR generado en modo simulado; no es válido para consulta SIFEN real.")
    return f"{base}?{params}"


def _construir_generico(doc):
    rDE = ET.Element(_q("rDE"), {
        f"{{{NS_XSI}}}schemaLocation": "http://ekuatia.set.gov.py/sifen/xsd siRecepDE_v150.xsd",
    })
    _sub(rDE, "dVerFor", "150")
    de = _sub(rDE, "DE", Id=doc.cdc or f"DE{doc.pk}")
    _sub(de, "dDVId", (doc.cdc or "0")[-1:])
    fecha = doc.fecha_emision or timezone.now()
    if timezone.is_aware(fecha):
        fecha = timezone.localtime(fecha)
    _sub(de, "dFecFirma", fecha.strftime("%Y-%m-%dT%H:%M:%S"))
    _sub(de, "dSisFact", "1")
    # Mínimo para no romper; tipos AFE/NRE requieren builder específico.
    g_timb = _sub(de, "gTimb")
    _sub(g_timb, "iTiDE", str(int(c.TIPO_DOCUMENTO_SIFEN.get(doc.tipo_documento, "1") or "1")))
    _sub(g_timb, "dDesTiDE", doc.get_tipo_documento_display())
    punto = doc.punto_expedicion
    _sub(g_timb, "dNumTim", str(punto.timbrado).zfill(8))
    _sub(g_timb, "dEst", str(punto.establecimiento).zfill(3))
    _sub(g_timb, "dPunExp", str(punto.punto_expedicion).zfill(3))
    _sub(g_timb, "dNumDoc", f"{int(doc.numero or 0):07d}")
    fe_ini = punto.inicio_vigencia or (doc.fecha_emision.date() if doc.fecha_emision else None)
    if fe_ini:
        _sub(g_timb, "dFeIniT", _fecha_simple(fe_ini))
    _construir_signature_simulada(rDE, doc)
    _construir_g_camfufd(rDE, doc, [])
    xml = ET.tostring(rDE, encoding="unicode", xml_declaration=True)
    return ResultadoXml(xml=xml, validado_xsd=False, advertencias=["Tipo de documento con XML genérico; completar builder específico v150."])


def _validar_xsd_si_existe(xml: str, tipo_documento: str) -> tuple[bool, list[str]]:
    xsd_path = XSD_DIR / "siRecepDE_v150.xsd"
    if not xsd_path.exists():
        return False, [f"XSD no encontrado: {xsd_path}. Descargá los esquemas v150 de SET en documentos_fiscales/xsd/v150/."]
    try:
        from lxml import etree
        parser = etree.XMLParser(remove_blank_text=False)
        schema_doc = etree.parse(str(xsd_path), parser)
        schema = etree.XMLSchema(schema_doc)
        doc_xml = etree.fromstring(xml.encode("utf-8"))
        if schema.validate(doc_xml):
            return True, []
        errores = [f"L{e.line}: {e.message}" for e in schema.error_log[:20]]
        return False, errores
    except Exception as exc:
        return False, [f"Error validando XSD: {exc}"]
