from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from clientes_pedidos.models import Cliente, ItemPedido, Pedido
from clientes_pedidos.services import generar_pedido_venta_desde_importacion
from cobranzas.facturacion import emitir_factura
from seguridad_usuarios.models import Permiso, Rol


def _cliente(sin_nombre=False):
    return Cliente.objects.create(
        tipo_persona='FISICA',
        nombre='Juan', apellidos='Pérez', ruc='1234567',
        documento_identidad='1234567', telefono='', email=None,
        direccion='', estado=True,
        razon_social='SIN NOMBRE' if sin_nombre else 'Juan Pérez',
    )


def _pedido_importacion(cliente, *, con_items=True, estado='precio_confirmado_cliente'):
    pedido = Pedido.objects.create(
        tipo='importacion', estado=estado, cliente=cliente,
        monto_total=Decimal('0.00'), iva=Decimal('0.00'),
    )
    if con_items:
        ItemPedido.objects.create(
            pedido=pedido, tipo_producto='vehiculo', vehiculo=None,
            cantidad=1, precio_unitario=Decimal('1000.00'),
            subtotal=Decimal('1000.00'), tasa_iva=10,
        )
    return pedido


class GenerarPedidoVentaDesdeImportacionTests(TestCase):
    def test_genera_pedido_venta_con_cliente_real_y_copia_items(self):
        origen = _pedido_importacion(_cliente())
        cliente = _cliente()
        venta = generar_pedido_venta_desde_importacion(origen, cliente=cliente)

        self.assertEqual(venta.tipo, 'venta')
        self.assertEqual(venta.venta_tipo, 'vehiculo')
        self.assertEqual(venta.cliente, cliente)
        self.assertFalse(venta.cliente.es_sin_nombre)
        self.assertEqual(venta.pedido_importacion_origen, origen)
        self.assertEqual(venta.items.count(), 1)

        neto, iva = venta.desglose_iva()
        self.assertEqual(neto + iva, venta.monto_total)
        self.assertEqual(venta.monto_total, Decimal('1000.00'))

    def test_es_idempotente(self):
        origen = _pedido_importacion(_cliente())
        cliente = _cliente()
        venta1 = generar_pedido_venta_desde_importacion(origen, cliente=cliente)
        venta2 = generar_pedido_venta_desde_importacion(origen, cliente=cliente)
        self.assertEqual(venta1.pk, venta2.pk)
        self.assertEqual(Pedido.objects.filter(pedido_importacion_origen=origen, tipo='venta').count(), 1)

    def test_rechaza_cliente_sin_nombre(self):
        origen = _pedido_importacion(_cliente())
        with self.assertRaises(ValidationError):
            generar_pedido_venta_desde_importacion(origen, cliente=_cliente(sin_nombre=True))

    def test_rechaza_pedido_no_importacion(self):
        pedido = Pedido.objects.create(tipo='venta', estado='pendiente', cliente=_cliente())
        with self.assertRaises(ValidationError):
            generar_pedido_venta_desde_importacion(pedido, cliente=_cliente())

    def test_rechaza_si_precio_no_confirmado(self):
        origen = _pedido_importacion(_cliente(), estado='precio_enviado_cliente')
        with self.assertRaises(ValidationError):
            generar_pedido_venta_desde_importacion(origen, cliente=_cliente())

    def test_rechaza_si_no_hay_items(self):
        origen = _pedido_importacion(_cliente(), con_items=False)
        with self.assertRaises(ValidationError):
            generar_pedido_venta_desde_importacion(origen, cliente=_cliente())

    def test_emitir_factura_rechaza_pedido_importacion(self):
        origen = _pedido_importacion(_cliente())
        with self.assertRaises(ValidationError):
            emitir_factura(origen)


class CrearImportacionConVehiculosTests(TestCase):
    def test_incluye_items_de_vehiculo_y_vins(self):
        from importaciones.models import ItemImportacion
        from inventario.models import Vehiculo
        from clientes_pedidos.models import ProductoBuscado, SeleccionProductoBuscado

        cliente = _cliente()
        pedido = Pedido.objects.create(tipo='importacion', estado='precio_confirmado_cliente', cliente=cliente)
        vehiculo = Vehiculo.objects.create(
            nombre='Hilux', año=2020, codigo_chasis='ABC12345678901234',
            costo_compra=Decimal('0.00'), precio_venta=Decimal('1000.00'),
            estado='elegible_importacion',
        )
        producto = ProductoBuscado.objects.create(
            pedido=pedido, tipo_producto='vehiculo', vehiculo=vehiculo,
            descripcion='Hilux', cantidad=1,
        )
        SeleccionProductoBuscado.objects.create(
            producto_buscado=producto, estado='encontrado', vehiculo=vehiculo,
            precio_unitario=Decimal('1000.00'), precio_total=Decimal('1000.00'),
            aprobado_seo=True,
        )

        importacion = pedido.crear_importacion_desde_abastecimiento()
        self.assertIsNotNone(importacion)
        self.assertTrue(ItemImportacion.objects.filter(importacion=importacion, vehiculo=vehiculo).exists())
        self.assertIn('ABC12345678901234', importacion.vins_vehiculos)
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, 'en_proceso')


class BusquedaConcluidaAprobadaTests(TestCase):
    def test_buqueda_concluida_aprobada_puede_enviar_precio(self):
        pedido = Pedido.objects.create(
            tipo='busqueda', estado='buqueda_concluida_aprobada', cliente=_cliente(),
        )
        pedido.enviar_precio_cliente()
        self.assertEqual(pedido.estado, 'precio_enviado_cliente')


class AprobacionPedidoDerivadoTests(TestCase):
    def _venta_derivada(self):
        origen = _pedido_importacion(_cliente())
        return generar_pedido_venta_desde_importacion(origen, cliente=_cliente())

    def test_detalle_muestra_boton_aprobar_en_pendiente_aprovacion(self):
        self.client.force_login(get_user_model().objects.create_superuser(
            'admin', 'admin@example.com', 'pass',
        ))
        venta = self._venta_derivada()
        self.assertEqual(venta.estado, 'pendiente_aprovacion')

        respuesta = self.client.get(reverse('detalle_pedido', args=[venta.pk]))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, reverse('aprobar_pedido', args=[venta.pk]))
        self.assertContains(respuesta, 'Aprobar pedido')

    def test_puede_aprobar_desde_la_ui(self):
        self.client.force_login(get_user_model().objects.create_superuser(
            'admin', 'admin@example.com', 'pass',
        ))
        venta = self._venta_derivada()

        respuesta = self.client.post(reverse('aprobar_pedido', args=[venta.pk]))

        self.assertRedirects(
            respuesta, reverse('detalle_pedido', args=[venta.pk]),
            fetch_redirect_response=False,
        )
        venta.refresh_from_db()
        self.assertEqual(venta.estado, 'aprobado')

    def test_oculta_boton_para_usuario_sin_permiso_de_aprobar(self):
        usuario = get_user_model().objects.create_user('vendedor', password='pass')
        permiso, _ = Permiso.objects.get_or_create(
            codename='clientes_pedidos.detallar_pedido',
            defaults={'nombre': 'Detallar pedido', 'sector': 'Clientes_Pedidos'},
        )
        rol, _ = Rol.objects.get_or_create(
            nombre='Rol detalle pedido', defaults={'descripcion': 'Solo detalle'},
        )
        rol.permisos.add(permiso)
        usuario.perfil.roles.add(rol)
        self.client.force_login(usuario)
        venta = self._venta_derivada()

        respuesta = self.client.get(reverse('detalle_pedido', args=[venta.pk]))

        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, 'Aprobar pedido')
