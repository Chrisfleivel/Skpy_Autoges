"""
Tests de los filtros de sucursales, puntos de expedición y cajas (incluida
la vista global), con totales calculados sobre el resultado filtrado.
"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from configuraciones_maestras.models import Empresa, PuntoExpedicion, Sucursal
from configuraciones_maestras.test_utils_csv import afirmar_csv_excel
from cobranzas.models import Caja

User = get_user_model()


class FiltrosMaestrosTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='adminfiltros',
            email='adminfiltros@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)

        self.empresa = Empresa.objects.create(nombre='Empresa Filtros', ruc='80000001-0')
        self.sucursal_activa = Sucursal.objects.create(
            empresa=self.empresa, nombre='Sucursal Centro', activa=True,
            direccion='Asunción', telefono='021-111', email='centro@test.com',
        )
        self.sucursal_inactiva = Sucursal.objects.create(
            empresa=self.empresa, nombre='Sucursal Norte', activa=False,
        )

        self.punto_activo = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal_activa, nombre='Punto Principal',
            timbrado='001', establecimiento='001', punto_expedicion='001', activo=True,
        )
        self.punto_inactivo = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal_inactiva, nombre='Punto Antiguo',
            timbrado='002', establecimiento='001', punto_expedicion='002', activo=False,
        )

        self.caja_abierta = Caja.objects.create(
            sucursal=self.sucursal_activa, nombre='Caja Principal',
            tipo='EFECTIVO', estado='abierta', observaciones='Caja del local central',
        )
        self.caja_cerrada = Caja.objects.create(
            sucursal=self.sucursal_activa, nombre='Caja Secundaria',
            tipo='BANCO', estado='cerrada',
        )

    def test_filtro_sucursales(self):
        response = self.client.get(reverse('lista_sucursales'), {'q': 'Centro'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([s.pk for s in response.context['sucursales']], [self.sucursal_activa.pk])
        self.assertEqual(response.context['total_sucursales'], 1)
        self.assertEqual(response.context['total_activas'], 1)
        self.assertEqual(response.context['q'], 'Centro')
        self.assertContains(response, reverse('detalle_sucursal', args=[self.sucursal_activa.pk]))

        response = self.client.get(reverse('lista_sucursales'), {'estado': 'INACTIVO'})
        self.assertEqual([s.pk for s in response.context['sucursales']], [self.sucursal_inactiva.pk])
        self.assertEqual(response.context['total_inactivas'], 1)

    def test_filtro_puntos_expedicion(self):
        response = self.client.get(reverse('lista_puntos_expedicion'), {'q': 'Antiguo'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([p.pk for p in response.context['puntos']], [self.punto_inactivo.pk])
        self.assertEqual(response.context['total_puntos'], 1)
        self.assertContains(response, reverse('detalle_punto_expedicion', args=[self.punto_inactivo.pk]))

        response = self.client.get(reverse('lista_puntos_expedicion'), {'estado': 'ACTIVO'})
        self.assertEqual([p.pk for p in response.context['puntos']], [self.punto_activo.pk])
        self.assertEqual(response.context['total_activos'], 1)

        response = self.client.get(reverse('lista_puntos_expedicion'), {'q': '001'})
        self.assertEqual(
            set(p.pk for p in response.context['puntos']),
            {self.punto_activo.pk, self.punto_inactivo.pk},
        )

    def test_filtro_cajas_por_sucursal(self):
        url = reverse('lista_cajas', args=[self.sucursal_activa.pk])
        response = self.client.get(url, {'q': 'Principal'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([c.pk for c in response.context['cajas']], [self.caja_abierta.pk])
        self.assertEqual(response.context['total_cajas'], 1)
        self.assertContains(response, reverse('detalle_caja', args=[self.sucursal_activa.pk, self.caja_abierta.pk]))

        response = self.client.get(url, {'estado': 'CERRADA'})
        self.assertEqual([c.pk for c in response.context['cajas']], [self.caja_cerrada.pk])
        self.assertEqual(response.context['total_cerradas'], 1)

    def test_filtro_todas_las_cajas(self):
        response = self.client.get(reverse('todas_las_cajas'), {'estado': 'ABIERTA'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([c.pk for c in response.context['cajas']], [self.caja_abierta.pk])
        self.assertEqual(response.context['total_abiertas'], 1)
        self.assertContains(response, reverse('detalle_caja', args=[self.sucursal_activa.pk, self.caja_abierta.pk]))

        response = self.client.get(reverse('todas_las_cajas'), {'q': 'Secundaria'})
        self.assertEqual([c.pk for c in response.context['cajas']], [self.caja_cerrada.pk])

    def test_detalle_punto_expedicion(self):
        response = self.client.get(reverse('detalle_punto_expedicion', args=[self.punto_activo.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Punto Principal')
        self.assertContains(response, '001-001-001')
        self.assertContains(response, 'Facturas emitidas')


class ReportesMaestrosTests(FiltrosMaestrosTests):
    """Informes CSV/PDF de sucursales, puntos de expedición y cajas."""

    def test_reportes_csv_y_pdf(self):
        casos = [
            ('exportar_sucursales_csv', [], 'text/csv', 'sucursales.csv'),
            ('exportar_sucursales_pdf', [], 'application/pdf', 'reporte_sucursales.pdf'),
            ('exportar_puntos_expedicion_csv', [], 'text/csv', 'puntos_expedicion.csv'),
            ('exportar_puntos_expedicion_pdf', [], 'application/pdf', 'reporte_puntos_expedicion.pdf'),
            ('exportar_cajas_csv', [self.sucursal_activa.pk], 'text/csv', 'cajas.csv'),
            ('exportar_cajas_pdf', [self.sucursal_activa.pk], 'application/pdf', 'reporte_cajas.pdf'),
            ('exportar_todas_las_cajas_csv', [], 'text/csv', 'todas_las_cajas.csv'),
            ('exportar_todas_las_cajas_pdf', [], 'application/pdf', 'reporte_todas_las_cajas.pdf'),
        ]
        documentos_csv = {
            'exportar_sucursales_csv': 'Sucursales',
            'exportar_puntos_expedicion_csv': 'Puntos de expedición',
            'exportar_cajas_csv': 'Cajas',
            'exportar_todas_las_cajas_csv': 'Todas las cajas',
        }
        for nombre, args, content_type, archivo in casos:
            with self.subTest(vista=nombre):
                response = self.client.get(reverse(nombre, args=args))
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response['Content-Type'].startswith(content_type))
                self.assertIn(f'filename="{archivo}"', response['Content-Disposition'])
                if content_type == 'text/csv':
                    afirmar_csv_excel(
                        self, response, archivo, documento=documentos_csv[nombre])

    def test_informes_respetan_los_filtros(self):
        response = self.client.get(reverse('exportar_sucursales_csv'), {'estado': 'INACTIVO'})
        contenido = response.content.decode('utf-8-sig')
        self.assertIn('Sucursal Norte', contenido)
        self.assertNotIn('Sucursal Centro', contenido)

        response = self.client.get(
            reverse('exportar_cajas_csv', args=[self.sucursal_activa.pk]), {'estado': 'CERRADA'})
        contenido = response.content.decode('utf-8-sig')
        self.assertIn('Caja Secundaria', contenido)
        self.assertNotIn('Caja Principal', contenido)

    def test_lista_cajas_estetica_y_botones(self):
        response = self.client.get(reverse('lista_cajas', args=[self.sucursal_activa.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'rounded-circle')
        self.assertContains(response, reverse('exportar_cajas_pdf', args=[self.sucursal_activa.pk]))
        self.assertContains(response, reverse('exportar_cajas_csv', args=[self.sucursal_activa.pk]))
        self.assertContains(response, 'h3 fw-bold')


class SelectorCajasTests(FiltrosMaestrosTests):
    """Acceso a cajas por sucursal desde el selector y desde la vista global."""

    def test_selector_cajas(self):
        response = self.client.get(reverse('selector_cajas'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Sucursal Centro')
        self.assertNotContains(response, 'Sucursal Norte')
        self.assertContains(response, reverse('lista_cajas', args=[self.sucursal_activa.pk]))

    def test_menu_y_lista_global_llevan_al_detalle_por_sucursal(self):
        global_cajas = self.client.get(reverse('todas_las_cajas'))
        self.assertContains(
            global_cajas,
            reverse('lista_cajas', args=[self.sucursal_activa.pk]),
        )
        # El acceso a cajas por sucursal está en la ficha de empresa, no en el menú.
        lista_empresas = self.client.get(reverse('lista_empresas'))
        self.assertContains(lista_empresas, reverse('selector_cajas'))

    def test_estetica_lista_global(self):
        """La vista global usa el mismo patrón visual que lista_clientes.html."""
        response = self.client.get(reverse('todas_las_cajas'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'rounded-circle')
        self.assertContains(response, 'h3 fw-bold')
        self.assertContains(response, 'table-hover')
        self.assertContains(response, 'bg-opacity-10')
        self.assertContains(response, 'bi-eye')
        self.assertContains(response, 'bi-trash')
        self.assertContains(response, 'btn-outline-danger btn-sm')
        self.assertContains(response, reverse('exportar_todas_las_cajas_csv'))
        self.assertContains(response, reverse('exportar_todas_las_cajas_pdf'))
        self.assertContains(response, reverse('selector_cajas'))
