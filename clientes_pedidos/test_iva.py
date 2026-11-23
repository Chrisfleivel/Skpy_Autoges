"""
Tests del IVA de los pedidos.

Los precios de los ítems incluyen IVA (norma paraguaya): el IVA se **extrae**
del total, no se suma. Para las gravadas al 10% es ``total / 11`` y para las
del 5% es ``total / 21``.

Antes ``calcular_iva()`` multiplicaba el total por 0,10, lo que sobrestimaba
el IVA y subestimaba el neto. Estos tests fijan el criterio correcto.
"""

from decimal import Decimal

from django.test import TestCase

from .models import Cliente, ItemPedido, Pedido


class CalcularIvaTests(TestCase):
    def setUp(self):
        self.cliente = Cliente.objects.create(nombre='Cliente', ruc='1234567-8')
        self.pedido = Pedido.objects.create(cliente=self.cliente, tipo='venta')

    def _item(self, precio, cantidad=1, tasa=10):
        return ItemPedido.objects.create(
            pedido=self.pedido,
            tipo_producto='repuesto',
            cantidad=cantidad,
            precio_unitario=Decimal(precio),
            tasa_iva=tasa,
        )

    # ------------------------------------------------------------------
    def test_el_iva_del_diez_por_ciento_es_el_total_dividido_once(self):
        self._item('110000.00')
        self.assertEqual(self.pedido.calcular_iva(), Decimal('10000.00'))

    def test_el_iva_del_cinco_por_ciento_es_el_total_dividido_veintiuno(self):
        self._item('105000.00', tasa=5)
        self.assertEqual(self.pedido.calcular_iva(), Decimal('5000.00'))

    def test_las_exentas_no_aportan_iva(self):
        self._item('50000.00', tasa=0)
        self.assertEqual(self.pedido.calcular_iva(), Decimal('0.00'))

    def test_el_iva_se_liquida_por_tasa_cuando_el_pedido_es_mixto(self):
        self._item('110000.00', tasa=10)
        self._item('105000.00', tasa=5)
        self._item('50000.00', tasa=0)
        self.assertEqual(self.pedido.calcular_iva(), Decimal('15000.00'))

    def test_la_tasa_por_defecto_es_diez(self):
        item = self._item('110000.00')
        self.assertEqual(item.tasa_iva, 10)
        self.assertEqual(self.pedido.calcular_iva(), Decimal('10000.00'))

    def test_el_iva_se_redondea_a_dos_decimales(self):
        self._item('100.00')
        self.assertEqual(self.pedido.calcular_iva(), Decimal('9.09'))

    def test_el_total_no_cambia_porque_los_precios_ya_incluyen_iva(self):
        self._item('110000.00')
        self.assertEqual(self.pedido.calcular_monto_total(), Decimal('110000.00'))
        self.assertEqual(
            self.pedido.calcular_monto_total() - self.pedido.calcular_iva(),
            Decimal('100000.00'),
        )

    def test_un_pedido_sin_items_no_tiene_iva(self):
        self.assertEqual(self.pedido.calcular_iva(), Decimal('0.00'))

    # ------------------------------------------------------------------
    # Desglose sobre un total arbitrario (lo usa recalcular_iva_facturas)
    # ------------------------------------------------------------------
    def test_el_desglose_suma_exactamente_el_total(self):
        self._item('110000.00')
        subtotal, iva = self.pedido.desglose_iva()
        self.assertEqual((subtotal, iva), (Decimal('100000.00'), Decimal('10000.00')))
        self.assertEqual(subtotal + iva, Decimal('110000.00'))

    def test_el_desglose_respeta_un_total_distinto_a_la_suma_de_items(self):
        # El total impreso en la factura manda: 99.999 no es divisible por 11.
        self._item('110000.00')
        subtotal, iva = self.pedido.desglose_iva(Decimal('99999.00'))
        self.assertEqual(iva, Decimal('9090.82'))
        self.assertEqual(subtotal + iva, Decimal('99999.00'))

    def test_el_desglose_mantiene_la_proporcion_de_las_tasas(self):
        self._item('110000.00', tasa=10)
        self._item('110000.00', tasa=5)
        subtotal, iva = self.pedido.desglose_iva(Decimal('110000.00'))
        # Mitad al 10% y mitad al 5%: 5000 + 2619,05.
        self.assertEqual(iva, Decimal('7619.05'))
        self.assertEqual(subtotal + iva, Decimal('110000.00'))

    def test_el_desglose_sin_items_devuelve_el_total_sin_iva(self):
        self.assertEqual(
            self.pedido.desglose_iva(Decimal('50000.00')),
            (Decimal('50000.00'), Decimal('0.00')),
        )
