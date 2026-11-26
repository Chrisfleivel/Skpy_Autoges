"""Tests de los reportes de ventas: por vendedor y por sucursal."""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from configuraciones_maestras.models import Sucursal
from inventario.models import Repuesto
from seguridad_usuarios.models import Empleado
from ventas.models import Venta, VentaItem

User = get_user_model()


class ReportesVentasTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='adminvent',
            email='adminvent@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)
        self.sucursal = Sucursal.objects.create(nombre='Sucursal A')
        self.empleado = Empleado.objects.create(nombre='Vendedor Uno', apellidos='Pérez')
        self.venta = Venta.objects.create(
            numero='001',
            sucursal=self.sucursal,
            empleado=self.empleado,
            total=Decimal('1000.00'),
            monto_pagado=Decimal('300.00'),
        )

    def test_reporte_ventas_por_vendedor(self):
        response = self.client.get(reverse('reporte_ventas_por_vendedor'))
        self.assertEqual(response.status_code, 200)
        rows = response.context['ventas_por_vendedor']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['empleado__nombre'], 'Vendedor Uno')
        self.assertEqual(rows[0]['cantidad'], 1)
        self.assertEqual(rows[0]['total'], Decimal('1000.00'))
        self.assertEqual(response.context['total_general'], Decimal('1000.00'))
        self.assertContains(response, 'Vendedor Uno')

    def test_reporte_ventas_por_vendedor_filtra_por_periodo(self):
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        response = self.client.get(reverse('reporte_ventas_por_vendedor'), {'fecha_hasta': yesterday})
        self.assertEqual(len(response.context['ventas_por_vendedor']), 0)

    def test_reporte_ventas_por_sucursal(self):
        response = self.client.get(reverse('reporte_ventas_por_sucursal'))
        self.assertEqual(response.status_code, 200)
        rows = response.context['ventas_por_sucursal']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['sucursal__nombre'], 'Sucursal A')
        self.assertEqual(rows[0]['cantidad'], 1)
        self.assertContains(response, 'Sucursal A')


class ReporteMargenTests(TestCase):
    """Reporte de margen de ganancia por vendedor y sucursal (B1)."""

    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username='adminmargen',
            email='adminmargen@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)
        self.sucursal = Sucursal.objects.create(nombre='Sucursal A')
        self.empleado = Empleado.objects.create(nombre='Vendedor')
        self.repuesto = Repuesto.objects.create(
            nombre='Filtro', codigo_repuesto='FIL-MAR-1', costo_compra=Decimal('1000.00'),
            costo_unitario=Decimal('1000.00'),
        )
        self.venta = Venta.objects.create(
            numero='001',
            sucursal=self.sucursal,
            empleado=self.empleado,
            total=Decimal('5000.00'),
            monto_pagado=Decimal('500.00'),
        )
        VentaItem.objects.create(venta=self.venta, repuesto=self.repuesto, cantidad=2)

    def test_reporte_margen_por_vendedor(self):
        response = self.client.get(reverse('reporte_margen_por_vendedor'))
        self.assertEqual(response.status_code, 200)
        detalle = response.context['detalle']
        self.assertEqual(len(detalle), 1)
        self.assertEqual(detalle[0]['nombre'], 'Vendedor')
        self.assertEqual(detalle[0]['cantidad'], 1)
        self.assertEqual(detalle[0]['total'], Decimal('5000.00'))
        self.assertEqual(detalle[0]['costo'], Decimal('2000.00'))
        self.assertEqual(detalle[0]['margen'], Decimal('3000.00'))

    def test_reporte_margen_por_sucursal(self):
        response = self.client.get(reverse('reporte_margen_por_sucursal'))
        self.assertEqual(response.status_code, 200)
        detalle = response.context['detalle']
        self.assertEqual(len(detalle), 1)
        self.assertEqual(detalle[0]['nombre'], 'Sucursal A')
        self.assertEqual(detalle[0]['margen'], Decimal('3000.00'))

    def test_reporte_margen_vacio_en_el_periodo(self):
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        response = self.client.get(reverse('reporte_margen_por_vendedor'), {'fecha_hasta': yesterday})
        self.assertEqual(response.context['detalle'], [])


class ReportesVentasPdfTests(ReporteMargenTests):
    """Las exportaciones a PDF responden con un attachment PDF."""

    def _pdf(self, url_name, archivo):
        response = self.client.get(reverse(url_name))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn(f'filename="{archivo}"', response['Content-Disposition'])

    def test_exportar_ventas_por_vendedor_pdf(self):
        self._pdf('exportar_reporte_ventas_por_vendedor_pdf', 'reporte_ventas_por_vendedor.pdf')

    def test_exportar_ventas_por_sucursal_pdf(self):
        self._pdf('exportar_reporte_ventas_por_sucursal_pdf', 'reporte_ventas_por_sucursal.pdf')

    def test_exportar_margen_por_vendedor_pdf(self):
        self._pdf('exportar_reporte_margen_por_vendedor_pdf', 'reporte_margen_por_vendedor.pdf')

    def test_exportar_margen_por_sucursal_pdf(self):
        self._pdf('exportar_reporte_margen_por_sucursal_pdf', 'reporte_margen_por_sucursal.pdf')
