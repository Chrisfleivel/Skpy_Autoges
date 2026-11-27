"""Botón 'Venta': pedido de venta con cliente genérico SIN NOMBRE reasignable."""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from clientes_pedidos.models import (
    CLIENTE_SIN_NOMBRE,
    Cliente,
    Pedido,
    obtener_cliente_sin_nombre,
)


class VentaSinNombreTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='venta', password='secret123', is_superuser=True, is_staff=True,
        )
        self.client.force_login(self.user)

    # ------------------------------------------------------------------
    # Cliente genérico
    # ------------------------------------------------------------------
    def test_obtener_cliente_sin_nombre_crea_y_reutiliza_registro(self):
        c1 = obtener_cliente_sin_nombre()
        c2 = obtener_cliente_sin_nombre()
        self.assertEqual(c1.pk, c2.pk)
        self.assertEqual(c1.razon_social, CLIENTE_SIN_NOMBRE)
        self.assertTrue(c1.es_sin_nombre)
        self.assertEqual(Cliente.objects.filter(razon_social__iexact=CLIENTE_SIN_NOMBRE).count(), 1)

    def test_cliente_sin_nombre_str_legible(self):
        c = obtener_cliente_sin_nombre()
        self.assertEqual(str(c), CLIENTE_SIN_NOMBRE)

    def test_cliente_normal_no_es_sin_nombre(self):
        c = Cliente.objects.create(nombre='Juan', apellidos='Perez', documento_identidad='1')
        self.assertFalse(c.es_sin_nombre)

    # ------------------------------------------------------------------
    # Botón Venta / alta
    # ------------------------------------------------------------------
    def test_get_formulario_muestra_selector_venta_tipo_y_sin_nombre(self):
        resp = self.client.get(reverse('crear_pedido_venta'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'name="venta_tipo"')
        self.assertContains(resp, 'SIN NOMBRE')
        self.assertContains(resp, 'value="repuesto" selected')
        self.assertTrue(resp.context['es_venta_rapida'])

    def test_post_crea_pedido_venta_repuesto_pendiente_cobro_sin_nombre(self):
        resp = self.client.post(reverse('crear_pedido_venta'), {
            'venta_tipo': 'repuesto',
            'observaciones': 'Mostrador',
            'monto_total': '0',
            'iva': '0',
        })
        self.assertEqual(resp.status_code, 302)
        pedido = Pedido.objects.get(observaciones='Mostrador')
        self.assertEqual(pedido.tipo, 'venta')
        self.assertEqual(pedido.venta_tipo, 'repuesto')
        self.assertEqual(pedido.estado, 'pendiente_cobro')
        self.assertTrue(pedido.cliente.es_sin_nombre)
        self.assertEqual(pedido.cliente.razon_social, CLIENTE_SIN_NOMBRE)

    def test_post_venta_tipo_vehiculo_pendiente_aprovacion(self):
        resp = self.client.post(reverse('crear_pedido_venta'), {
            'venta_tipo': 'vehiculo',
            'monto_total': '0',
            'iva': '0',
        })
        self.assertEqual(resp.status_code, 302)
        pedido = Pedido.objects.filter(tipo='venta').latest('pk')
        self.assertEqual(pedido.venta_tipo, 'vehiculo')
        self.assertEqual(pedido.estado, 'pendiente_aprovacion')

    def test_post_venta_tipo_invalido_cae_a_repuesto(self):
        self.client.post(reverse('crear_pedido_venta'), {'venta_tipo': 'otro', 'monto_total': '0', 'iva': '0'})
        pedido = Pedido.objects.filter(tipo='venta').latest('pk')
        self.assertEqual(pedido.venta_tipo, 'repuesto')
        self.assertEqual(pedido.estado, 'pendiente_cobro')

    def test_segunda_venta_no_duplica_cliente_sin_nombre(self):
        url = reverse('crear_pedido_venta')
        self.client.post(url, {'monto_total': '0', 'iva': '0'})
        self.client.post(url, {'monto_total': '0', 'iva': '0'})
        self.assertEqual(Cliente.objects.filter(razon_social__iexact=CLIENTE_SIN_NOMBRE).count(), 1)

    def test_detalle_muestra_sin_nombre_y_accion_asignar_cliente(self):
        c = obtener_cliente_sin_nombre()
        pedido = Pedido.objects.create(cliente=c, tipo='venta', venta_tipo='repuesto', estado='pendiente_cobro', monto_total=Decimal('0'))
        resp = self.client.get(reverse('detalle_pedido', kwargs={'pedido_id': pedido.pk}))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Sin nombre')
        self.assertContains(resp, reverse('asignar_cliente_pedido', kwargs={'pedido_id': pedido.pk}))

    # ------------------------------------------------------------------
    # Asignar / registrar cliente
    # ------------------------------------------------------------------
    def _pedido_sin_nombre(self):
        c = obtener_cliente_sin_nombre()
        return Pedido.objects.create(cliente=c, tipo='venta', venta_tipo='repuesto', estado='pendiente_cobro', monto_total=Decimal('0'))

    def test_asignar_cliente_existente(self):
        pedido = self._pedido_sin_nombre()
        real = Cliente.objects.create(nombre='Maria', apellidos='Lopez', documento_identidad='99')
        resp = self.client.post(
            reverse('asignar_cliente_pedido', kwargs={'pedido_id': pedido.pk}),
            {'accion': 'asignar', 'cliente': str(real.pk)},
        )
        self.assertEqual(resp.status_code, 302)
        pedido.refresh_from_db()
        self.assertEqual(pedido.cliente, real)
        self.assertFalse(pedido.cliente.es_sin_nombre)

    def test_asignar_no_permite_volver_a_cliente_sin_nombre(self):
        pedido = self._pedido_sin_nombre()
        anonimo = obtener_cliente_sin_nombre()
        resp = self.client.post(
            reverse('asignar_cliente_pedido', kwargs={'pedido_id': pedido.pk}),
            {'accion': 'asignar', 'cliente': str(anonimo.pk)},
        )
        self.assertEqual(resp.status_code, 404)

    def test_registrar_cliente_nuevo_y_asignar(self):
        pedido = self._pedido_sin_nombre()
        resp = self.client.post(
            reverse('asignar_cliente_pedido', kwargs={'pedido_id': pedido.pk}),
            {
                'accion': 'crear',
                'tipo_persona': 'FISICA',
                'nombre': 'Pedro',
                'apellidos': 'Gomez',
                'documento_identidad': '555',
                'ruc': '',
                'razon_social': '',
                'email': '',
                'estado': 'on',
            },
        )
        self.assertEqual(resp.status_code, 302)
        pedido.refresh_from_db()
        self.assertEqual(pedido.cliente.nombre, 'Pedro')
        self.assertEqual(pedido.cliente.documento_identidad, '555')
        self.assertFalse(pedido.cliente.es_sin_nombre)

    def test_registrar_cliente_invalido_no_asigna(self):
        pedido = self._pedido_sin_nombre()
        # ClienteForm requiere al menos nombre/razón social o documento según el form; forzamos RUC inválido.
        resp = self.client.post(
            reverse('asignar_cliente_pedido', kwargs={'pedido_id': pedido.pk}),
            {'accion': 'crear', 'tipo_persona': 'FISICA', 'email': 'no-es-email'},
        )
        self.assertEqual(resp.status_code, 200)
        pedido.refresh_from_db()
        self.assertTrue(pedido.cliente.es_sin_nombre)

    def test_lista_clientes_oculta_el_generico_sin_nombre(self):
        obtener_cliente_sin_nombre()
        resp = self.client.get(reverse('lista_clientes'))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, CLIENTE_SIN_NOMBRE)

    # ------------------------------------------------------------------
    # Facturación bloqueada hasta asignar cliente
    # ------------------------------------------------------------------
    def test_facturar_contado_bloqueado_con_sin_nombre(self):
        pedido = self._pedido_sin_nombre()
        pedido.estado = 'pendiente_cobro'
        pedido.save(update_fields=['estado'])
        with self.assertRaises(ValidationError):
            pedido.facturar_pedido_venta_contado()
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, 'pendiente_cobro')

    def test_facturar_contado_permitido_con_cliente_real(self):
        pedido = self._pedido_sin_nombre()
        real = Cliente.objects.create(nombre='Carlos', apellidos='Martinez', documento_identidad='77', ruc='77')
        pedido.cliente = real
        pedido.estado = 'pendiente_cobro'
        pedido.save(update_fields=['cliente', 'estado'])
        pedido.facturar_pedido_venta_contado()
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, 'facturado_contado')
