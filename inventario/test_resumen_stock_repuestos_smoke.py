from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from inventario.models import CategoriaRepuesto, Deposito, Repuesto, StockRepuesto


class ResumenStockRepuestosSmokeTests(TestCase):
    def test_vista_renderiza_y_filtra_bajo_minimo(self):
        call_command('cargar_permisos', verbosity=0)
        Usuario = get_user_model()
        admin = Usuario.objects.create_superuser(
            username='admin-resumen-stock', password='x', email='a@example.com',
        )
        categoria = CategoriaRepuesto.objects.create(nombre='Frenos', estado=True)
        deposito = Deposito.objects.create(nombre='Central', codigo='CENT', activo=True)
        bajo = Repuesto.objects.create(
            nombre='Pastilla freno', codigo_repuesto='PF-1', categoria=categoria,
            stock_actual=1, stock_minimo=5,
        )
        ok = Repuesto.objects.create(
            nombre='Aceite', codigo_repuesto='AC-1', categoria=categoria,
            stock_actual=10, stock_minimo=5,
        )
        StockRepuesto.objects.create(repuesto=bajo, deposito=deposito, cantidad=1, reservado=0)
        StockRepuesto.objects.create(repuesto=ok, deposito=deposito, cantidad=10, reservado=0)

        self.client.force_login(admin)
        resp = self.client.get('/inventario/repuestos/resumen-stock/')

        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Resumen de Stock')
        self.assertContains(resp, 'Pastilla freno')
        self.assertNotContains(resp, 'Aceite')
        self.assertEqual(resp.context['estado_stock'], 'bajo_minimo')
        self.assertEqual(resp.context['total_bajo_minimo'], 1)
        self.assertTrue(resp.context['puede_abastecer'])
        self.assertContains(resp, 'Crear pedido de abastecimiento')

        resp_todos = self.client.get('/inventario/repuestos/resumen-stock/?estado_stock=todos')
        self.assertEqual(resp_todos.status_code, 200)
        self.assertContains(resp_todos, 'Aceite')
