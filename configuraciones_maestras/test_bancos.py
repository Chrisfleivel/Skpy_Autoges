"""
Tests de la lista, filtros, detalle, informes y CRUD de bancos.
"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from configuraciones_maestras.models import Banco, Moneda, OrdenPagoExterior

User = get_user_model()


class BancosTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='adminbancos',
            email='adminbancos@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)

        self.banco_py = Banco.objects.create(
            codigo='BCP', nombre='Banco Central del Paraguay',
            pais_codigo='PY', direccion='Asunción', swift='BCPYPYPA', activo=True,
        )
        self.banco_kr = Banco.objects.create(
            codigo='KB', nombre='Kookmin Bank',
            pais_codigo='KR', direccion='Seúl', swift='CZNBKRSE', activo=True,
        )
        self.banco_inactivo = Banco.objects.create(
            codigo='OLD', nombre='Banco Antiguo',
            pais_codigo='US', swift='OLDUS33', activo=False,
        )

        self.moneda, _ = Moneda.objects.get_or_create(
            codigo='USD', defaults={'nombre': 'Dólar Estadounidense'},
        )
        self.orden = OrdenPagoExterior.objects.create(
            tipo_documento_remitente='RUC',
            numero_documento_remitente='80000001-0',
            remitente_nombre='Empresa Test',
            moneda=self.moneda,
            fecha_operacion='2026-01-15',
            ordenante='Empresa Test',
            beneficiario='Proveedor Corea',
            banco_corresponsal=self.banco_py,
            banco_beneficiario=self.banco_kr,
            importe_orden=1000,
        )

    def test_filtro_texto(self):
        response = self.client.get(reverse('lista_bancos'), {'q': 'Kookmin'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([b.pk for b in response.context['bancos']], [self.banco_kr.pk])
        self.assertEqual(response.context['total_bancos'], 1)
        self.assertEqual(response.context['q'], 'Kookmin')

        response = self.client.get(reverse('lista_bancos'), {'q': 'CZNBKRSE'})
        self.assertEqual([b.pk for b in response.context['bancos']], [self.banco_kr.pk])

    def test_filtro_pais_y_estado(self):
        response = self.client.get(reverse('lista_bancos'), {'pais': 'PY'})
        self.assertEqual([b.pk for b in response.context['bancos']], [self.banco_py.pk])

        response = self.client.get(reverse('lista_bancos'), {'estado': 'INACTIVO'})
        self.assertEqual([b.pk for b in response.context['bancos']], [self.banco_inactivo.pk])
        self.assertEqual(response.context['total_inactivos'], 1)

        response = self.client.get(reverse('lista_bancos'), {'estado': 'ACTIVO'})
        self.assertEqual(response.context['total_activos'], 2)

    def test_lista_muestra_detalle_y_acciones(self):
        response = self.client.get(reverse('lista_bancos'))
        self.assertContains(response, 'rounded-circle')
        self.assertContains(response, 'h3 fw-bold')
        self.assertContains(response, reverse('detalle_banco', args=[self.banco_py.pk]))
        self.assertContains(response, reverse('editar_banco', args=[self.banco_py.pk]))
        self.assertContains(response, reverse('eliminar_banco', args=[self.banco_py.pk]))
        self.assertContains(response, reverse('exportar_bancos_csv'))
        self.assertContains(response, reverse('exportar_bancos_pdf'))

    def test_detalle_banco_con_ordenes(self):
        response = self.client.get(reverse('detalle_banco', args=[self.banco_py.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_corresponsal'], 1)
        self.assertEqual(response.context['total_beneficiario'], 0)
        self.assertContains(response, 'Proveedor Corea')
        self.assertContains(response, 'Paraguay')

        response = self.client.get(reverse('detalle_banco', args=[self.banco_kr.pk]))
        self.assertEqual(response.context['total_beneficiario'], 1)

    def test_exportaciones(self):
        response = self.client.get(reverse('exportar_bancos_csv'), {'estado': 'ACTIVO'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('text/csv'))
        self.assertIn('filename="bancos.csv"', response['Content-Disposition'])
        contenido = response.content.decode('utf-8-sig')
        self.assertIn('Kookmin Bank', contenido)
        self.assertNotIn('Banco Antiguo', contenido)

        response = self.client.get(reverse('exportar_bancos_pdf'), {'pais': 'KR'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn('filename="reporte_bancos.pdf"', response['Content-Disposition'])

    def test_editar_banco(self):
        response = self.client.post(
            reverse('editar_banco', args=[self.banco_py.pk]),
            {
                'codigo': 'BCP',
                'nombre': 'Banco Central Actualizado',
                'pais_codigo': 'PY',
                'direccion': 'Asunción',
                'swift': 'BCPYPYPA',
                'activo': 'on',
            },
        )
        self.assertRedirects(response, reverse('detalle_banco', args=[self.banco_py.pk]))
        self.banco_py.refresh_from_db()
        self.assertEqual(self.banco_py.nombre, 'Banco Central Actualizado')

    def test_eliminar_banco(self):
        response = self.client.post(reverse('eliminar_banco', args=[self.banco_inactivo.pk]))
        self.assertRedirects(response, reverse('lista_bancos'))
        self.assertFalse(Banco.objects.filter(pk=self.banco_inactivo.pk).exists())
