"""Firma de DTE.

Firma real no implementada. En modo SIMULADO, se marca la firma como simulada
dentro de la estructura ds:Signature del rDE (coherente con XSD v150).
"""
from __future__ import annotations

import base64
import hashlib
from xml.etree import ElementTree as ET

from django.conf import settings


class FirmaError(Exception):
    pass


NS_DS = "http://www.w3.org/2000/09/xmldsig#"
NS_SIFEN = "http://ekuatia.set.gov.py/sifen/xsd"


def firmar_xml(xml: str) -> str:
    backend = str(getattr(settings, "SIFEN_BACKEND", "SIMULADO")).upper()
    ambiente = str(getattr(settings, "SIFEN_AMBIENTE", "TEST")).upper()
    if backend != "SIMULADO" and ambiente == "PROD":
        raise FirmaError(
            "Firma digital real no implementada. Configure SIFEN_BACKEND=SIMULADO para pruebas."
        )
    return _firmar_simulado(xml)


def _firmar_simulado(xml: str) -> str:
    """Reemplaza/inserta ds:Signature simulada en el rDE."""
    try:
        ET.register_namespace("", NS_SIFEN)
        ET.register_namespace("xsi", "http://www.w3.org/2001/XMLSchema-instance")
        ET.register_namespace("ds", NS_DS)
        root = ET.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    except Exception:
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            "<!-- FIRMA SIMULADA - SIN VALIDEZ FISCAL -->\n" + str(xml)
        )

    # Remover Signature existente
    for child in list(root):
        if child.tag in (f"{{{NS_DS}}}Signature", "Signature", f"{{{NS_DS}}}Signature"):
            root.remove(child)

    de = root.find(f"{{{NS_SIFEN}}}DE")
    cdc = de.get("Id") if de is not None else "SIMULADO"
    de_bytes = ET.tostring(de, encoding="utf-8") if de is not None else xml.encode("utf-8")
    digest = base64.b64encode(hashlib.sha256(de_bytes).digest()).decode("ascii")
    sig_value = base64.b64encode(hashlib.sha256(f"FIRMA-SIMULADA:{cdc}".encode("utf-8")).digest() * 8).decode("ascii")
    cert = base64.b64encode(b"CERTIFICADO-SIMULADO-SIN-VALIDEZ-FISCAL").decode("ascii")

    sig = ET.Element(f"{{{NS_DS}}}Signature")
    signed_info = ET.SubElement(sig, f"{{{NS_DS}}}SignedInfo")
    ET.SubElement(signed_info, f"{{{NS_DS}}}CanonicalizationMethod", {"Algorithm": "http://www.w3.org/2001/10/xml-exc-c14n#"})
    ET.SubElement(signed_info, f"{{{NS_DS}}}SignatureMethod", {"Algorithm": "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"})
    ref = ET.SubElement(signed_info, f"{{{NS_DS}}}Reference", {"URI": f"#{cdc}"})
    transforms = ET.SubElement(ref, f"{{{NS_DS}}}Transforms")
    ET.SubElement(transforms, f"{{{NS_DS}}}Transform", {"Algorithm": "http://www.w3.org/2000/09/xmldsig#enveloped-signature"})
    ET.SubElement(transforms, f"{{{NS_DS}}}Transform", {"Algorithm": "http://www.w3.org/2001/10/xml-exc-c14n#"})
    ET.SubElement(ref, f"{{{NS_DS}}}DigestMethod", {"Algorithm": "http://www.w3.org/2001/04/xmlenc#sha256"})
    ET.SubElement(ref, f"{{{NS_DS}}}DigestValue").text = digest
    ET.SubElement(sig, f"{{{NS_DS}}}SignatureValue").text = sig_value
    ki = ET.SubElement(sig, f"{{{NS_DS}}}KeyInfo")
    xd = ET.SubElement(ki, f"{{{NS_DS}}}X509Data")
    ET.SubElement(xd, f"{{{NS_DS}}}X509Certificate").text = cert

    gcam = root.find(f"{{{NS_SIFEN}}}gCamFuFD")
    if gcam is not None:
        idx = list(root).index(gcam)
        root.insert(idx, sig)
    else:
        root.append(sig)

    body = ET.tostring(root, encoding="unicode")
    if body.lstrip().startswith("<?xml"):
        body = body.split("?>", 1)[1].lstrip()
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<!-- FIRMA SIMULADA - SIN VALIDEZ FISCAL -->\n"
        + body
    )
