"""Tests de la exportación a PDF del resumen de caja (A11)."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class ReporteCajaPdfTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username='admincajapdf',
            email='admincajapdf@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)

    def test_exportar_reporte_caja_pdf(self):
        response = self.client.get(reverse('exportar_reporte_caja_pdf'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn('filename="reporte_caja.pdf"', response['Content-Disposition'])
