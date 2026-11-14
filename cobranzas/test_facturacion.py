"""
Tests de la emisión de facturas de venta con numeración fiscal.

Verifica que la factura se registre con el número DNIT/SIFEN, que el
correlativo no se reutilice y que un fallo en la transición de estado no
queme números.
"""
from decimal import Decimal
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from clientes_pedidos.models import Cliente, ItemPedido, Pedido
from configuraciones_maestras.models import Empresa, Factura, PuntoExpedicion, Sucursal
from seguridad_usuarios.models import Empleado

from .facturacion import anular_factura, emitir_factura

# Los PDF se generan en un directorio temporal: los tests no deben escribir
# en el `media/` real del proyecto.
MEDIA_TMP = tempfile.mkdtemp(prefix='skpy_test_media_')


@override_settings(MEDIA_ROOT=MEDIA_TMP)
class EmisionFacturaTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='facturero', password='secret123', is_superuser=True, is_staff=True)
        self.empresa = Empresa.objects.create(nombre='SKPY', ruc='4040174-0')
        self.sucursal = Sucursal.objects.create(
            empresa=self.empresa, nombre='Matriz', activa=True)
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal, nombre='Punto Matriz',
            timbrado='001', establecimiento='012', punto_expedicion='003')
        self.cliente = Cliente.objects.create(nombre='Cliente', ruc='1234567-8')
        self.empleado = Empleado.objects.create(nombre='Vendedor', documento_identidad='1')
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

    # ------------------------------------------------------------------
    # Registro de la factura
    # ------------------------------------------------------------------
    def test_emitir_crea_la_factura_con_el_numero_fiscal(self):
        factura = emitir_factura(self.pedido, usuario=self.user)
        self.assertEqual(factura.numero_factura, '001-012-003-0000000001')
        self.assertEqual(factura.timbrado, '001')
        self.assertEqual(factura.establecimiento, '012')
        self.assertEqual(factura.punto, '003')
        self.assertEqual(factura.secuencia, 1)

    def test_emitir_enlaza_la_factura_con_el_pedido(self):
        factura = emitir_factura(self.pedido, usuario=self.user)
        self.assertEqual(factura.pedido, self.pedido)
        self.assertEqual(self.pedido.facturas_emitidas.count(), 1)

    def test_emitir_cambia_el_estado_del_pedido(self):
        emitir_factura(self.pedido, usuario=self.user)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.estado, 'facturado_contado')

    def test_emitir_copia_los_importes_del_pedido(self):
        factura = emitir_factura(self.pedido, usuario=self.user)
        self.assertEqual(factura.subtotal, Decimal('90000.00'))
        self.assertEqual(factura.iva, Decimal('10000.00'))
        self.assertEqual(factura.total, Decimal('100000.00'))
        self.assertEqual(factura.saldo_pendiente, Decimal('0.00'))
        self.assertEqual(factura.estado, 'COBRADA')

    def test_emitir_registra_cliente_sucursal_y_empleado(self):
        factura = emitir_factura(self.pedido, usuario=self.user)
        self.assertEqual(factura.cliente, self.cliente)
        self.assertEqual(factura.sucursal, self.sucursal)
        self.assertEqual(factura.empleado, self.empleado)

    def test_el_pdf_se_genera_y_se_guarda(self):
        factura = emitir_factura(self.pedido, usuario=self.user)
        self.assertTrue(factura.pdf)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.factura_pdf.name, factura.pdf.name)

    # ------------------------------------------------------------------
    # Correlativo
    # ------------------------------------------------------------------
    def test_las_facturas_siguen_el_correlativo(self):
        primero = emitir_factura(self.pedido, usuario=self.user)
        segundo_pedido = Pedido.objects.create(
            cliente=self.cliente, vendedor=self.empleado, sucursal=self.sucursal,
            tipo='venta', venta_tipo='repuesto', estado='cobranzas',
            monto_total=Decimal('50000.00'), iva=Decimal('5000.00'),
        )
        segundo = emitir_factura(segundo_pedido, usuario=self.user)
        self.assertEqual(primero.numero_factura, '001-012-003-0000000001')
        self.assertEqual(segundo.numero_factura, '001-012-003-0000000002')

    def test_no_se_puede_facturar_dos_veces_el_mismo_pedido(self):
        emitir_factura(self.pedido, usuario=self.user)
        with self.assertRaises(ValidationError):
            emitir_factura(self.pedido, usuario=self.user)

    def test_un_fallo_no_consume_el_correlativo(self):
        """Si la transición de estado falla, no se quema ningún número."""
        self.pedido.estado = 'completado'
        self.pedido.save()
        with self.assertRaises(ValidationError):
            emitir_factura(self.pedido, usuario=self.user)
        self.punto.refresh_from_db()
        self.assertEqual(self.punto.secuencia_actual, 0)
        self.assertEqual(Factura.objects.count(), 0)
    def test_no_se_factura_un_pedido_que_no_es_venta(self):
        self.pedido.tipo = 'abastecimiento'
        self.pedido.save()
        with self.assertRaises(ValidationError):
            emitir_factura(self.pedido, usuario=self.user)

    def test_falla_si_no_hay_punto_de_expedicion_activo(self):
        self.punto.activo = False
        self.punto.save()
        with self.assertRaises(ValidationError):
            emitir_factura(self.pedido, usuario=self.user)

    # ------------------------------------------------------------------
    # Anulación
    # ------------------------------------------------------------------
    def test_anular_registra_el_motivo_y_la_fecha(self):
        factura = emitir_factura(self.pedido, usuario=self.user)
        anular_factura(factura, motivo='Error en el monto', usuario=self.user)
        factura.refresh_from_db()
        self.assertEqual(factura.estado, 'ANULADA')
        self.assertEqual(factura.motivo_anulacion, 'Error en el monto')
        self.assertIsNotNone(factura.fecha_anulacion)
        self.assertTrue(factura.esta_anulada)

    def test_anular_no_libera_el_correlativo(self):
        factura = emitir_factura(self.pedido, usuario=self.user)
        anular_factura(factura, motivo='Error en el monto')
        segundo_pedido = Pedido.objects.create(
            cliente=self.cliente, vendedor=self.empleado, sucursal=self.sucursal,
            tipo='venta', venta_tipo='repuesto', estado='cobranzas',
            monto_total=Decimal('50000.00'), iva=Decimal('5000.00'),
        )
        segunda = emitir_factura(segundo_pedido, usuario=self.user)
        self.assertEqual(segunda.numero_factura, '001-012-003-0000000002')

    def test_no_se_puede_anular_dos_veces(self):
        factura = emitir_factura(self.pedido, usuario=self.user)
        anular_factura(factura, motivo='Error')
        with self.assertRaises(ValidationError):
            anular_factura(factura, motivo='Otra vez')

    def test_no_se_puede_anular_sin_motivo(self):
        factura = emitir_factura(self.pedido, usuario=self.user)
        with self.assertRaises(ValidationError):
            anular_factura(factura, motivo='   ')


