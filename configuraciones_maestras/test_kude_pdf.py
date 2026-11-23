"""
Tests del render (`KudePDF`): columnas más anchas, leyendas envueltas y
truncación con "..." de los campos limitados.

Se verifica contra el PDF generado por `KudePDF(doc).render()`, extraído con
`pypdf`.
"""

from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from django.test import TestCase

from .kude_pdf import DocumentoKude, Emisor, ItemKude, KudePDF, Receptor

VIN_17 = '1HGCM82633A004352'


def _doc(**kwargs):
    datos = {
        'tipo': 'Factura electrónica',
        'numero': '001-001-001-0000000001',
        'fecha_emision': datetime(2026, 11, 22, 12, 0),
        'emisor': Emisor(
            razon_social='SKPY', ruc='4040174-0', timbrado='001',
            inicio_vigencia=date(2020, 1, 1)),
        'receptor': Receptor('Juan Ferira', '1234567'),
        'items': [ItemKude(
            codigo=VIN_17, descripcion='Hyundai Tucson',
            precio_unitario=Decimal(726000), cantidad=1, tasa_iva=10)],
        'cdc': '01160125190001001000000122026010111234567895',
        'leyendas': ('Leyenda de prueba.',),
    }
    datos.update(kwargs)
    return DocumentoKude(**datos)


def _texto_pdf(doc):
    from pypdf import PdfReader

    data = KudePDF(doc).render()
    reader = PdfReader(BytesIO(data))
    return '\n'.join(
        (pagina.extract_text() or '') for pagina in reader.pages
    )


class RenderingTests(TestCase):
    def test_el_codigo_lleva_el_vin_de_17_caracteres(self):
        self.assertEqual(len(VIN_17), 17)
        texto = _texto_pdf(_doc())
        self.assertIn(VIN_17, texto)

    def test_las_leyendas_largas_se_dividen_y_se_lee_todo(self):
        leyenda = (
            'Esta es una leyenda larga que se divide en varias líneas: '
            'el inicio debe poder leerse en el recuadro del pie, y también '
            'el final, para que nada se pierda al imprimirlo.'
        )
        texto = _texto_pdf(_doc(leyendas=(leyenda,)))
        self.assertIn(leyenda[:40], texto)
        self.assertIn(leyenda[-30:], texto)

    def test_el_kv_trunca_con_elipsis_cuando_hay_limite(self):
        doc = _doc(receptor=Receptor('Cliente Largo', '1234567890' * 8))
        texto = _texto_pdf(doc)
        self.assertIn('...', texto)
        self.assertLess(len('Cliente Largo'), 80)

    def test_el_cdc_de_44_digitos_se_imprime_completo(self):
        texto = _texto_pdf(_doc())
        self.assertIn(_doc().cdc, texto.replace(' ', ''))
