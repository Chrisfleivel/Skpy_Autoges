from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.test import TestCase
from django.urls import resolve, reverse

from inventario.models import Repuesto
from seguridad_usuarios.models import Permiso


class ConfiguracionRepuestosTests(TestCase):
    """Hub `/inventario/repuestos/configuracion/` y permiso `inventario.configurar_repuestos`."""

    URL_CONFIGURACION = '/inventario/repuestos/configuracion/'
    URL_LISTA = '/inventario/repuestos/'

    def setUp(self):
        self.User = get_user_model()
        self.admin = self.User.objects.create_superuser(
            username='admin-config-repuestos', password='x',
            email='admin-config-repuestos@example.com',
        )
        self.content_type = ContentType.objects.get_for_model(Repuesto)

    def _dar_permisos(self, usuario, *codenames):
        for codename in codenames:
            permiso, _ = Permission.objects.get_or_create(
                codename=codename, content_type=self.content_type,
            )
            usuario.user_permissions.add(permiso)

    def test_permiso_nuevo_se_carga_con_cargar_permisos(self):
        call_command('cargar_permisos', verbosity=0)

        self.assertTrue(
            Permiso.objects.filter(codename='inventario.configurar_repuestos').exists()
        )

    def test_url_no_colisiona_con_detalle_de_repuesto(self):
        self.assertEqual(
            resolve(self.URL_CONFIGURACION).url_name, 'configuracion_repuestos'
        )

    def test_sin_permiso_no_ve_boton_y_no_puede_entrar(self):
        usuario = self.User.objects.create_user(username='sin-config-repuestos', password='x')
        self._dar_permisos(usuario, 'listar_repuestos')
        self.client.force_login(usuario)

        lista = self.client.get(self.URL_LISTA)
        hub = self.client.get(self.URL_CONFIGURACION)

        self.assertEqual(lista.status_code, 200)
        self.assertNotContains(lista, 'Configuración de repuestos')
        self.assertEqual(hub.status_code, 302)

    def test_con_permiso_ve_boton_pero_no_escala_a_catalogos_ni_reportes(self):
        usuario = self.User.objects.create_user(username='con-config-repuestos', password='x')
        self._dar_permisos(usuario, 'listar_repuestos', 'configurar_repuestos')
        self.client.force_login(usuario)

        lista = self.client.get(self.URL_LISTA)
        hub = self.client.get(self.URL_CONFIGURACION)

        self.assertContains(lista, 'Configuración de repuestos')
        self.assertEqual(hub.status_code, 200)
        self.assertEqual(hub.context['catalogos'], [])
        self.assertEqual(hub.context['reportes'], [])
        self.assertContains(hub, 'Sin secciones disponibles')

    def test_con_permisos_de_catalogo_y_reportes_ve_todas_las_tarjetas(self):
        usuario = self.User.objects.create_user(username='config-repuestos-completa', password='x')
        self._dar_permisos(
            usuario,
            'listar_repuestos',
            'configurar_repuestos',
            'listar_categorias_repuestos',
            'reporte_repuestos',
            'reporte_inventario_general',
            'reporte_movimientos_stock',
        )
        self.client.force_login(usuario)

        hub = self.client.get(self.URL_CONFIGURACION)

        self.assertEqual(hub.status_code, 200)
        self.assertEqual(len(hub.context['catalogos']), 1)
        self.assertEqual(len(hub.context['reportes']), 6)
        for url_name in (
            'lista_categorias_repuestos',
            'reporte_repuestos',
            'exportar_reporte_repuestos_pdf',
            'reporte_inventario_general',
            'exportar_reporte_inventario_general_pdf',
            'reporte_movimientos_stock',
            'exportar_reporte_movimientos_stock_pdf',
        ):
            self.assertContains(hub, reverse(url_name))

        url_names = {seccion['url_name'] for seccion in hub.context['reportes']}
        self.assertNotIn('reporte_vehiculos', url_names)
        self.assertNotIn('exportar_reporte_vehiculos_pdf', url_names)

    def test_superusuario_ve_todas_las_tarjetas_menos_reporte_de_vehiculos(self):
        self.client.force_login(self.admin)

        hub = self.client.get(self.URL_CONFIGURACION)

        self.assertEqual(hub.status_code, 200)
        self.assertEqual(len(hub.context['catalogos']), 1)
        self.assertEqual(len(hub.context['reportes']), 7)
        url_names = {seccion['url_name'] for seccion in hub.context['reportes']}
        self.assertIn('resumen_stock_repuestos', url_names)
        self.assertNotIn('reporte_vehiculos', url_names)
        self.assertNotIn('exportar_reporte_vehiculos_pdf', url_names)