@override_settings(MEDIA_ROOT=MEDIA_TMP)
class FacturasViewsTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='facturero', password='secret123', is_superuser=True, is_staff=True)
        self.client.force_login(self.user)
        self.empresa = Empresa.objects.create(nombre='SKPY', ruc='4040174-0')
        self.sucursal = Sucursal.objects.create(
            empresa=self.empresa, nombre='Matriz', activa=True)
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal, nombre='Punto Matriz',
            timbrado='001', establecimiento='001', punto_expedicion='001')
        self.cliente = Cliente.objects.create(nombre='Cliente', ruc='1234567-8')
        self.empleado = Empleado.objects.create(nombre='Vendedor', documento_identidad='1')
        self.pedido = Pedido.objects.create(
            cliente=self.cliente, vendedor=self.empleado, sucursal=self.sucursal,
            tipo='venta', venta_tipo='repuesto', estado='cobranzas',
            monto_total=Decimal('100000.00'), iva=Decimal('10000.00'),
        )
        self.factura = emitir_factura(self.pedido, usuario=self.user)

    def test_la_vista_de_facturar_muestra_el_numero_emito(self):
        response = self.client.post(
            reverse('facturar_contado_cobranzas', kwargs={'pedido_id': self.pedido.id}))
        self.assertEqual(response.status_code, 302)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.estado, 'facturado_contado')
        self.assertEqual(self.pedido.facturas_emitidas.count(), 1)

    def test_el_detalle_del_pedido_muestra_el_numero_fiscal(self):
        response = self.client.get(
            reverse('detalle_pedido', kwargs={'pedido_id': self.pedido.id}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.factura.numero_factura)

    def test_la_lista_de_facturas_muestra_la_factura(self):
        response = self.client.get(reverse('lista_facturas'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.factura.numero_factura)

    def test_la_lista_de_facturas_filtra_por_estado(self):
        response = self.client.get(reverse('lista_facturas'), {'estado': 'ANULADA'})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.factura.numero_factura)

    def test_el_detalle_de_la_factura_muestra_los_datos_fiscales(self):
        response = self.client.get(
            reverse('detalle_factura', kwargs={'factura_id': self.factura.id}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '001-001-001-0000000001')
        self.assertContains(response, 'Timbrado')

    def test_la_vista_de_anular_cambia_el_estado(self):
        response = self.client.post(
            reverse('anular_factura', kwargs={'factura_id': self.factura.id}),
            {'motivo': 'Error en el monto'},
        )
        self.assertEqual(response.status_code, 302)
        self.factura.refresh_from_db()
        self.assertEqual(self.factura.estado, 'ANULADA')

    def test_la_vista_de_anular_pide_motivo(self):
        response = self.client.post(
            reverse('anular_factura', kwargs={'factura_id': self.factura.id}),
            {'motivo': ''},
        )
        self.assertEqual(response.status_code, 302)
        self.factura.refresh_from_db()
        self.assertNotEqual(self.factura.estado, 'ANULADA')

    def test_descargar_la_factura_devuelve_el_pdf(self):
        response = self.client.get(
            reverse('descargar_factura_cobranzas', kwargs={'pedido_id': self.pedido.id}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')

    def test_previsualizar_la_factura_muestra_el_numero(self):
        response = self.client.get(
            reverse('previsualizar_factura_cobranzas', kwargs={'pedido_id': self.pedido.id}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '001-001-001-0000000001')
