"""
Tests del mapeador ``kude_factura``: de la factura registrada y de un pedido
sin número a los dataclasses que consume ``kude_pdf``.

Se verifica que el documento resume los datos de la empresa, el punto de
expedición, el cliente e los ítems, y que las leyendas alertan sobre la
validez del documento.
"""

from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from clientes_pedidos.models import Cliente, ItemPedido, Pedido
from seguridad_usuarios.models import Empleado

from .kude_factura import (
    LEYENDA_BORRADOR,
    LEYENDA_CDC_LOCAL,
    logo_bytes,
    documento_borrador_desde_pedido,
    documento_desde_factura,
)
from .models import Empresa, Factura, Moneda, PuntoExpedicion, Sucursal, TasaCambio

ACTIVIDADES = [
    'COMERCIO AL POR MENOR DE BICICLETAS',
    'COMERCIO AL POR MENOR DE EQUIPOS DE TELECOMUNICACIONES',
]


class BaseMapeoTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(
            nombre='SKPY', ruc='4040174-0',
            direccion='Avda. Dematei 355', telefono='0985881703',
            email='christianfleitas97@gmail.com',
            actividades_economicas='\n'.join(ACTIVIDADES),
        )
        self.sucursal = Sucursal.objects.create(
            empresa=self.empresa, nombre='Matriz', activa=True)
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal, nombre='Punto Matriz',
            timbrado='16012519', establecimiento='001', punto_expedicion='001',
            inicio_vigencia=date(2020, 1, 1))
        self.cliente = Cliente.objects.create(
            nombre='Juan', apellidos='Ferreira', documento_identidad='1234567',
            direccion='Rivadavia 125', telefono='0971909001')
        self.empleado = Empleado.objects.create(
            nombre='Vendedor', documento_identidad='1')
        self.pedido = Pedido.objects.create(cliente=self.cliente, tipo='venta')
        self._sec = 0

    def _factura(self, **kwargs):
        self._sec += 1
        datos = {
            'cliente': self.cliente,
            'sucursal': self.sucursal,
            'empleado': self.empleado,
            'numero_factura': f'16012519-001-001-{self._sec:010d}',
            'punto_expedicion': self.punto,
            'timbrado': '16012519',
            'establecimiento': '001',
            'punto': '001',
            'secuencia': self._sec,
            'pedido': self.pedido,
            'subtotal': Decimal('145965.45'),
            'iva': Decimal('14596.55'),
            'total': Decimal('160562.00'),
            'saldo_pendiente': Decimal('0.00'),
            'estado': 'COBRADA',
        }
        datos.update(kwargs)
        factura = Factura.objects.create(**datos)
        factura.generar_cdc()
        factura.save(update_fields=['cdc'])
        return factura

    def _tasa(self):
        return TasaCambio.objects.create(
            moneda_origen='USD', moneda_destino='PYG', valor='6244.03',
            fecha=date.today())


