"""Tests del filtro por estado en los catálogos de vehículos.

Cubre marcas, tipos de vehículo, tipos de transmisión y modelos: el filtro
acepta `activo`/`inactivo` (también en mayúsculas), se combina con la búsqueda
y, en modelos, con el filtro por marca.
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from inventario.models import (
    MarcaVehiculo, ModeloVehiculo, TipoTransmision, TipoVehiculo,
)
from seguridad_usuarios.models import Permiso


class FiltroEstadoCatalogosTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser(
            username='admin-catalogos', email='admin-catalogos@example.com', password='clave123',
        )
        self.client.force_login(self.usuario)

    def _nombres(self, respuesta, clave):
        return [obj.nombre for obj in respuesta.context[clave]]

    def test_filtro_por_estado_en_marcas(self):
        MarcaVehiculo.objects.create(nombre='Hyundai', estado=True)
        MarcaVehiculo.objects.create(nombre='Kia', estado=False)
        url = reverse('lista_marcas_vehiculos')

        activas = self.client.get(url, {'estado': 'activo'})
        self.assertEqual(activas.status_code, 200)
        self.assertEqual(self._nombres(activas, 'marcas'), ['Hyundai'])
        self.assertEqual(activas.context['estado'], 'activo')
        self.assertContains(activas, 'Activo')

        inactivas = self.client.get(url, {'estado': 'inactivo'})
        self.assertEqual(self._nombres(inactivas, 'marcas'), ['Kia'])
        self.assertContains(inactivas, 'Inactivo')

        # El valor se normaliza, y un valor desconocido no filtra.
        mayusculas = self.client.get(url, {'estado': 'ACTIVO'})
        self.assertEqual(mayusculas.context['estado'], 'activo')
        self.assertEqual(self._nombres(mayusculas, 'marcas'), ['Hyundai'])
        self.assertEqual(len(self._nombres(self.client.get(url, {'estado': 'otro'}), 'marcas')), 2)

        combinado = self.client.get(url, {'estado': 'activo', 'search_query': 'Kia'})
        self.assertEqual(self._nombres(combinado, 'marcas'), [])

    def test_filtro_por_estado_en_tipos_de_vehiculo(self):
        TipoVehiculo.objects.create(nombre='SUV', estado=True)
        TipoVehiculo.objects.create(nombre='Sedán', estado=False)
        url = reverse('lista_tipos_vehiculos')

        activos = self.client.get(url, {'estado': 'activo'})
        self.assertEqual(self._nombres(activos, 'tipos'), ['SUV'])
        inactivos = self.client.get(url, {'estado': 'inactivo'})
        self.assertEqual(self._nombres(inactivos, 'tipos'), ['Sedán'])
        self.assertContains(inactivos, 'Inactivo')

    def test_filtro_por_estado_en_tipos_de_transmision(self):
        TipoTransmision.objects.create(nombre='Automática', estado=True)
        TipoTransmision.objects.create(nombre='Manual', estado=False)
        url = reverse('lista_tipos_transmision')

        activos = self.client.get(url, {'estado': 'activo'})
        self.assertEqual(self._nombres(activos, 'tipos'), ['Automática'])
        inactivos = self.client.get(url, {'estado': 'inactivo'})
        self.assertEqual(self._nombres(inactivos, 'tipos'), ['Manual'])
        self.assertContains(inactivos, 'Inactivo')

    def test_filtro_por_estado_en_modelos_se_combina_con_marca(self):
        marca_activa = MarcaVehiculo.objects.create(nombre='Hyundai', estado=True)
        otra_marca = MarcaVehiculo.objects.create(nombre='Kia', estado=True)
        ModeloVehiculo.objects.create(nombre='Creta', marca=marca_activa, estado=True)
        ModeloVehiculo.objects.create(nombre='Santa Fe', marca=otra_marca, estado=False)
        ModeloVehiculo.objects.create(nombre='Sportage', marca=otra_marca, estado=True)
        url = reverse('lista_modelos_vehiculos')

        activos = self.client.get(url, {'estado': 'activo'})
        self.assertEqual(self._nombres(activos, 'modelos'), ['Creta', 'Sportage'])
        inactivos = self.client.get(url, {'estado': 'inactivo'})
        self.assertEqual(self._nombres(inactivos, 'modelos'), ['Santa Fe'])
        self.assertContains(inactivos, 'Inactivo')

        combinado = self.client.get(url, {
            'estado': 'activo', 'marca_id': str(otra_marca.pk),
        })
        self.assertEqual(self._nombres(combinado, 'modelos'), ['Sportage'])
        self.assertEqual(combinado.context['estado'], 'activo')


class CambioEstadoCatalogosTests(TestCase):
    """Botón de activar/inactivar en marcas, modelos, tipos y transmisiones."""

    CATALOGOS = (
        (MarcaVehiculo, 'cambiar_estado_marca_vehiculo'),
        (ModeloVehiculo, 'cambiar_estado_modelo_vehiculo'),
        (TipoVehiculo, 'cambiar_estado_tipo_vehiculo'),
        (TipoTransmision, 'cambiar_estado_tipo_transmision'),
    )
    PERMISOS = (
        'cambiar_estado_marcas_vehiculos',
        'cambiar_estado_modelos_vehiculos',
        'cambiar_estado_tipos_vehiculos',
        'cambiar_estado_tipos_transmision',
    )

    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser(
            username='admin-estados', email='admin-estados@example.com', password='clave123',
        )
        self.client.force_login(self.usuario)

    def _crear(self, modelo):
        if modelo is ModeloVehiculo:
            return modelo.objects.create(
                nombre='Creta',
                marca=MarcaVehiculo.objects.create(nombre='Hyundai'),
            )
        return modelo.objects.create(nombre='Catalogo de prueba')

    def test_los_cuatro_permisos_se_cargan(self):
        call_command('cargar_permisos', verbosity=0)
        for codename in self.PERMISOS:
            with self.subTest(codename=codename):
                self.assertTrue(
                    Permiso.objects.filter(codename=f'inventario.{codename}').exists()
                )

    def test_el_post_alterna_el_estado_de_los_cuatro_catalogos(self):
        for modelo, nombre_url in self.CATALOGOS:
            with self.subTest(modelo=modelo.__name__):
                objeto = self._crear(modelo)
                url = reverse(nombre_url, args=[objeto.pk])

                respuesta = self.client.post(url)
                self.assertEqual(respuesta.status_code, 302)
                objeto.refresh_from_db()
                self.assertFalse(objeto.estado)

                self.client.post(url)
                objeto.refresh_from_db()
                self.assertTrue(objeto.estado)

    def test_un_get_no_cambia_el_estado(self):
        objeto = self._crear(MarcaVehiculo)
        url = reverse('cambiar_estado_marca_vehiculo', args=[objeto.pk])

        self.assertEqual(self.client.get(url).status_code, 302)
        objeto.refresh_from_db()
        self.assertTrue(objeto.estado)

    def test_la_redireccion_conserva_los_filtros(self):
        objeto = self._crear(MarcaVehiculo)
        url = reverse('cambiar_estado_marca_vehiculo', args=[objeto.pk])

        url_con_filtros = url + '?estado=inactivo&search_query=Hyundai'
        respuesta = self.client.post(url_con_filtros)

        self.assertEqual(respuesta.status_code, 302)
        self.assertIn('estado=inactivo', respuesta['Location'])
        self.assertIn('search_query=Hyundai', respuesta['Location'])

    def test_el_boton_de_la_lista_y_del_detalle_refleja_el_estado(self):
        activo = self._crear(MarcaVehiculo)
        inactivo = MarcaVehiculo.objects.create(nombre='Kia', estado=False)
        lista = self.client.get(reverse('lista_marcas_vehiculos'))

        self.assertContains(lista, 'title="Inactivar"', count=1)
        self.assertContains(lista, 'title="Activar"', count=1)
        self.assertContains(lista, '/estado/', count=2)

        self.assertContains(
            self.client.get(reverse('detalle_marca_vehiculo', args=[activo.pk])),
            'bi-toggle-on me-2"></i>Inactivar',
        )
        self.assertContains(
            self.client.get(reverse('detalle_marca_vehiculo', args=[inactivo.pk])),
            'bi-toggle-off me-2"></i>Activar',
        )

    def test_usuario_sin_permiso_no_ve_el_boton_ni_cambia_el_estado(self):
        objeto = self._crear(MarcaVehiculo)
        usuario = get_user_model().objects.create_user(
            username='sin-estado', password='clave123',
        )
        # Puede ver la lista, pero no tiene el permiso de cambiar estado.
        permiso_listar, _ = Permission.objects.get_or_create(
            codename='listar_marcas_vehiculos',
            content_type=ContentType.objects.get_for_model(MarcaVehiculo),
        )
        usuario.user_permissions.add(permiso_listar)
        self.client.force_login(usuario)

        lista = self.client.get(reverse('lista_marcas_vehiculos'))
        self.assertNotContains(lista, 'cambiar_estado_marca_vehiculo')

        url = reverse('cambiar_estado_marca_vehiculo', args=[objeto.pk])
        self.assertEqual(self.client.post(url).status_code, 302)
        objeto.refresh_from_db()
        self.assertTrue(objeto.estado)
