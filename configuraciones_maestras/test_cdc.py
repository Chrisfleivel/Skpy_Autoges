"""
Tests del CDC (Código de Control) de la factura.

El CDC del SIFEN tiene 44 dígitos y se compone con datos que la factura ya
tiene: tipo de documento, RUC y DV del emisor, establecimiento, punto,
secuencial, fecha, código de seguridad y un dígito verificador módulo 11.

El número se compone localmente (todavía no lo asigna el SIFEN), pero tiene
que ser **estable**: regenerar el PDF no puede cambiar el CDC.
"""

from datetime import datetime, timezone as dt_timezone
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from clientes_pedidos.models import Cliente
from seguridad_usuarios.models import Empleado

from .models import Empresa, Factura, PuntoExpedicion, Sucursal

PESOS = (2, 3, 4, 5, 6, 7)


def digito_verificador(cadena):
    """Implementación independiente del DV módulo 11 del SIFEN."""
    suma = sum(int(ch) * PESOS[i % 6] for i, ch in enumerate(reversed(cadena)))
    dv = 11 - (suma % 11)
    return 0 if dv >= 10 else dv


class CDCFacturaTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(nombre='SKPY', ruc='4040174-0')
        self.sucursal = Sucursal.objects.create(
            empresa=self.empresa, nombre='Matriz', activa=True)
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal, nombre='Punto Matriz',
            timbrado='16012519', establecimiento='012', punto_expedicion='003')
        self.cliente = Cliente.objects.create(nombre='Cliente', ruc='1234567-8')
        self.empleado = Empleado.objects.create(nombre='Vendedor', documento_identidad='1')

    def _crear_factura(self, **kwargs):
        datos = {
            'cliente': self.cliente,
            'sucursal': self.sucursal,
            'empleado': self.empleado,
            'numero_factura': '16012519-012-003-0000000001',
            'punto_expedicion': self.punto,
            'timbrado': '16012519',
            'establecimiento': '012',
            'punto': '003',
            'secuencia': 1,
            'subtotal': Decimal('100000.00'),
            'iva': Decimal('9090.91'),
            'total': Decimal('109090.91'),
            'fecha_emision': datetime(2026, 11, 20, 12, 0, tzinfo=dt_timezone.utc),
        }
        datos.update(kwargs)
        return Factura.objects.create(**datos)

    # ------------------------------------------------------------------
    def test_el_cdc_tiene_44_digitos(self):
        factura = self._crear_factura()
        cdc = factura.generar_cdc()
        self.assertEqual(len(cdc), 44)
        self.assertTrue(cdc.isdigit())

    def test_el_cdc_se_compone_con_la_estructura_del_sifen(self):
        factura = self._crear_factura()
        factura.cod_seguridad = '123456789'
        cdc = factura.generar_cdc()

        fecha = timezone.localtime(factura.fecha_emision).strftime('%Y%m%d')
        esperado = ''.join((
            '01',        # factura
            '04040174',  # RUC (rellenado a 8)
            '0',         # DV del RUC
            '012',       # establecimiento
            '003',       # punto de expedición
            '0000001',   # secuencial (7)
            '2',         # persona jurídica
            fecha,
            '1',         # emisión normal
            '123456789', # código de seguridad
        ))
        self.assertEqual(cdc[:43], esperado)

    def test_el_digito_verificador_es_valido(self):
        factura = self._crear_factura()
        cdc = factura.generar_cdc()
        self.assertEqual(int(cdc[-1]), digito_verificador(cdc[:43]))

    def test_el_cdc_es_reproducible(self):
        factura = self._crear_factura()
        primero = factura.generar_cdc()
        segundo = factura.generar_cdc()
        self.assertEqual(primero, segundo)

    def test_generar_el_cdc_completa_el_codigo_de_seguridad(self):
        factura = self._crear_factura(cod_seguridad='')
        factura.generar_cdc()
        self.assertEqual(len(factura.cod_seguridad), 9)
        self.assertIn(factura.cod_seguridad, factura.cdc)

    def test_el_cdc_cambia_con_el_secuencial(self):
        uno = self._crear_factura()
        dos = self._crear_factura(
            secuencia=2, numero_factura='16012519-012-003-0000000002')
        self.assertNotEqual(uno.generar_cdc(), dos.generar_cdc())

    def test_la_autofactura_usa_el_tipo_04(self):
        factura = self._crear_factura(tipo_factura='AFE')
        self.assertTrue(factura.generar_cdc().startswith('04'))

    def test_la_nota_de_credito_usa_el_tipo_05(self):
        factura = self._crear_factura(tipo_factura='NOTA_CREDITO')
        self.assertTrue(factura.generar_cdc().startswith('05'))

    def test_sin_ruc_del_emisor_no_se_genera_el_cdc(self):
        self.empresa.ruc = ''
        self.empresa.save(update_fields=['ruc'])
        factura = self._crear_factura()

        with self.assertRaises(ValidationError):
            factura.generar_cdc()

    def test_el_ruc_sin_digito_verificador_es_invalido(self):
        self.empresa.ruc = '4040174'
        self.empresa.save(update_fields=['ruc'])
        factura = self._crear_factura()

        with self.assertRaises(ValidationError):
            factura.generar_cdc()

    # ------------------------------------------------------------------
    # Timbrado ampliado (paso 2)
    # ------------------------------------------------------------------
    def test_el_timbrado_admite_ocho_digitos(self):
        self.punto.timbrado = '16012519'
        self.punto.full_clean()

    def test_el_timbrado_de_tres_digitos_sigue_valido(self):
        self.punto.timbrado = '001'
        self.punto.full_clean()

    def test_el_timbrado_de_once_digitos_es_invalido(self):
        self.punto.timbrado = '16012519001'
        with self.assertRaises(ValidationError) as contexto:
            self.punto.full_clean()
        self.assertIn('timbrado', contexto.exception.message_dict)

    def test_el_inicio_de_vigencia_es_opcional(self):
        self.assertIsNone(self.punto.inicio_vigencia)
        self.punto.inicio_vigencia = '2022-11-10'
        self.punto.full_clean()
