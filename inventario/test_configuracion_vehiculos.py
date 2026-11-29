from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.test import TestCase
from django.urls import resolve, reverse

from inventario.models import Vehiculo
from seguridad_usuarios.models import Permiso


class ConfiguracionVehiculosTests(TestCase):
    """Hub `/inventario/vehiculos/configuracion/` y permiso `inventario.configurar_vehiculos`."""

    URL_CONFIGURACION = '/inventario/vehiculos/configuracion/'

    def setUp(self):
        self.User = get_user_model()
        self.admin = self.User.objects.create_superuser(
            username='admin-config', password='x', email='admin-config@example.com',
        )
        self.content_type = ContentType.objects.get_for_model(Vehiculo)

    def _dar_permisos(self, usuario, *codenames):
        for codename in codenames:
            permiso, _ = Permission.objects.get_or_create(
                codename=codename, content_type=self.content_type,
            )
            usuario.user_permissions.add(permiso)

    def test_permiso_nuevo_se_carga_con_cargar_permisos(self):
        call_command('cargar_permisos', verbosity=0)

        self.assertTrue(
            Permiso.objects.filter(codename='inventario.configurar_vehiculos').exists()
        )

    def test_url_no_colisiona_con_detalle_de_vehiculo(self):
        self.assertEqual(
            resolve(self.URL_CONFIGURACION).url_name, 'configuracion_vehiculos'
        )

    def test_sin_permiso_no_ve_boton_y_no_puede_entrar(self):
        usuario = self.User.objects.create_user(username='sin-config', password='x')
        self._dar_permisos(usuario, 'listar_vehiculos')
        self.client.force_login(usuario)

        lista = self.client.get('/inventario/vehiculos/')
        hub = self.client.get(self.URL_CONFIGURACION)

        self.assertEqual(lista.status_code, 200)
        self.assertNotContains(lista, 'Configuración de vehículos')
        self.assertEqual(hub.status_code, 302)

    def test_con_permiso_ve_boton_pero_no_escala_a_catalogos(self):
        usuario = self.User.objects.create_user(username='con-config', password='x')
        self._dar_permisos(usuario, 'listar_vehiculos', 'configurar_vehiculos')
        self.client.force_login(usuario)

        lista = self.client.get('/inventario/vehiculos/')
        hub = self.client.get(self.URL_CONFIGURACION)

        self.assertContains(lista, 'Configuración de vehículos')
        self.assertEqual(hub.status_code, 200)
        self.assertEqual(hub.context['catalogos'], [])
        self.assertEqual(hub.context['reportes'], [])
        self.assertContains(hub, 'Sin secciones disponibles')

    def test_con_permisos_de_catalogo_y_reporte_ve_todas_las_tarjetas(self):
        usuario = self.User.objects.create_user(username='config-completa', password='x')
        self._dar_permisos(
            usuario,
            'listar_vehiculos',
            'configurar_vehiculos',
            'listar_marcas_vehiculos',
            'listar_tipos_vehiculos',
            'listar_modelos_vehiculos',
            'listar_tipos_transmision',
            'reporte_vehiculos',
        )
        self.client.force_login(usuario)

        hub = self.client.get(self.URL_CONFIGURACION)

        self.assertEqual(hub.status_code, 200)
        self.assertEqual(len(hub.context['catalogos']), 4)
        self.assertEqual(len(hub.context['reportes']), 2)
        for url_name in (
            'lista_marcas_vehiculos',
            'lista_tipos_vehiculos',
            'lista_modelos_vehiculos',
            'lista_tipos_transmision',
            'reporte_vehiculos',
            'exportar_reporte_vehiculos_pdf',
        ):
            self.assertContains(hub, reverse(url_name))

    def test_superusuario_ve_todas_las_tarjetas(self):
        self.client.force_login(self.admin)

        hub = self.client.get(self.URL_CONFIGURACION)

        self.assertEqual(hub.status_code, 200)
        self.assertEqual(len(hub.context['catalogos']), 4)
        self.assertEqual(len(hub.context['reportes']), 2)
