"""
Tests del comando ``sincronizar_stock_espejo`` y de la carga de repuestos
por los servicios del inventario.

El espejo (``Repuesto.stock_actual``/``stock_reservado``) debe coincidir con
el físico de ``StockRepuesto``; el comando lo recupera cuando hay desincronización.
"""

from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.db.models import Sum
from django.test import TestCase

from inventario.models import MovimientoStock, Repuesto, StockRepuesto
from inventario.services import deposito_principal, sumatoria_stock


class SincronizarStockEspejoTests(TestCase):
    def setUp(self):
        self.deposito = deposito_principal()
        self.repuesto = Repuesto.objects.create(
            nombre='Bomba Central de Freno',
            codigo_repuesto='58510-4H000',
            costo_compra=Decimal('10000.00'),
        )

    def test_la_suma_del_espejo_devuelve_fisico_y_reservado(self):
        StockRepuesto.objects.create(
            repuesto=self.repuesto, deposito=self.deposito,
            cantidad=10, reservado=3)
        self.assertEqual(sumatoria_stock(self.repuesto), (10, 3))

    def test_el_comando_reconstruye_el_espejo_desincronizado(self):
        StockRepuesto.objects.create(
            repuesto=self.repuesto, deposito=self.deposito,
            cantidad=10, reservado=3)
        # Simulamos una escritura que salteó los servicios.
        Repuesto.objects.filter(pk=self.repuesto.pk).update(
            stock_actual=999, stock_reservado=77)

        call_command('sincronizar_stock_espejo', stdout=StringIO())

        self.repuesto.refresh_from_db()
        self.assertEqual(
            (self.repuesto.stock_actual, self.repuesto.stock_reservado), (10, 3))

    def test_el_comando_dry_run_no_escribe(self):
        StockRepuesto.objects.create(
            repuesto=self.repuesto, deposito=self.deposito,
            cantidad=10, reservado=3)
        Repuesto.objects.filter(pk=self.repuesto.pk).update(
            stock_actual=999, stock_reservado=77)

        call_command('sincronizar_stock_espejo', dry_run=True, stdout=StringIO())

        self.repuesto.refresh_from_db()
        self.assertEqual(
            (self.repuesto.stock_actual, self.repuesto.stock_reservado), (999, 77))

    def test_el_comando_es_idempotente_cuando_el_espejo_es_correcto(self):
        StockRepuesto.objects.create(
            repuesto=self.repuesto, deposito=self.deposito,
            cantidad=10, reservado=3)
        Repuesto.objects.filter(pk=self.repuesto.pk).update(
            stock_actual=10, stock_reservado=3)

        call_command('sincronizar_stock_espejo', stdout=StringIO())

        self.repuesto.refresh_from_db()
        self.assertEqual(
            (self.repuesto.stock_actual, self.repuesto.stock_reservado), (10, 3))


class CargarRepuestosViaServiciosTests(TestCase):
    def test_el_stock_entra_por_los_servicios_y_el_espejo_queda_sincronizado(self):
        call_command('cargar_repuestos', verbosity=0)

        repuesto = Repuesto.objects.get(codigo_repuesto='26320-2F000')
        physical = StockRepuesto.objects.filter(repuesto=repuesto).aggregate(
            t=Sum('cantidad'))['t'] or 0
        self.assertEqual(repuesto.stock_actual, physical)
        self.assertGreaterEqual(repuesto.stock_actual, 10)
        self.assertTrue(
            MovimientoStock.objects.filter(
                repuesto=repuesto,
                tipo=MovimientoStock.Tipo.ENTRADA_COMPRA).exists()
        )
