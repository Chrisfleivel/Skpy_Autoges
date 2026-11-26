"""
Tests del reporte de flujo de caja mensual (B2):
`reporte_flujo_caja_mensual` — monto cobrado y cantidad de pagos por
año y mes, filtrado por año.
"""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from cobranzas.models import Pago


class ReporteFlujoCajaMensualTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username='adminflujo',
            email='adminflujo@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)

    def test_flujo_mes_actual_muestra_totales(self):
        Pago.objects.create(tipo_pago='pedido', monto=Decimal('100.00'), metodo_pago='Efectivo')
        Pago.objects.create(tipo_pago='cotizacion', monto=Decimal('50.00'), metodo_pago='Transferencia')

        response = self.client.get(reverse('reporte_flujo_caja_mensual'))
        self.assertEqual(response.status_code, 200)
        ctx = response.context
        mes = timezone.now().month
        fila = next(m for m in ctx['meses'] if m['mes'] == mes)
        self.assertEqual(fila['total'], Decimal('150.00'))
        self.assertEqual(fila['cantidad'], 2)
        self.assertEqual(ctx['total_anual'], Decimal('150.00'))
        self.assertEqual(ctx['pagos_anuales'], 2)
        self.assertEqual(len(ctx['meses']), 12)

    def test_flujo_mes_sin_pagos_muestra_cero(self):
        response = self.client.get(reverse('reporte_flujo_caja_mensual'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_anual'], Decimal('0.00'))
        self.assertEqual(all(m['total'] == 0 for m in response.context['meses']), True)


class ReporteFlujoCajaMensualPdfTests(ReporteFlujoCajaMensualTests):
    """La exportación a PDF del flujo de caja responde con attachment."""

    def test_exportar_flujo_caja_mensual_pdf(self):
        response = self.client.get(reverse('exportar_reporte_flujo_caja_mensual_pdf'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn('filename="reporte_flujo_caja_mensual.pdf"', response['Content-Disposition'])