class EmisorReceptorTests(BaseMapeoTests):
    def test_el_emisor_tiene_los_datos_de_la_empresa_y_el_punto(self):
        self.punto.inicio_vigencia = date(2020, 11, 10)
        self.punto.save()
        doc = documento_desde_factura(self._factura())

        self.assertEqual(doc.emisor.razon_social, 'SKPY')
        self.assertEqual(doc.emisor.ruc, '4040174-0')
        self.assertEqual(doc.emisor.timbrado, '16012519')
        self.assertEqual(doc.emisor.inicio_vigencia, date(2020, 11, 10))
        self.assertEqual(doc.emisor.direccion, 'Avda. Dematei 355')
        self.assertEqual(doc.emisor.telefono, '0985881703')
        self.assertEqual(doc.emisor.email, 'christianfleitas97@gmail.com')

    def test_las_actividades_economicas_se_leen_una_por_linea(self):
        doc = documento_desde_factura(self._factura())
        self.assertEqual(list(doc.emisor.actividades_economicas), ACTIVIDADES)

    def test_el_logo_se_pasa_en_bytes(self):
        doc = documento_desde_factura(self._factura())
        self.assertIsInstance(doc.emisor.logo, (bytes, bytearray))
        self.assertTrue(doc.emisor.logo.startswith(b'\x89PNG'))

    def test_el_receptor_prefiere_la_razon_social_del_cliente(self):
        self.cliente.razon_social = 'Empresa Del Cliente S.A.'
        self.cliente.save()
        doc = documento_desde_factura(self._factura())
        self.assertEqual(doc.receptor.razon_social, 'Empresa Del Cliente S.A.')

    def test_el_receptor_sin_razon_social_usa_nombre_y_apellido(self):
        doc = documento_desde_factura(self._factura())
        self.assertEqual(doc.receptor.razon_social, 'Juan Ferreira')

    def test_el_receptor_lleva_ruc_o_documento_de_identidad(self):
        doc = documento_desde_factura(self._factura())
        self.assertEqual(doc.receptor.documento, '1234567')  # sin RUC
        self.cliente.ruc = '7654321-8'
        self.cliente.save()
        doc = documento_desde_factura(self._factura())
        self.assertEqual(doc.receptor.documento, '7654321-8')

    def test_el_numero_y_la_fecha_de_la_factura(self):
        factura = self._factura()
        doc = documento_desde_factura(factura)
        self.assertEqual(doc.numero, factura.numero_completo)
        self.assertEqual(doc.fecha_emision, timezone.localtime(factura.fecha_emision))

    def test_el_tipo_de_documento_segun_el_tipo_factura(self):
        self.assertEqual(documento_desde_factura(self._factura()).tipo, 'Factura electrónica')
        doc = documento_desde_factura(self._factura(tipo_factura='AFE'))
        self.assertEqual(doc.tipo, 'Autofactura electrónica')
        doc = documento_desde_factura(self._factura(tipo_factura='NOTA_CREDITO'))
        self.assertEqual(doc.tipo, 'Nota de crédito electrónica')

    def test_el_cdc_de_la_factura_se_informa_y_marca_cdc_local(self):
        doc = documento_desde_factura(self._factura())
        self.assertEqual(len(doc.cdc), 44)
        self.assertIn(LEYENDA_CDC_LOCAL, doc.leyendas)

    def test_sin_pedido_la_factura_no_se_puede_mapear(self):
        with self.assertRaises(ValidationError):
            documento_desde_factura(self._factura(pedido=None))


class TotalesDesdeFacturaTests(BaseMapeoTests):
    def _item(self, precio, tasa=10):
        return ItemPedido.objects.create(
            pedido=self.pedido, tipo_producto='repuesto', repuesto=None,
            cantidad=1, precio_unitario=Decimal(precio), tasa_iva=tasa)

    def test_los_totales_del_registro_se_usan_si_no_coinciden_con_los_items(self):
        # Los ítems suman 160.562,40 y la factura dice 160.562,00: el
        # KuDE imprime los importes del registro (PYG => 0 decimales).
        self._item('160562.40')
        factura = self._factura()

        t = documento_desde_factura(factura).totales()

        self.assertEqual(t.total_operacion, Decimal('160562'))
        self.assertEqual(t.gravadas10, Decimal('160562'))
        self.assertEqual(t.iva10, Decimal('14597'))
        self.assertEqual(t.total_iva, Decimal('14597'))

    def test_si_la_suma_de_items_equivale_a_la_factura_no_hay_override(self):
        self._item('160562.00')
        factura = self._factura()

        doc = documento_desde_factura(factura)

        self.assertIsNone(doc.totales_override)
        self.assertEqual(doc.totales().total_operacion, Decimal('160562'))


class ItemsTests(BaseMapeoTests):
    def test_los_items_de_los_repuestos_mapean_codigo_y_descripcion(self):
        from inventario.models import Repuesto

        repo = Repuesto.objects.create(
            nombre='Bomba Central de Freno', codigo_repuesto='58510-4H000',
            codigo_oem='', fabricante='SIN', stock_actual=5)
        ItemPedido.objects.create(
            pedido=self.pedido, tipo_producto='repuesto', repuesto=repo,
            cantidad=1, precio_unitario=Decimal('160562.40'), tasa_iva=10)

        doc = documento_desde_factura(self._factura())

        self.assertEqual(doc.items[0].codigo, '58510-4H000')
        self.assertIn('Bomba Central de Freno', doc.items[0].descripcion)
        self.assertEqual(doc.items[0].precio_unitario, Decimal('160562.40'))
        self.assertEqual(doc.items[0].tasa_iva, 10)

    def test_los_items_de_los_vehiculos_mapean_vin_y_anio(self):
        from inventario.models import Vehiculo

        vehiculo = Vehiculo.objects.create(
            nombre='Hyundai Tucson', año=2024,
            codigo_chasis='1HGCM82633A004352', nro_motor='SRV123',
            costo_compra='500000', estado='disponible')
        ItemPedido.objects.create(
            pedido=self.pedido, tipo_producto='vehiculo', vehiculo=vehiculo,
            cantidad=1, precio_unitario=Decimal('160562.40'), tasa_iva=10)

        doc = documento_desde_factura(self._factura())

        self.assertEqual(doc.items[0].codigo, '1HGCM82633A004352')
        descripcion = doc.items[0].descripcion
        self.assertIn('Hyundai Tucson', descripcion)
        self.assertIn('2024', descripcion)
        self.assertIn('VIN 1HGCM82633A004352', descripcion)


