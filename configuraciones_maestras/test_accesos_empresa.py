"""
Tests de los accesos rápidos de la ficha de la empresa activa:

- enlaces a sucursales, puntos de expedición, cajas por sucursal y estado de
  la empresa;
- contadores scopeados a la empresa activa;
- ocultación de la sección sin empresa o sin permisos.
"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from configuraciones_maestras.models import Empresa, PuntoExpedicion, Sucursal
from cobranzas.models import Caja
from seguridad_usuarios.models import Permiso, Rol

User = get_user_model()


class AccesosEmpresaTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='adminaccesos',
            email='adminaccesos@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)

        self.empresa = Empresa.objects.create(nombre='Empresa Activa', ruc='80000001-0')
        self.sucursal = Sucursal.objects.create(
            empresa=self.empresa, nombre='Sucursal Centro', activa=True,
        )
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa,
            sucursal=self.sucursal,
            nombre='Punto Principal',
            timbrado='001',
            establecimiento='001',
            punto_expedicion='001',
            activo=True,
        )
        self.caja = Caja.objects.create(
            sucursal=self.sucursal,
            nombre='Caja Central',
            tipo='EFECTIVO',
            estado='abierta',
        )

    def test_accesos_rapidos_con_contadores_y_enlaces(self):
        response = self.client.get(reverse('lista_empresas'))

        self.assertEqual(response.status_code, 200)
        contexto = response.context
        self.assertEqual(contexto['total_sucursales'], 1)
        self.assertEqual(contexto['total_puntos_expedicion'], 1)
        self.assertEqual(contexto['total_cajas'], 1)
        self.assertEqual(contexto['total_cajas_abiertas'], 1)
        self.assertTrue(contexto['puede_listar_sucursales'])
        self.assertTrue(contexto['puede_listar_puntos_expedicion'])
        self.assertTrue(contexto['puede_listar_cajas'])
        self.assertTrue(contexto['puede_reporte_empresa'])

        self.assertContains(response, 'Accesos rápidos')
        self.assertContains(response, reverse('lista_sucursales'))
        self.assertContains(response, reverse('lista_puntos_expedicion'))
        self.assertContains(response, reverse('selector_cajas'))
        self.assertContains(response, reverse('reporte_empresa'))
        self.assertContains(response, 'Administrar por sucursal')

    def test_informacion_de_la_empresa_sin_punto_de_expedicion(self):
        self.empresa.actividades_economicas = (
            'Venta de vehículos y repuestos\nServicios de taller'
        )
        self.empresa.save(update_fields=['actividades_economicas'])

        response = self.client.get(reverse('lista_empresas'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Información de la empresa')
        self.assertNotContains(response, 'Punto de expedición')
        self.assertNotContains(response, 'Próximo número')
        self.assertNotContains(response, 'Sin configurar')
        self.assertContains(response, 'Actividades económicas')
        self.assertContains(response, 'Venta de vehículos y repuestos')
        self.assertContains(response, 'Servicios de taller')
        # El acceso a puntos de expedición sigue disponible en Accesos rápidos.
        self.assertContains(response, 'Puntos de expedición')

    def test_contadores_corresponden_solo_a_la_empresa_activa(self):
        otra_empresa = Empresa.objects.create(nombre='Empresa Ajena', ruc='80000002-0')
        otra_sucursal = Sucursal.objects.create(
            empresa=otra_empresa, nombre='Sucursal Ajena', activa=True,
        )
        PuntoExpedicion.objects.create(
            empresa=otra_empresa,
            sucursal=otra_sucursal,
            nombre='Punto Ajeno',
            timbrado='002',
            establecimiento='001',
            punto_expedicion='002',
            activo=True,
        )
        Caja.objects.create(
            sucursal=otra_sucursal,
            nombre='Caja Ajena',
            tipo='BANCO',
            estado='cerrada',
        )

        response = self.client.get(reverse('lista_empresas'))

        contexto = response.context
        self.assertEqual(Empresa.get_empresa_activa(), self.empresa)
        self.assertEqual(contexto['total_sucursales'], 1)
        self.assertEqual(contexto['total_puntos_expedicion'], 1)
        self.assertEqual(contexto['total_cajas'], 1)
        self.assertContains(response, 'Empresa Activa')
        self.assertNotContains(response, 'Empresa Ajena')

    def test_accesos_rapidos_se_ocultan_sin_empresa(self):
        Caja.objects.all().delete()
        PuntoExpedicion.objects.all().delete()
        Sucursal.objects.all().delete()
        Empresa.objects.all().delete()

        response = self.client.get(reverse('lista_empresas'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Aún no hay una empresa inicializada')
        self.assertNotContains(response, 'Accesos rápidos')
        self.assertFalse(response.context['tiene_accesos_rapidos'])
        self.assertEqual(response.context['total_sucursales'], 0)
        self.assertEqual(response.context['total_cajas'], 0)

    def test_accesos_rapidos_se_ocultan_sin_permisos(self):
        usuario = User.objects.create_user(username='sinpermisos', password='pass12345')
        permiso, _ = Permiso.objects.get_or_create(
            codename='configuraciones_maestras.lista_empresas',
            defaults={'nombre': 'Listar Empresas'},
        )
        rol = Rol.objects.create(nombre='Solo ficha de empresa')
        rol.permisos.add(permiso)
        usuario.perfil.roles.add(rol)
        self.client.force_login(usuario)

        response = self.client.get(reverse('lista_empresas'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Accesos rápidos')
        for url in (
            reverse('lista_sucursales'),
            reverse('lista_puntos_expedicion'),
            reverse('selector_cajas'),
            reverse('reporte_empresa'),
        ):
            self.assertNotContains(response, url)

    def test_solo_se_muestran_los_accesos_permitidos(self):
        usuario = User.objects.create_user(username='solo_sucursales', password='pass12345')
        rol = Rol.objects.create(nombre='Solo sucursales')
        usuario.perfil.roles.add(rol)
        for codename, nombre in (
            ('configuraciones_maestras.lista_empresas', 'Listar Empresas'),
            ('configuraciones_maestras.lista_sucursales', 'Listar Sucursales'),
        ):
            permiso, _ = Permiso.objects.get_or_create(
                codename=codename, defaults={'nombre': nombre})
            rol.permisos.add(permiso)
        self.client.force_login(usuario)

        response = self.client.get(reverse('lista_empresas'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Accesos rápidos')
        self.assertContains(response, reverse('lista_sucursales'))
        self.assertNotContains(response, reverse('selector_cajas'))
        self.assertNotContains(response, reverse('reporte_empresa'))
