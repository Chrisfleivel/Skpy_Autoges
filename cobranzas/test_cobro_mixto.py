"""Tests del circuito: cobrar (con varios métodos) → factura → comprobante."""
from decimal import Decimal
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from clientes_pedidos.models import Cliente, Pedido
from configuraciones_maestras.models import Empresa, Factura, PuntoExpedicion, Sucursal
from seguridad_usuarios.models import Empleado

from .facturacion import emitir_factura
from .models import Caja, Pago
from .services import registrar_cobro_pedido

MEDIA_TMP = tempfile.mkdtemp(prefix='skpy_test_cobro_mixto_')


@override_settings(MEDIA_ROOT=MEDIA_TMP)
class CobroMixtoTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TMP, ignore_errors=True)

    def setUp(self):
        self.usuario = get_user_model().objects.create_user(
            username='cajero_mixto', password='clave123',
            is_superuser=True, is_staff=True,
        )
        self.empresa = Empresa.objects.create(nombre='SKPY', ruc='4040174-0')
        self.sucursal = Sucursal.objects.create(
            empresa=self.empresa, nombre='Matriz', activa=True)
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal, nombre='Punto Matriz',
            timbrado='001', establecimiento='012', punto_expedicion='003',
        )
        self.cliente = Cliente.objects.create(nombre='Cliente Mixto', ruc='1234567-8')
        self.empleado = Empleado.objects.create(
            nombre='Cajero', documento_identidad='1234567')
        self.usuario.perfil.empleado = self.empleado
        self.usuario.perfil.save(update_fields=['empleado'])
        self.caja = Caja.objects.create(
            sucursal=self.sucursal, nombre='Caja 1', estado='abierta',
            saldo_inicial=Decimal('0.00'), saldo_actual=Decimal('0.00'),
            empleado_actual=self.empleado,
        )
        self.client.force_login(self.usuario)
        self.pedido = self._crear_pedido()

    def _crear_pedido(self, estado='cobranzas', total=Decimal('100.00')):
        return Pedido.objects.create(
            cliente=self.cliente,
            vendedor=self.empleado,
            sucursal=self.sucursal,
            tipo='venta',
            venta_tipo='repuesto',
            estado=estado,
            monto_total=total,
            iva=Decimal('10.00'),
        )

    def _post_cobro(self, pedido=None, metodos=None, montos=None, recibidos=None):
        pedido = pedido or self.pedido
        datos = {
            'sucursal': str(self.sucursal.pk),
            'caja': str(self.caja.pk),
            'metodo_pago[]': metodos if metodos is not None else ['Transferencia', 'Efectivo'],
            'monto[]': montos if montos is not None else ['60.00', '40.00'],
            'monto_recibido[]': recibidos if recibidos is not None else ['60.00', '50.00'],
        }
        return self.client.post(reverse('cobrar_pedido', args=[pedido.pk]), datos)

    def test_cobro_mixto_registra_dos_pagos_vuelto_y_saldo_de_caja(self):
        respuesta = self._post_cobro()
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(
            respuesta['Location'],
            reverse('detalle_pedido', args=[self.pedido.pk]),
        )

        pagos = list(self.pedido.pagos.order_by('id'))
        self.assertEqual(len(pagos), 2)
        self.assertEqual({pago.metodo_pago for pago in pagos}, {'Transferencia', 'Efectivo'})
        self.assertEqual(len({pago.grupo_cobro for pago in pagos}), 1)
        self.assertTrue(all(pago.grupo_cobro for pago in pagos))

        pago_efectivo = next(pago for pago in pagos if pago.es_efectivo)
        self.assertEqual(pago_efectivo.monto, Decimal('40.00'))
        self.assertEqual(pago_efectivo.monto_recibido, Decimal('50.00'))
        self.assertEqual(pago_efectivo.vuelto, Decimal('10.00'))
        pago_transferencia = next(pago for pago in pagos if not pago.es_efectivo)
        self.assertEqual(pago_transferencia.vuelto, Decimal('0.00'))

        self.caja.refresh_from_db()
        self.assertEqual(self.caja.saldo_actual, Decimal('100.00'))
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.estado, 'pagado')
        self.assertTrue(self.pedido.pago_realizado)

    def test_la_suma_de_metodos_debe_igualar_el_total(self):
        respuesta = self._post_cobro(montos=['60.00', '30.00'])
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'debe ser igual al total del pedido')
        self.assertFalse(Pago.objects.exists())
        self.caja.refresh_from_db()
        self.assertEqual(self.caja.saldo_actual, Decimal('0.00'))
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.estado, 'cobranzas')

    def test_efectivo_insuficiente_no_registra_nada(self):
        respuesta = self._post_cobro(recibidos=['60.00', '30.00'])
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'efectivo es insuficiente')
        self.assertFalse(Pago.objects.exists())
        self.caja.refresh_from_db()
        self.assertEqual(self.caja.saldo_actual, Decimal('0.00'))
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.estado, 'cobranzas')

    def test_no_se_puede_facturar_antes_de_cobrar(self):
        respuesta = self.client.post(
            reverse('facturar_contado_cobranzas', args=[self.pedido.pk]),
            follow=True,
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Cobre el pedido antes de emitir la factura.')
        self.assertFalse(Factura.objects.exists())
        self.punto.refresh_from_db()
        self.assertEqual(self.punto.secuencia_actual, 0)

    def test_despues_de_cobrar_se_emite_la_factura_y_se_muestra_el_resumen(self):
        self.assertEqual(self._post_cobro().status_code, 302)
        respuesta = self.client.post(
            reverse('facturar_contado_cobranzas', args=[self.pedido.pk]))
        self.assertEqual(respuesta.status_code, 302)

        factura = Factura.objects.get(pedido=self.pedido)
        self.assertEqual(factura.numero_factura, '001-012-003-0000000001')
        self.assertTrue(factura.pdf)
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.estado, 'facturado_contado')

        detalle = self.client.get(reverse('detalle_pedido', args=[self.pedido.pk]))
        self.assertContains(detalle, factura.numero_factura)
        self.assertNotContains(detalle, 'Ver factura')
        self.assertContains(detalle, 'Descargar factura')
        self.assertContains(detalle, 'Resumen del cobro')
        self.assertNotContains(detalle, 'Registrar cobro / Confirmar pago')

    def test_pedido_pagado_con_factura_ya_emitida_muestra_los_enlaces(self):
        factura = emitir_factura(self.pedido, usuario=self.usuario)
        # Estado legacy: pagado pero con factura emitida (pedidos previos al flujo).
        Pedido.objects.filter(pk=self.pedido.pk).update(estado='pagado')
        detalle = self.client.get(reverse('detalle_pedido', args=[self.pedido.pk]))
        self.assertContains(detalle, factura.numero_factura)
        self.assertNotContains(detalle, 'Ver factura')
        self.assertContains(detalle, 'Descargar factura')
        self.assertNotContains(detalle, 'Emitir factura')

    def test_el_comprobante_muestra_metodos_y_vuelto(self):
        self.assertEqual(self._post_cobro().status_code, 302)
        respuesta = self.client.get(
            reverse('imprimir_comprobante_cobro', args=[self.pedido.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Comprobante de cobro')
        self.assertContains(respuesta, 'Transferencia')
        self.assertContains(respuesta, 'Efectivo')
        self.assertContains(respuesta, 'Gs. 10,00')

    def test_emision_directa_sigue_funcionando_para_flujos_existentes(self):
        factura = emitir_factura(self.pedido, usuario=self.usuario)
        self.assertEqual(factura.numero_factura, '001-012-003-0000000001')
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.estado, 'facturado_contado')

    def test_el_servicio_rechaza_cajas_cerradas(self):
        self.caja.estado = 'cerrada'
        self.caja.save(update_fields=['estado'])
        with self.assertRaises(ValidationError):
            registrar_cobro_pedido(
                pedido=self.pedido, caja=self.caja, sucursal=self.sucursal,
                empleado=self.empleado,
                lineas=[{'metodo_pago': 'Efectivo', 'monto': '100.00',
                         'monto_recibido': '100.00'}],
            )
        self.assertFalse(Pago.objects.exists())