class MonedaTests(BaseMapeoTests):
    def test_la_factura_en_guarani_no_lleva_tipo_de_cambio(self):
        doc = documento_desde_factura(self._factura(tipo_cambio=self._tasa()))

        self.assertEqual(doc.moneda, 'Guaraní')
        self.assertIsNone(doc.tipo_cambio)
        self.assertEqual(doc.decimales, 0)

    def test_la_factura_en_dolar_lleva_nombre_y_tipo_de_cambio(self):
        usd = Moneda.objects.get(codigo='USD')
        doc = documento_desde_factura(self._factura(moneda=usd, tipo_cambio=self._tasa()))

        self.assertEqual(doc.moneda, 'Dólar Estadounidense')
        self.assertEqual(doc.tipo_cambio, Decimal('6244.03'))
        self.assertEqual(doc.decimales, 2)

    def test_la_factura_sin_moneda_lleva_guaranies(self):
        doc = documento_desde_factura(self._factura(moneda=None))
        self.assertEqual(doc.moneda, 'Guaraní')


class BorradorTests(BaseMapeoTests):
    def test_el_borrador_tiene_numero_y_marca_borrador(self):
        doc = documento_borrador_desde_pedido(self.pedido)
        self.assertEqual(doc.numero, f'BORRADOR - Pedido #{self.pedido.pk}')
        self.assertIn(LEYENDA_BORRADOR, doc.leyendas)

    def test_el_borrador_no_tiene_cdc(self):
        self.assertEqual(documento_borrador_desde_pedido(self.pedido).cdc, '')

    def test_el_borrador_lleva_el_punto_resuelto_como_timbrado(self):
        doc = documento_borrador_desde_pedido(self.pedido)
        self.assertEqual(doc.emisor.timbrado, '16012519')
        self.assertEqual(doc.emisor.razon_social, 'SKPY')
        self.assertEqual(doc.emisor.inicio_vigencia, date(2020, 1, 1))

    def test_el_borrador_muestra_los_items_del_pedido(self):
        ItemPedido.objects.create(
            pedido=self.pedido, tipo_producto='repuesto', repuesto=None,
            cantidad=1, precio_unitario=Decimal('10000.00'), tasa_iva=10)
        doc = documento_borrador_desde_pedido(self.pedido)
        self.assertEqual(len(doc.items), 1)
        self.assertTrue(doc.items[0].codigo.startswith('ITEM-'))
        self.assertEqual(doc.items[0].tasa_iva, 10)

    def test_el_borrador_es_tipo_factura_electronica(self):
        doc = documento_borrador_desde_pedido(self.pedido)
        self.assertEqual(doc.tipo, 'Factura electrónica')

    def test_sin_punto_activo_el_borrador_usa_el_punto_vacio(self):
        PuntoExpedicion.objects.all().delete()
        doc = documento_borrador_desde_pedido(self.pedido)
        self.assertEqual(doc.emisor.timbrado, '')
        self.assertEqual(doc.emisor.razon_social, 'SKPY')


class LogoTests(TestCase):
    def test_logo_sin_archivo_de_empresa_devuelve_el_de_sistema(self):
        logo = logo_bytes()
        self.assertIsNotNone(logo)
        self.assertTrue(logo.startswith(b'\x89PNG'))

    def test_logo_de_archivo_inexistente_devuelve_el_de_sistema(self):
        empresa = Empresa.objects.create(nombre='Mock')
        empresa.logo.name = 'logos/mock.png'
        self.assertIsNotNone(logo_bytes(empresa))
