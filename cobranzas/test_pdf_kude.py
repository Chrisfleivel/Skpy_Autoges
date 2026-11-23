"""
Tests del PDF del KuDE: facturas registradas y PDFs de pedidos legacy.

El PDF de la factura emitida es el KuDE (en lugar del HTML xhtml2pdf de
antemano): contiene el número fiscal, el CDC de 44 dígitos y las franjas de
impuestos. Los pedidos facturados antes de la numeración se renderizan como
**borrador** (sin número ni CDC).
"""

from decimal import Decimal
import tempfile

from django.test import TestCase, override_settings

from clientes_pedidos.models import Cliente, Pedido
from configuraciones_maestras.models import Empresa, PuntoExpedicion, Sucursal
from seguridad_usuarios.models import Empleado

from .facturacion import emitir_factura, generar_pdf_factura
from .views import _generar_factura_pdf_para_pedido

# Los PDF se generan en un directorio temporal: los tests no deben escribir
# en el `media/` real del proyecto.
MEDIA_TMP = tempfile.mkdtemp(prefix='skpy_test_media_kude_')


def texto_pdf(ruta):
    from pypdf import PdfReader

    reader = PdfReader(ruta)
    return '\n'.join((pagina.extract_text() or '') for pagina in reader.pages)


@override_settings(MEDIA_ROOT=MEDIA_TMP)
class GenerarPdfFacturaTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(nombre='SKPY', ruc='4040174-0')
        self.sucursal = Sucursal.objects.create(
            empresa=self.empresa, nombre='Matriz', activa=True)
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal, nombre='Punto Matriz',
            timbrado='001', establecimiento='012', punto_expedicion='003')
        self.cliente = Cliente.objects.create(nombre='Cliente', ruc='1234567-8')
        self.empleado = Empleado.objects.create(
            nombre='Vendedor', documento_identidad='1')
        self.pedido = Pedido.objects.create(
            cliente=self.cliente,
            vendedor=self.empleado,
            sucursal=self.sucursal,
            tipo='venta',
            venta_tipo='repuesto',
            estado='cobranzas',
            monto_total=Decimal('100000.00'),
            iva=Decimal('10000.00'),
        )

    def test_el_pdf_es_un_kude_con_numero_cdc_y_vigencia(self):
        factura = emitir_factura(self.pedido)

        self.assertTrue(factura.pdf.name.startswith('facturas/factura_'))
        with open(factura.pdf.path, 'rb') as fh:
            self.assertTrue(fh.read(5).startswith(b'%PDF-'))
        self.assertEqual(factura.pedido.factura_pdf, factura.pdf.name)

        texto = texto_pdf(factura.pdf.path)
        self.assertIn('KuDE de Factura electrónica', texto)
        self.assertIn(factura.numero_factura, texto)
        self.assertTrue(len(factura.cdc) == 44)
        for i in range(0, len(factura.cdc), 4):
            self.assertIn(factura.cdc[i:i + 4], texto)

    def test_regenerar_el_pdf_mantiene_el_mismo_numero_y_cdc(self):
        factura = emitir_factura(self.pedido)
        primera = (factura.numero_factura, factura.cdc)

        ruta = generar_pdf_factura(factura)

        factura.refresh_from_db()
        self.assertEqual((factura.numero_factura, factura.cdc), primera)
        self.assertTrue(ruta.startswith('facturas/factura_'))


@override_settings(MEDIA_ROOT=MEDIA_TMP)
class PdfDePedidoSinFacturaTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(nombre='SKPY', ruc='4040174-0')
        self.sucursal = Sucursal.objects.create(
            empresa=self.empresa, nombre='Matriz', activa=True)
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal, nombre='Punto Matriz',
            timbrado='001', establecimiento='012', punto_expedicion='003')
        self.cliente = Cliente.objects.create(nombre='Cliente', ruc='1234567-8')

    def test_el_pdf_es_un_borrador_sin_numero_ni_cdc(self):
        pedido = Pedido.objects.create(
            cliente=self.cliente, sucursal=self.sucursal,
            tipo='venta', estado='facturado_contado',
            monto_total=Decimal('100000.00'), iva=Decimal('10000.00'))

        ruta = _generar_factura_pdf_para_pedido(pedido)

        self.assertIsNotNone(ruta)
        pedido.refresh_from_db()
        self.assertTrue(pedido.factura_pdf)
        texto = texto_pdf(pedido.factura_pdf.path)
        self.assertIn('BORRADOR', texto)
        self.assertIn(f'Pedido #{pedido.pk}', texto)
        self.assertNotIn('ekuatia', texto)  # sin QR

    def test_el_borrador_ya_existe_no_se_regenera(self):
        pedido = Pedido.objects.create(
            cliente=self.cliente, sucursal=self.sucursal,
            tipo='venta', estado='facturado_contado')
        primera = _generar_factura_pdf_para_pedido(pedido)
        segunda = _generar_factura_pdf_para_pedido(pedido)
        self.assertEqual(primera, segunda)
