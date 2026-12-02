from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase


class AdministrarPedidosSmokeTests(TestCase):
    def test_hub_renderiza_con_accesos_y_analisis_y_boton(self):
        call_command('cargar_permisos', verbosity=0)
        Usuario = get_user_model()
        admin = Usuario.objects.create_superuser(
            username='admin-pedidos-smoke', password='x', email='a@example.com',
        )
        self.client.force_login(admin)

        hub = self.client.get('/clientes_pedidos/pedidos/administrar/')
        self.assertEqual(hub.status_code, 200)
        self.assertContains(hub, 'Administrar pedidos')
        self.assertContains(hub, 'Accesos operativos')
        self.assertContains(hub, 'Análisis gerencial')
        self.assertEqual(len(hub.context['accesos_operativos']), 7)
        self.assertTrue(hub.context['analisis_gerencial'])
        for clave in (
            'total_pedidos', 'total_pendientes', 'pedidos_por_estado',
            'pedidos_por_tipo', 'monto_por_moneda', 'pedidos_por_sucursal',
            'pedidos_por_vendedor',
        ):
            self.assertIn(clave, hub.context)

        lista = self.client.get('/clientes_pedidos/pedidos/')
        self.assertEqual(lista.status_code, 200)
        self.assertContains(lista, 'Ver Administrar pedidos')
        self.assertContains(lista, '/clientes_pedidos/pedidos/administrar/')
