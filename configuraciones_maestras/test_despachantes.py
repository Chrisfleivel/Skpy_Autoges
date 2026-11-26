"""
Tests de la lista de despachantes: filtros, KPIs, enlace al detalle,
exportación CSV/PDF y comando de datos de prueba idempotente.
"""

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from configuraciones_maestras.models import Despachante

User = get_user_model()


class ListaDespachantesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='admindesp',
            email='admindesp@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)

        self.despachante_py = Despachante.objects.create(
            nombre_razon_social='Despachante Paraguay S.A.',
            pais_codigo='PY',
            ruc_o_brn='80011111-0',
            tipo_representacion='CUSTOMS_BROKER',
            sistema_gestion='VUI_SOFIA',
            es_activo=True,
        )
        self.despachante_kr = Despachante.objects.create(
            nombre_razon_social='Korea Partner Co.',
            pais_codigo='KR',
            ruc_o_brn='KR-123',
            tipo_representacion='IOR',
            sistema_gestion='UNI_PASS',
            es_activo=True,
        )
        self.despachante_ot = Despachante.objects.create(
            nombre_razon_social='Global Logistics Ltd.',
            pais_codigo='OT',
            ruc_o_brn='GL-001',
            tipo_representacion='IOR',
            sistema_gestion='OTRO',
            es_activo=False,
        )

    def test_filtros_y_kpis(self):
        response = self.client.get(reverse('lista_despachantes'))
        self.assertEqual(response.status_code, 200)
        ctx = response.context
        self.assertEqual(ctx['total_despachantes'], 3)
        self.assertEqual(ctx['total_activos'], 2)
        self.assertEqual(ctx['total_inactivos'], 1)
        self.assertEqual(ctx['total_py'], 1)
        self.assertEqual(ctx['total_kr'], 1)
        self.assertContains(response, reverse('detalle_despachante', args=[self.despachante_py.pk]))

        response = self.client.get(reverse('lista_despachantes'), {'nombre': 'Korea'})
        self.assertEqual([d.nombre_razon_social for d in response.context['despachantes']], ['Korea Partner Co.'])

        response = self.client.get(reverse('lista_despachantes'), {'pais': 'PY'})
        self.assertEqual([d.nombre_razon_social for d in response.context['despachantes']], ['Despachante Paraguay S.A.'])

        response = self.client.get(reverse('lista_despachantes'), {'estado': 'INACTIVO'})
        self.assertEqual([d.nombre_razon_social for d in response.context['despachantes']], ['Global Logistics Ltd.'])

    def test_exportar_despachantes_csv(self):
        response = self.client.get(reverse('exportar_despachantes_csv'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('text/csv'))
        self.assertIn('filename="despachantes.csv"', response['Content-Disposition'])
        contenido = response.content.decode('utf-8-sig')
        self.assertIn('Despachante Paraguay S.A.', contenido)
        self.assertIn('RUC/BRN', contenido)

    def test_exportar_despachantes_pdf(self):
        response = self.client.get(reverse('exportar_despachantes_pdf'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn('filename="reporte_despachantes.pdf"', response['Content-Disposition'])

    def test_comando_datos_prueba_es_idempotente(self):
        call_command('crear_despachantes_prueba', verbosity=0)
        primera = Despachante.objects.count()
        call_command('crear_despachantes_prueba', verbosity=0)
        self.assertEqual(Despachante.objects.count(), primera)
        self.assertTrue(Despachante.objects.filter(nombre_razon_social='Despachante Test Paraguay').exists())
        self.assertTrue(Despachante.objects.filter(nombre_razon_social='Despachante Test Corea').exists())
        self.assertTrue(Despachante.objects.filter(nombre_razon_social='Aduanas del Sur S.R.L.').exists())
        self.assertTrue(Despachante.objects.filter(nombre_razon_social='Global Logistics Ltd.').exists())
