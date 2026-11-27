from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from configuraciones_maestras.models import Proveedor
from inventario.models import MarcaVehiculo, ModeloVehiculo, Vehiculo
from seguridad_usuarios.models import Permiso


class ListaVehiculosImportacionTests(TestCase):
    """Vista `/inventario/vehiculos/por_estado/` con filtros por estado, proveedor, etc."""

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(username='admin', password='x', email='a@a.com')
        self.client.force_login(self.admin)

        self.proveedor_a = Proveedor.objects.create(
            tipo_persona='JURIDICA', razon_social='Auto Korea', nombre='Auto Korea', activo=True,
        )
        self.proveedor_b = Proveedor.objects.create(
            tipo_persona='JURIDICA', razon_social='Otro Proveedor', nombre='Otro Proveedor', activo=True,
        )
        self.marca = MarcaVehiculo.objects.create(nombre='Hyundai')
        self.modelo = ModeloVehiculo.objects.create(marca=self.marca, nombre='Tucson')

        self.veh_elegible = Vehiculo.objects.create(
            nombre='Hyundai Tucson', marca=self.marca, modelo=self.modelo, año=2025,
            codigo_chasis='KMHTEST2026000001', estado='elegible_importacion',
            costo_compra=100, proveedor=self.proveedor_a, tipo='vehiculo',
            costo_compra_provedor_total=100, tasa_aplicada=6850,
        )
        self.veh_disponible = Vehiculo.objects.create(
            nombre='Hyundai Creta', marca=self.marca, modelo=self.modelo, año=2024,
            codigo_chasis='KMHTEST2026000002', estado='disponible',
            costo_compra=200, proveedor=self.proveedor_b, tipo='vehiculo',
        )

    def test_default_estado_es_elegible_importacion(self):
        resp = self.client.get('/inventario/vehiculos/por_estado/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['estado_seleccionado'], 'elegible_importacion')
        self.assertContains(resp, 'KMHTEST2026000001')
        self.assertNotContains(resp, 'KMHTEST2026000002')
        self.assertEqual(resp.context['total'], 1)

    def test_filtrar_por_estado(self):
        resp = self.client.get('/inventario/vehiculos/por_estado/', {'estado': 'disponible'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'KMHTEST2026000002')
        self.assertNotContains(resp, 'KMHTEST2026000001')
        self.assertEqual(resp.context['total'], 1)

    def test_estado_todos_no_filtra(self):
        resp = self.client.get('/inventario/vehiculos/por_estado/', {'estado': 'todos'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'KMHTEST2026000001')
        self.assertContains(resp, 'KMHTEST2026000002')
        self.assertEqual(resp.context['total'], 2)
        self.assertEqual(resp.context['estado_seleccionado'], 'todos')

    def test_filtrar_por_proveedor(self):
        resp = self.client.get('/inventario/vehiculos/por_estado/', {
            'estado': 'todos', 'proveedor': str(self.proveedor_b.id),
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'KMHTEST2026000002')
        self.assertNotContains(resp, 'KMHTEST2026000001')
        self.assertEqual(resp.context['total'], 1)

    def test_filtrar_por_q_vin(self):
        resp = self.client.get('/inventario/vehiculos/por_estado/', {
            'estado': 'todos', 'q': 'KMHTEST2026000001',
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'KMHTEST2026000001')
        self.assertNotContains(resp, 'KMHTEST2026000002')
        self.assertEqual(resp.context['total'], 1)

    def test_kpis_y_por_estado(self):
        resp = self.client.get('/inventario/vehiculos/por_estado/', {'estado': 'todos'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['total'], 2)
        self.assertEqual(resp.context['total_elegibles_importacion'], 1)
        self.assertEqual(resp.context['total_disponibles'], 1)
        self.assertEqual(resp.context['con_vin'], 2)
        self.assertEqual(resp.context['sin_vin'], 0)
        nombres = {item['estado']: item['n'] for item in resp.context['por_estado']}
        self.assertEqual(nombres.get('elegible_importacion'), 1)
        self.assertEqual(nombres.get('disponible'), 1)

    def test_permiso_nuevo_se_carga_con_cargar_permisos(self):
        call_command('cargar_permisos')
        self.assertTrue(
            Permiso.objects.filter(codename='inventario.listar_vehiculos_importacion').exists()
        )

    def test_sin_permiso_redirige(self):
        User = get_user_model()
        usuario = User.objects.create_user(username='sin_permiso', password='x')
        self.client.force_login(usuario)
        resp = self.client.get('/inventario/vehiculos/por_estado/')
        self.assertEqual(resp.status_code, 302)
