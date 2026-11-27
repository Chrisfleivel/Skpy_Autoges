from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from compras.models import FacturaComercial, FacturaItem
from configuraciones_maestras.models import Proveedor
from core.models import TransicionInvalida
from importaciones.cierre import previsualizar_cierre
from importaciones.models import (
    DespachoAduana,
    Embarque,
    EmbarqueContenedor,
    EmbarqueItem,
)
from inventario.models import Vehiculo


def _proveedor():
    return Proveedor.objects.create(
        tipo_persona='JURIDICA', razon_social='Proveedor', nombre='Proveedor',
    )


def _factura_item(proveedor, numero='F-1'):
    factura = FacturaComercial.objects.create(
        proveedor=proveedor, numero=numero, moneda='USD', estado='CONFIRMADA',
        fecha=date.today(), total_declarado=100,
    )
    return FacturaItem.objects.create(
        factura=factura, descripcion='Vehículo', cantidad=1, precio_unitario=100,
    )


class AvanzarEstadoEmbarqueTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('admin', 'a@a.com', 'x')
        self.client.force_login(self.user)
        self.embarque = Embarque.objects.create(
            referencia_interna='E-1', bl_numero='BL-1', estado=Embarque.Estado.PROGRAMADO,
        )

    def _post_estado(self, estado):
        return self.client.post(
            reverse('avanzar_estado_embarque', args=[self.embarque.pk]),
            {'estado': estado, 'nota': ''},
        )

    def test_salto_invalido_no_cambia_estado(self):
        self._post_estado(Embarque.Estado.RECIBIDO.value)
        self.embarque.refresh_from_db()
        self.assertEqual(self.embarque.estado, Embarque.Estado.PROGRAMADO.value)

    def test_cancelado_no_se_avanza_de_forma_generica(self):
        self._post_estado(Embarque.Estado.CANCELADO.value)
        self.embarque.refresh_from_db()
        self.assertEqual(self.embarque.estado, Embarque.Estado.PROGRAMADO.value)

    def test_cerrado_no_se_avanza_de_forma_generica(self):
        # RECIBIDO -> CERRADO debe ir por `ejecutar_cierre()`, no por el avance genérico.
        self.embarque.estado = Embarque.Estado.RECIBIDO
        self.embarque.fecha_recepcion = date.today()
        self.embarque.save(update_fields=['estado', 'fecha_recepcion'])
        self._post_estado(Embarque.Estado.CERRADO.value)
        self.embarque.refresh_from_db()
        self.assertEqual(self.embarque.estado, Embarque.Estado.RECIBIDO.value)

    def test_programado_a_embarcado_con_items(self):
        proveedor = _proveedor()
        contenedor = EmbarqueContenedor.objects.create(embarque=self.embarque, numero='C-1')
        EmbarqueItem.objects.create(
            embarque=self.embarque,
            factura_item=_factura_item(proveedor),
            contenedor=contenedor,
            cantidad=1,
        )
        self.embarque.fecha_embarque = date.today()
        self.embarque.save(update_fields=['fecha_embarque'])

        self._post_estado(Embarque.Estado.EMBARCADO.value)
        self.embarque.refresh_from_db()
        self.assertEqual(self.embarque.estado, Embarque.Estado.EMBARCADO.value)
        # Queda registrado en el historial de estados.
        self.assertTrue(self.embarque.historial.filter(estado_nuevo=Embarque.Estado.EMBARCADO.value).exists())

    def test_sin_items_no_avanza_a_embarcado(self):
        self.embarque.fecha_embarque = date.today()
        self.embarque.save(update_fields=['fecha_embarque'])
        self._post_estado(Embarque.Estado.EMBARCADO.value)
        self.embarque.refresh_from_db()
        self.assertEqual(self.embarque.estado, Embarque.Estado.PROGRAMADO.value)

    def test_requiere_autenticacion(self):
        self.client.logout()
        response = self._post_estado(Embarque.Estado.EMBARCADO.value)
        self.assertEqual(response.status_code, 302)
        self.embarque.refresh_from_db()
        self.assertEqual(self.embarque.estado, Embarque.Estado.PROGRAMADO.value)


class DespachoAduanaEmbarqueTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('admin-despacho', 'a@a.com', 'x')
        self.client.force_login(self.user)
        self.embarque = Embarque.objects.create(
            referencia_interna='E-DESP-1', bl_numero='BL-DESP-1',
            estado=Embarque.Estado.EN_ADUANA.value, bl_liberado=True,
        )

    def _post_despacho(self, **overrides):
        datos = {
            'nro_despacho': 'DESP-UIDEMO-001',
            'fecha_oficializacion': date.today().isoformat(),
            'aduana': 'ASUNCION',
            'despachante': 'Despachante prueba',
            'canal': DespachoAduana.Canal.VERDE,
            'observaciones': '',
        }
        datos.update(overrides)
        return self.client.post(
            reverse('guardar_despacho_embarque', args=[self.embarque.pk]),
            datos,
        )

    def test_sin_despacho_no_avanza_a_nacionalizado(self):
        respuesta = self.client.post(
            reverse('avanzar_estado_embarque', args=[self.embarque.pk]),
            {'estado': Embarque.Estado.NACIONALIZADO.value, 'nota': ''},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.embarque.refresh_from_db()
        self.assertEqual(self.embarque.estado, Embarque.Estado.EN_ADUANA.value)
        self.assertFalse(hasattr(self.embarque, 'despacho'))

    def test_form_crea_despacho_y_habilita_nacionalizado(self):
        respuesta = self._post_despacho()
        self.assertEqual(respuesta.status_code, 302)

        despacho = DespachoAduana.objects.get(embarque=self.embarque)
        self.assertEqual(despacho.nro_despacho, 'DESP-UIDEMO-001')
        self.assertIsNotNone(despacho.fecha_oficializacion)

        respuesta = self.client.post(
            reverse('avanzar_estado_embarque', args=[self.embarque.pk]),
            {'estado': Embarque.Estado.NACIONALIZADO.value, 'nota': ''},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.embarque.refresh_from_db()
        self.assertEqual(self.embarque.estado, Embarque.Estado.NACIONALIZADO.value)

    def test_segundo_guardado_actualiza_sin_duplicar(self):
        self._post_despacho()
        self._post_despacho(nro_despacho='DESP-UIDEMO-002')

        self.assertEqual(DespachoAduana.objects.filter(embarque=self.embarque).count(), 1)
        self.assertEqual(
            DespachoAduana.objects.get(embarque=self.embarque).nro_despacho,
            'DESP-UIDEMO-002',
        )

    def test_form_exige_numero_y_fecha(self):
        respuesta = self._post_despacho(nro_despacho='', fecha_oficializacion='')
        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(DespachoAduana.objects.filter(embarque=self.embarque).exists())

    def test_usuario_sin_permiso_no_puede_guardar(self):
        usuario = User.objects.create_user('sin-permiso-despacho', password='x')
        self.client.force_login(usuario)

        respuesta = self._post_despacho()

        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(DespachoAduana.objects.filter(embarque=self.embarque).exists())


class ChasisSinVehiculoTests(TestCase):
    """Barreras de defensa para líneas con chasis pero sin vehículo vinculado."""

    def setUp(self):
        self.proveedor = Proveedor.objects.create(
            nombre='Proveedor', razon_social='Proveedor SA', tipo_persona='JURIDICA',
        )
        self.vehiculo = Vehiculo.objects.create(
            nombre='Vehículo prueba',
            codigo_chasis='KMHUDM20260000001',
            **{'año': 2026},
            costo_compra=Decimal('0.00'),
        )
        self.factura = FacturaComercial.objects.create(
            proveedor=self.proveedor, numero='F-CH-1', fecha=date.today(),
            moneda='USD', total_declarado=Decimal('100.00'),
        )
        self.factura_item = FacturaItem.objects.create(
            factura=self.factura, descripcion='Vehículo', cantidad=1,
            precio_unitario=Decimal('100.00'), vehiculo=self.vehiculo,
            chasis='KMHUDM20260000001',
        )
        self.embarque = Embarque.objects.create(
            referencia_interna='E-CH-1', bl_numero='BL-CH-1',
            estado=Embarque.Estado.PROGRAMADO.value,
            fecha_embarque=date.today(),
        )
        self.contenedor = EmbarqueContenedor.objects.create(
            embarque=self.embarque, numero='C-CH-1',
        )
        self.item = EmbarqueItem.objects.create(
            embarque=self.embarque, factura_item=self.factura_item,
            contenedor=self.contenedor, cantidad=1,
            chasis_bl='KMHUDM20260000001', costo_prorrateado=Decimal('10.00'),
        )
        self.embarque.gastos_prorrateados = True
        self.embarque.save(update_fields=['gastos_prorrateados'])

    def test_chasis_verificado_es_falso_sin_vehiculo(self):
        item = EmbarqueItem(
            embarque=self.embarque, contenedor=self.contenedor, cantidad=1,
        )
        item.factura_item = FacturaItem(
            descripcion='Huérfano', chasis='KMHUDM20260000001',
        )
        self.assertFalse(item.chasis_verificado)

    @patch.object(Embarque, '_items_chasis_sin_vehiculo')
    def test_validar_embarcado_bloquea(self, huerfanos):
        huerfanos.return_value = [
            SimpleNamespace(factura_item=SimpleNamespace(descripcion='Huérfano'))
        ]
        with self.assertRaises(TransicionInvalida) as ctx:
            self.embarque.validar_embarcado()
        self.assertIn('sin vehículo vinculado', str(ctx.exception))

    @patch.object(Embarque, '_items_chasis_sin_vehiculo')
    def test_validar_cerrado_bloquea(self, huerfanos):
        huerfanos.return_value = [
            SimpleNamespace(factura_item=SimpleNamespace(descripcion='Huérfano'))
        ]
        with self.assertRaises(TransicionInvalida) as ctx:
            self.embarque.validar_cerrado()
        self.assertIn('sin vehículo vinculado', str(ctx.exception))

    @patch.object(Embarque, '_items_chasis_sin_vehiculo')
    def test_previsualizar_cierre_bloquea(self, huerfanos):
        self.embarque.estado = Embarque.Estado.RECIBIDO
        self.embarque.fecha_recepcion = date.today()
        self.embarque.save(update_fields=['estado', 'fecha_recepcion'])
        huerfanos.return_value = [
            SimpleNamespace(factura_item=SimpleNamespace(descripcion='Huérfano'))
        ]

        resultado = previsualizar_cierre(self.embarque)

        self.assertFalse(resultado.ok)
        self.assertTrue(
            any('sin vehículo vinculado' in bloqueo for bloqueo in resultado.bloqueos)
        )
