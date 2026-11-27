"""Facturación bloqueada mientras el pedido siga a nombre de SIN NOMBRE."""
from decimal import Decimal
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings

from clientes_pedidos.models import Cliente, Pedido, obtener_cliente_sin_nombre
from configuraciones_maestras.models import Empresa, Factura, PuntoExpedicion, Sucursal
from seguridad_usuarios.models import Empleado

from .facturacion import emitir_factura

MEDIA_TMP = tempfile.mkdtemp(prefix='skpy_test_media_venta_')


@override_settings(MEDIA_ROOT=MEDIA_TMP)
class FacturaClienteSinNombreTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(MEDIA_TMP, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='facturero', password='secret123', is_superuser=True, is_staff=True)
        self.empresa = Empresa.objects.create(nombre='SKPY', ruc='4040174-0')
        self.sucursal = Sucursal.objects.create(empresa=self.empresa, nombre='Matriz', activa=True)
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal, nombre='Punto Matriz',
            timbrado='001', establecimiento='012', punto_expedicion='003')
        self.empleado = Empleado.objects.create(nombre='Vendedor', documento_identidad='1')
        self.pedido = Pedido.objects.create(
            cliente=obtener_cliente_sin_nombre(),
            vendedor=self.empleado,
            sucursal=self.sucursal,
            tipo='venta',
            venta_tipo='repuesto',
            estado='cobranzas',
            monto_total=Decimal('100000.00'),
            iva=Decimal('10000.00'),
        )

    def test_emitir_factura_bloqueada_con_sin_nombre(self):
        self.punto.refresh_from_db()
        secuencia_antes = self.punto.secuencia_actual
        with self.assertRaises(ValidationError):
            emitir_factura(self.pedido, usuario=self.user)
        self.assertFalse(Factura.objects.exists())
        self.punto.refresh_from_db()
        self.assertEqual(self.punto.secuencia_actual, secuencia_antes)

    def test_emitir_factura_permitida_con_cliente_real(self):
        real = Cliente.objects.create(nombre='Cliente', ruc='1234567-8')
        self.pedido.cliente = real
        self.pedido.save(update_fields=['cliente'])
        factura = emitir_factura(self.pedido, usuario=self.user)
        self.assertEqual(factura.cliente, real)
