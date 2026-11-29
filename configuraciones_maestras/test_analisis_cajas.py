from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import resolve, reverse

from configuraciones_maestras.models import Sucursal
from seguridad_usuarios.models import Permiso, Rol


class AnalisisCajasTests(TestCase):
    """Hub `/configuraciones_maestras/cajas/analisis/` y sus accesos."""

    URL_HUB = '/configuraciones_maestras/cajas/analisis/'
    URL_LISTA_GLOBAL = '/configuraciones_maestras/cajas/'

    def setUp(self):
        self.User = get_user_model()
        self.admin = self.User.objects.create_superuser(
            username='admin-analisis-cajas', password='x',
            email='admin-analisis-cajas@example.com',
        )
        self.sucursal = Sucursal.objects.create(nombre='Sucursal Análisis', direccion='Calle 1')
        self.usuario = self.User.objects.create_user(username='analista-cajas', password='x')
        self.rol = Rol.objects.create(nombre='Analista de Cajas')
        self.usuario.perfil.roles.add(self.rol)

    def _dar_permisos(self, *codenames):
        for codename in codenames:
            permiso, _ = Permiso.objects.get_or_create(codename=codename, defaults={'nombre': codename})
            self.rol.permisos.add(permiso)

    def test_permiso_nuevo_se_carga_con_cargar_permisos(self):
        call_command('cargar_permisos', verbosity=0)

        self.assertTrue(Permiso.objects.filter(codename='configuraciones_maestras.analisis_cajas').exists())

    def test_url_no_colisiona_con_lista_de_cajas(self):
        self.assertEqual(resolve(self.URL_HUB).url_name, 'analisis_cajas')

    def test_sin_permiso_no_ve_boton_y_no_puede_entrar_al_hub(self):
        self._dar_permisos('configuraciones_maestras.lista_cajas')
        self.client.force_login(self.usuario)

        global_response = self.client.get(self.URL_LISTA_GLOBAL)
        lista_response = self.client.get(reverse('lista_cajas', args=[self.sucursal.pk]))
        hub = self.client.get(self.URL_HUB)

        self.assertEqual(global_response.status_code, 200)
        self.assertEqual(lista_response.status_code, 200)
        self.assertNotContains(global_response, 'Análisis de Cajas')
        self.assertNotContains(lista_response, 'Análisis de Cajas')
        self.assertEqual(hub.status_code, 302)

    def test_con_permiso_ve_boton_en_ambas_listas_y_entra_al_hub(self):
        self._dar_permisos('configuraciones_maestras.lista_cajas', 'configuraciones_maestras.analisis_cajas')
        self.client.force_login(self.usuario)

        global_response = self.client.get(self.URL_LISTA_GLOBAL)
        lista_response = self.client.get(reverse('lista_cajas', args=[self.sucursal.pk]))
        hub = self.client.get(self.URL_HUB)

        self.assertContains(global_response, 'Análisis de Cajas')
        self.assertContains(lista_response, 'Análisis de Cajas')
        self.assertEqual(hub.status_code, 200)

    def test_hub_no_escala_permisos_a_resumenes_ni_cajas(self):
        self._dar_permisos('configuraciones_maestras.analisis_cajas')
        self.client.force_login(self.usuario)

        hub = self.client.get(self.URL_HUB)

        self.assertEqual(hub.status_code, 200)
        self.assertEqual(hub.context['resumenes'], [])
        self.assertEqual(hub.context['accesos'], [])
        self.assertContains(hub, 'Sin secciones disponibles')

    def test_con_permisos_de_reportes_y_cajas_ve_todas_las_tarjetas(self):
        self._dar_permisos(
            'configuraciones_maestras.analisis_cajas',
            'configuraciones_maestras.lista_cajas',
            'cobranzas.panel_caja',
        )
        self.client.force_login(self.usuario)

        hub = self.client.get(self.URL_HUB)

        self.assertEqual(hub.status_code, 200)
        self.assertEqual(len(hub.context['resumenes']), 8)
        self.assertEqual(len(hub.context['accesos']), 1)
        for url_name in (
            'reporte_caja',
            'exportar_reporte_caja_pdf',
            'exportar_reporte_caja_csv',
            'reporte_flujo_caja_mensual',
            'exportar_reporte_flujo_caja_mensual_pdf',
            'reporte_comparativo',
            'reporte_comparativo_pdf',
            'reporte_comparativo_excel',
            'selector_cajas',
        ):
            self.assertContains(hub, reverse(url_name))

    def test_superusuario_ve_todas_las_tarjetas(self):
        self.client.force_login(self.admin)

        hub = self.client.get(self.URL_HUB)

        self.assertEqual(hub.status_code, 200)
        self.assertEqual(len(hub.context['resumenes']), 8)
        self.assertEqual(len(hub.context['accesos']), 1)

    def test_detalle_caja_muestra_botones_de_resumen_y_analisis(self):
        from cobranzas.models import Caja

        caja = Caja.objects.create(sucursal=self.sucursal, nombre='Caja Análisis', estado='cerrada')
        self._dar_permisos(
            'configuraciones_maestras.detalles_caja',
            'cobranzas.panel_caja',
        )
        self.client.force_login(self.usuario)

        detalle = self.client.get(reverse('detalle_caja', args=[self.sucursal.pk, caja.pk]))

        self.assertEqual(detalle.status_code, 200)
        self.assertContains(detalle, f"{reverse('reporte_caja')}?caja={caja.pk}")
        self.assertContains(detalle, f"{reverse('exportar_reporte_caja_pdf')}?caja={caja.pk}")
        self.assertContains(detalle, reverse('analisis_movimientos_caja', args=[caja.pk]))

    def test_detalle_caja_oculta_botones_sin_permisos_de_reporte(self):
        from cobranzas.models import Caja

        caja = Caja.objects.create(sucursal=self.sucursal, nombre='Caja Sin Reportes', estado='cerrada')
        self._dar_permisos('configuraciones_maestras.detalles_caja')
        self.client.force_login(self.usuario)

        detalle = self.client.get(reverse('detalle_caja', args=[self.sucursal.pk, caja.pk]))

        self.assertEqual(detalle.status_code, 200)
        self.assertNotContains(detalle, 'Resumen de esta caja')
        self.assertNotContains(detalle, 'Análisis de movimientos')
