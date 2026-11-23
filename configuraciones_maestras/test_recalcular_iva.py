"""
Tests del comando ``recalcular_iva_facturas``.

El IVA de una factura se **extrae** de su total (los precios lo incluyen).
El comando corrige las facturas emitidas con el cálculo viejo (total x 0,10)
sin tocar el total ni el saldo: solo vuelve a separar neto e IVA.
"""

from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from clientes_pedidos.models import Cliente, ItemPedido, Pedido
from seguridad_usuarios.models import Empleado

from .models import Empresa, Factura, PuntoExpedicion, Sucursal


class RecalcularIvaFacturasTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(nombre='SKPY', ruc='4040174-0')
        self.sucursal = Sucursal.objects.create(
            empresa=self.empresa, nombre='Matriz', activa=True)
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal, nombre='Punto Matriz',
            timbrado='16012519', establecimiento='001', punto_expedicion='001')
        self.cliente = Cliente.objects.create(nombre='Cliente', ruc='1234567-8')
        self.empleado = Empleado.objects.create(
            nombre='Vendedor', documento_identidad='1')
        self.pedido = Pedido.objects.create(cliente=self.cliente, tipo='venta')
        self._secuencia = 0

    # ------------------------------------------------------------------
    # Auxiliares
    # ------------------------------------------------------------------
    def _item(self, precio, tasa=10):
        return ItemPedido.objects.create(
            pedido=self.pedido,
            tipo_producto='repuesto',
            cantidad=1,
            precio_unitario=Decimal(precio),
            tasa_iva=tasa,
        )

    def _factura(self, total, iva, subtotal=None, pedido=...):
        self._secuencia += 1
        secuencia = self._secuencia
        total = Decimal(total)
        iva = Decimal(iva)
        if subtotal is None:
            subtotal = total - iva
        return Factura.objects.create(
            cliente=self.cliente,
            sucursal=self.sucursal,
            empleado=self.empleado,
            numero_factura=f'16012519-001-001-{secuencia:010d}',
            punto_expedicion=self.punto,
            timbrado='16012519',
            establecimiento='001',
            punto='001',
            secuencia=secuencia,
            pedido=self.pedido if pedido is ... else pedido,
            subtotal=Decimal(subtotal),
            iva=iva,
            total=total,
            saldo_pendiente=Decimal('0.00'),
            estado='COBRADA',
        )

    def _correr(self, *args):
        salida = StringIO()
        call_command('recalcular_iva_facturas', *args, stdout=salida)
        return salida.getvalue()

    # ------------------------------------------------------------------
    # Corrección del IVA
    # ------------------------------------------------------------------
    def test_corrige_el_iva_sobrestimado(self):
        self._item('110000.00')
        factura = self._factura(total='110000.00', iva='11000.00')

        self._correr()

        factura.refresh_from_db()
        self.assertEqual(factura.iva, Decimal('10000.00'))
        self.assertEqual(factura.subtotal, Decimal('100000.00'))

    def test_no_cambia_el_total_de_la_factura(self):
        self._item('110000.00')
        factura = self._factura(total='110000.00', iva='11000.00')

        self._correr()

        factura.refresh_from_db()
        self.assertEqual(factura.total, Decimal('110000.00'))
        self.assertEqual(factura.subtotal + factura.iva, factura.total)

    def test_el_iva_se_extrae_del_total_impreso_no_de_la_suma_de_items(self):
        # Caso real: los ítems suman 160.562,40 y la factura dice 160.562,00.
        self._item('160562.40')
        factura = self._factura(total='160562.00', iva='16056.20')

        self._correr()

        factura.refresh_from_db()
        self.assertEqual(factura.iva, Decimal('14596.55'))
        self.assertEqual(factura.subtotal, Decimal('145965.45'))
        self.assertEqual(factura.subtotal + factura.iva, Decimal('160562.00'))

    def test_liquida_la_mezcla_de_tasas(self):
        self._item('110000.00', tasa=10)
        self._item('105000.00', tasa=5)
        self._item('50000.00', tasa=0)
        factura = self._factura(total='265000.00', iva='26500.00')

        self._correr()

        factura.refresh_from_db()
        self.assertEqual(factura.iva, Decimal('15000.00'))
        self.assertEqual(factura.subtotal, Decimal('250000.00'))

    def test_actualiza_el_iva_del_pedido(self):
        self._item('110000.00')
        self.pedido.monto_total = Decimal('110000.00')
        self.pedido.iva = Decimal('11000.00')
        self.pedido.save(update_fields=['monto_total', 'iva'])
        self._factura(total='110000.00', iva='11000.00')

        self._correr()

        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.iva, Decimal('10000.00'))

    # ------------------------------------------------------------------
    # Modos y protecciones
    # ------------------------------------------------------------------
    def test_el_dry_run_no_escribe_nada(self):
        self._item('110000.00')
        factura = self._factura(total='110000.00', iva='11000.00')

        salida = self._correr('--dry-run')

        factura.refresh_from_db()
        self.assertEqual(factura.iva, Decimal('11000.00'))
        self.assertIn('se corregirían', salida)

    def test_es_idempotente(self):
        self._item('110000.00')
        self._factura(total='110000.00', iva='11000.00')

        self._correr()
        salida = self._correr()

        self.assertIn('0 factura(s) corregida(s)', salida)
        self.assertIn('Sin cambios: 1', salida)

    def test_omite_las_facturas_sin_pedido(self):
        factura = self._factura(total='110000.00', iva='11000.00', pedido=None)

        salida = self._correr()

        factura.refresh_from_db()
        self.assertEqual(factura.iva, Decimal('11000.00'))
        self.assertIn('no tiene pedido asociado', salida)

    def test_omite_una_factura_cuyo_pedido_no_tiene_items(self):
        factura = self._factura(total='110000.00', iva='11000.00')

        salida = self._correr()

        factura.refresh_from_db()
        self.assertEqual(factura.iva, Decimal('11000.00'))
        self.assertIn('no tiene ítems', salida)

    def test_omite_una_factura_sin_iva_registrado(self):
        self._item('110000.00')
        factura = self._factura(total='110000.00', iva='0.00')

        salida = self._correr()

        factura.refresh_from_db()
        self.assertEqual(factura.iva, Decimal('0.00'))
        self.assertIn('--incluir-sin-iva', salida)

    def test_puede_corregir_una_factura_sin_iva_si_se_pide(self):
        self._item('110000.00')
        factura = self._factura(total='110000.00', iva='0.00')

        self._correr('--incluir-sin-iva')

        factura.refresh_from_db()
        self.assertEqual(factura.iva, Decimal('10000.00'))

    def test_filtra_por_numero_de_factura(self):
        self._item('110000.00')
        elegida = self._factura(total='110000.00', iva='11000.00')
        otra = self._factura(total='110000.00', iva='11000.00')

        self._correr('--factura', elegida.numero_factura)

        elegida.refresh_from_db()
        otra.refresh_from_db()
        self.assertEqual(elegida.iva, Decimal('10000.00'))
        self.assertEqual(otra.iva, Decimal('11000.00'))

    def test_falla_si_el_numero_de_factura_no_existe(self):
        with self.assertRaises(CommandError):
            self._correr('--factura', '000-000-000-0000000000')

    def test_regenera_el_pdf_de_las_facturas_corregidas(self):
        self._item('110000.00')
        self._factura(total='110000.00', iva='11000.00')

        with mock.patch(
            'cobranzas.facturacion.generar_pdf_factura',
            return_value='facturas/factura.pdf',
        ) as generar:
            self._correr('--pdf')

        self.assertEqual(generar.call_count, 1)

    def test_no_regenera_el_pdf_sin_el_flag(self):
        self._item('110000.00')
        self._factura(total='110000.00', iva='11000.00')

        with mock.patch(
            'cobranzas.facturacion.generar_pdf_factura',
        ) as generar:
            self._correr()

        generar.assert_not_called()
