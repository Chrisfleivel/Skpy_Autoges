"""
Tests de los reportes de inventario:

- `reporte_inventario_general` — stock físico por depósito, repuestos
  críticos y resumen de vehículos por estado.
- `reporte_repuestos` — código, nombre, stock físico, mínimo y nivel.
- `reporte_vehiculos` — filtros de estado, año y rango de fechas.
- `reporte_movimientos_stock` — entradas/salidas por depósito y periodo.
"""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventario.models import Deposito, MovimientoStock, Repuesto, StockRepuesto, Vehiculo

User = get_user_model()


class ReportesInventarioTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='admininv',
            email='admininv@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)

        self.deposito = Deposito.objects.create(
            nombre='Depósito de Pruebas', codigo='DEP-P', ubicacion='Asunción',
        )
        self.repo = Repuesto.objects.create(
            nombre='Filtro de Aceite',
            codigo_repuesto='FIL-ACEITE',
            costo_compra=Decimal('1000.00'),
            stock_minimo=5,
        )
        StockRepuesto.objects.create(
            repuesto=self.repo, deposito=self.deposito, cantidad=7, reservado=2,
        )
        self.vehiculo = Vehiculo.objects.create(
            nombre='Vehículo de Prueba',
            año=2023,
            codigo_chasis='1HGCM82633A001111',
            costo_compra=Decimal('1000000.00'),
        )

    def test_reporte_inventario_general(self):
        response = self.client.get(reverse('reporte_inventario_general'))
        self.assertEqual(response.status_code, 200)
        ctx = response.context
        self.assertEqual(ctx['total_fisico'], 7)
        self.assertEqual(ctx['depositos'][0].nombre, 'Depósito de Pruebas')
        self.assertEqual(ctx['depositos'][0].total_fisico, 7)
        self.assertEqual(ctx['vehiculos_por_estado'][0]['cantidad'], 1)

    def test_reporte_repuestos(self):
        response = self.client.get(reverse('reporte_repuestos'))
        self.assertEqual(response.status_code, 200)
        repuestos = list(response.context['repuestos'])
        self.assertEqual([r.codigo_repuesto for r in repuestos], ['FIL-ACEITE'])
        self.assertEqual(repuestos[0].stock_fisico, 7)
        self.assertEqual(repuestos[0].stock_minimo, 5)

    def test_reporte_vehiculos_muestra_el_vehiculo(self):
        response = self.client.get(reverse('reporte_vehiculos'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.vehiculo.codigo_chasis)
        self.assertContains(response, 'Vehículo de Prueba')

    def test_reporte_vehiculos_filtra_por_estado_y_anio(self):
        response = self.client.get(reverse('reporte_vehiculos'), {'estado': 'disponible', 'anio': '2023'})
        self.assertEqual(len(response.context['vehiculos']), 1)

        response = self.client.get(reverse('reporte_vehiculos'), {'estado': 'vendido'})
        self.assertEqual(len(response.context['vehiculos']), 0)

        response = self.client.get(reverse('reporte_vehiculos'), {'anio': '2022'})
        self.assertEqual(len(response.context['vehiculos']), 0)

    def test_reporte_movimientos_stock_muestra_entradas_y_salidas(self):
        MovimientoStock.objects.create(
            repuesto=self.repo,
            tipo=MovimientoStock.Tipo.ENTRADA,
            cantidad=5,
            deposito_destino=self.deposito,
        )
        MovimientoStock.objects.create(
            repuesto=self.repo,
            tipo=MovimientoStock.Tipo.SALIDA_VENTA,
            cantidad=3,
            deposito_origen=self.deposito,
        )

        response = self.client.get(reverse('reporte_movimientos_stock'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['entradas'], 5)
        self.assertEqual(response.context['salidas'], 3)
        self.assertEqual(response.context['movimientos'].count(), 2)

    def test_reporte_movimientos_stock_filtra_por_deposito(self):
        deposito_b = Deposito.objects.create(
            nombre='Depósito B', codigo='DEP-B', ubicacion='Ciudad del Este',
        )
        MovimientoStock.objects.create(
            repuesto=self.repo, tipo=MovimientoStock.Tipo.ENTRADA, cantidad=5,
            deposito_destino=deposito_b,
        )
        MovimientoStock.objects.create(
            repuesto=self.repo, tipo=MovimientoStock.Tipo.ENTRADA, cantidad=2,
            deposito_destino=self.deposito,
        )

        response = self.client.get(reverse('reporte_movimientos_stock'), {'deposito_id': deposito_b.pk})
        self.assertEqual(response.context['entradas'], 5)

        response = self.client.get(reverse('reporte_movimientos_stock'), {'deposito_id': self.deposito.pk})
        self.assertEqual(response.context['entradas'], 2)


class ReportesInventarioPdfTests(ReportesInventarioTests):
    """Las exportaciones a PDF responden con un attachment PDF."""

    def _pdf(self, url_name, archivo):
        response = self.client.get(reverse(url_name))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn(f'filename="{archivo}"', response['Content-Disposition'])

    def test_exportar_inventario_general_pdf(self):
        self._pdf('exportar_reporte_inventario_general_pdf', 'reporte_inventario_general.pdf')

    def test_exportar_repuestos_pdf(self):
        self._pdf('exportar_reporte_repuestos_pdf', 'reporte_repuestos.pdf')

    def test_exportar_vehiculos_pdf(self):
        self._pdf('exportar_reporte_vehiculos_pdf', 'reporte_vehiculos.pdf')

    def test_exportar_movimientos_stock_pdf(self):
        self._pdf('exportar_reporte_movimientos_stock_pdf', 'reporte_movimientos_stock.pdf')
