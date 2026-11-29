"""
Ayudas y pruebas básicas para las exportaciones CSV compatibles con Excel.

El estándar verificado es: BOM UTF-8, separador ``;``, finales de línea CRLF
y una cabecera con empresa, fecha y documento.
"""

from django.test import TestCase
from django.utils import timezone

from .csv import preparar_csv


def afirmar_csv_excel(testcase, response, nombre_archivo=None, texto=None, documento=None):
    """Valida el formato Excel de una respuesta CSV y devuelve su contenido."""
    testcase.assertTrue(response.content.startswith(b'\xef\xbb\xbf'))
    contenido = response.content.decode('utf-8-sig')
    testcase.assertIn(';', contenido)
    testcase.assertIn('\r\n', contenido)
    testcase.assertIn('Empresa;', contenido)
    testcase.assertIn(
        f'Fecha;{timezone.localdate().strftime("%d/%m/%Y")}\r\n', contenido)
    if nombre_archivo:
        testcase.assertIn(
            f'filename="{nombre_archivo}"',
            response['Content-Disposition'],
        )
    if texto:
        testcase.assertIn(texto, contenido)
    if documento:
        testcase.assertIn(f'Documento;{documento}\r\n', contenido)
    return contenido


class PrepararCsvTests(TestCase):
    def test_preparar_csv_incluye_bom_separador_crlf_y_cabecera(self):
        response, writer = preparar_csv('prueba.csv', 'Prueba')

        writer.writerow(['Encabezado', 'Detalle'])
        writer.writerow(['Áñó', 'Valor con ; punto'])

        self.assertTrue(response.content.startswith(b'\xef\xbb\xbf'))
        contenido = response.content.decode('utf-8-sig')
        cabecera = (
            'Empresa;No configurada\r\n'
            f'Fecha;{timezone.localdate().strftime("%d/%m/%Y")}\r\n'
            'Documento;Prueba\r\n'
            '\r\n'
        )
        self.assertTrue(contenido.startswith(cabecera))
        self.assertIn('Encabezado;Detalle\r\n', contenido)
        self.assertIn('Áñó;"Valor con ; punto"\r\n', contenido)
        self.assertIn('filename="prueba.csv"', response['Content-Disposition'])
        self.assertTrue(response['Content-Type'].startswith('text/csv'))
