"""
Tests de la lista de agentes de transporte: filtros, KPIs, enlace al detalle,
exportación CSV/PDF y comando de datos de prueba idempotente.
"""

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from configuraciones_maestras.models import AgenteTransporte

User = get_user_model()


class ListaAgentesTransporteTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='adminagentes',
            email='adminagentes@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)

        self.agente_kr = AgenteTransporte.objects.create(
            nombre='Agente Corea Marítimo',
            razon_social='Agente Corea Marítimo S.A.',
            ruc='KR-100',
            pais_operacion='KR',
            tipo_servicio='MARITIMO',
            tipo_carga_especialidad='VEHICULOS',
            contacto='Kim Park',
            estado=True,
        )
        self.agente_py = AgenteTransporte.objects.create(
            nombre='Agente Paraguay Terrestre',
            razon_social='Agente Paraguay Terrestre S.R.L.',
            ruc='80011111-0',
            pais_operacion='PY',
            tipo_servicio='TERRESTRE',
            tipo_carga_especialidad='REPUESTOS',
            contacto='Carlos Duarte',
            estado=True,
        )
        self.agente_inactivo = AgenteTransporte.objects.create(
            nombre='Agente Aéreo Inactivo',
            pais_operacion='OT',
            tipo_servicio='AEREO',
            estado=False,
        )

    def test_filtros_y_kpis(self):
        response = self.client.get(reverse('lista_agentes_transporte'))
        self.assertEqual(response.status_code, 200)
        ctx = response.context
        self.assertEqual(ctx['total_agentes'], 3)
        self.assertEqual(ctx['total_activos'], 2)
        self.assertEqual(ctx['total_inactivos'], 1)
        self.assertEqual(ctx['total_kr'], 1)
        self.assertEqual(ctx['total_py'], 1)
        self.assertContains(response, reverse('detalle_agente_transporte', args=[self.agente_kr.pk]))

        response = self.client.get(reverse('lista_agentes_transporte'), {'nombre': 'Corea'})
        self.assertEqual([a.nombre for a in response.context['agentes']], ['Agente Corea Marítimo'])

        response = self.client.get(reverse('lista_agentes_transporte'), {'pais': 'PY'})
        self.assertEqual([a.nombre for a in response.context['agentes']], ['Agente Paraguay Terrestre'])

        response = self.client.get(reverse('lista_agentes_transporte'), {'tipo_servicio': 'AEREO'})
        self.assertEqual([a.nombre for a in response.context['agentes']], ['Agente Aéreo Inactivo'])

        response = self.client.get(reverse('lista_agentes_transporte'), {'estado': 'INACTIVO'})
        self.assertEqual([a.nombre for a in response.context['agentes']], ['Agente Aéreo Inactivo'])

    def test_exportar_agentes_transporte_csv(self):
        response = self.client.get(reverse('exportar_agentes_transporte_csv'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('text/csv'))
        self.assertIn('filename="agentes_transporte.csv"', response['Content-Disposition'])
        contenido = response.content.decode('utf-8-sig')
        self.assertIn('Agente Corea Marítimo', contenido)
        self.assertIn('Tipo Servicio', contenido)

    def test_exportar_agentes_transporte_pdf(self):
        response = self.client.get(reverse('exportar_agentes_transporte_pdf'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn('filename="reporte_agentes_transporte.pdf"', response['Content-Disposition'])

    def test_comando_datos_prueba_es_idempotente(self):
        call_command('crear_agentes_transporte_prueba', verbosity=0)
        primera = AgenteTransporte.objects.count()
        call_command('crear_agentes_transporte_prueba', verbosity=0)
        self.assertEqual(AgenteTransporte.objects.count(), primera)
        self.assertTrue(AgenteTransporte.objects.filter(nombre='Ocean Link Korea Co.').exists())
        self.assertTrue(AgenteTransporte.objects.filter(nombre='Transportes del Sur S.A.').exists())
        self.assertTrue(AgenteTransporte.objects.filter(nombre='Andes Global Freight').exists())
