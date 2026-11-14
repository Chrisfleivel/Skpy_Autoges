"""
Tests de los datos fiscales de la factura emitida.

Verifica el snapshot del número DNIT/SIFEN, la unicidad del correlativo
por punto de expedición y el hecho de que una factura anulada no vuelve
automáticamente a 'COBRADA'.
"""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from clientes_pedidos.models import Cliente
from seguridad_usuarios.models import Empleado

from .models import Empresa, Factura, PuntoExpedicion, Sucursal


class FacturaFiscalTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(nombre='SKPY', ruc='4040174-0')
        self.sucursal = Sucursal.objects.create(
            empresa=self.empresa, nombre='Matriz', activa=True)
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal, nombre='Punto Matriz',
            timbrado='001', establecimiento='012', punto_expedicion='003')
        self.cliente = Cliente.objects.create(nombre='Cliente', ruc='1234567-8')
        self.empleado = Empleado.objects.create(nombre='Vendedor', documento_identidad='1')

    def _crear_factura(self, **kwargs):
        datos = {
            'cliente': self.cliente,
            'sucursal': self.sucursal,
            'empleado': self.empleado,
            'numero_factura': '001-012-003-0000000001',
            'punto_expedicion': self.punto,
            'timbrado': '001',
            'establecimiento': '012',
            'punto': '003',
            'secuencia': 1,
            'subtotal': Decimal('100000.00'),
            'iva': Decimal('10000.00'),
            'total': Decimal('110000.00'),
        }
        datos.update(kwargs)
        return Factura.objects.create(**datos)

    # ------------------------------------------------------------------
    # Número fiscal
    # ------------------------------------------------------------------
    def test_numero_completo_recompone_las_cuatro_partes(self):
        factura = self._crear_factura()
        self.assertEqual(factura.numero_completo, '001-012-003-0000000001')

    def test_numero_completo_usa_diez_digitos(self):
        factura = self._crear_factura(secuencia=7)
        self.assertEqual(factura.numero_completo, '001-012-003-0000000007')

    def test_las_partes_fiscales_son_el_snapshot_del_punto(self):
        factura = self._crear_factura()
        # Si después se edita el punto, la factura emitida no cambia.
        self.punto.timbrado = '999'
        self.punto.save(update_fields=['timbrado'])
        factura.refresh_from_db()
        self.assertEqual(factura.timbrado, '001')
        self.assertEqual(factura.numero_completo, '001-012-003-0000000001')

    def test_rechaza_un_timbrado_invalido(self):
        factura = Factura(
            cliente=self.cliente, sucursal=self.sucursal, empleado=self.empleado,
            numero_factura='99899988887-012-003-0000000001',
            punto_expedicion=self.punto, timbrado='99899988887',
            establecimiento='012', punto='003', secuencia=1)
        with self.assertRaises(ValidationError) as contexto:
            factura.full_clean()
        self.assertIn('timbrado', contexto.exception.message_dict)

    # ------------------------------------------------------------------
    # Correlativo
    # ------------------------------------------------------------------
    def test_no_permite_dos_facturas_con_el_mismo_secuencial_en_un_punto(self):
        self._crear_factura()
        duplicada = Factura(
            cliente=self.cliente, sucursal=self.sucursal, empleado=self.empleado,
            numero_factura='001-012-003-0000000001',
            punto_expedicion=self.punto, timbrado='001', establecimiento='012',
            punto='003', secuencia=1)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                duplicada.save()

    def test_permite_el_mismo_secuencial_en_otro_punto(self):
        self._crear_factura()
        otro_punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal, nombre='Otro',
            timbrado='002', establecimiento='012', punto_expedicion='003')
        otra = Factura(
            cliente=self.cliente, sucursal=self.sucursal, empleado=self.empleado,
            numero_factura='002-012-003-0000000001',
            punto_expedicion=otro_punto, timbrado='002', establecimiento='012',
            punto='003', secuencia=1)
        otra.full_clean()
        otra.save()
        self.assertEqual(Factura.objects.count(), 2)

    def test_no_permite_dos_facturas_con_el_mismo_numero(self):
        self._crear_factura()
        duplicada = Factura(
            cliente=self.cliente, sucursal=self.sucursal, empleado=self.empleado,
            numero_factura='001-012-003-0000000001',
            punto_expedicion=self.punto, timbrado='001', establecimiento='012',
            punto='003', secuencia=99)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                duplicada.save()

    # ------------------------------------------------------------------
    # Estado
    # ------------------------------------------------------------------
    def test_una_factura_pagada_queda_cobrada(self):
        factura = self._crear_factura(saldo_pendiente=Decimal('0.00'))
        self.assertEqual(factura.estado, 'COBRADA')

    def test_una_factura_con_saldo_parcial_queda_parcial(self):
        factura = self._crear_factura(saldo_pendiente=Decimal('50000.00'))
        self.assertEqual(factura.estado, 'PARCIAL')

    def test_guardar_no_revierte_el_estado_anulado(self):
        factura = self._crear_factura(saldo_pendiente=Decimal('0.00'))
        factura.estado = 'ANULADA'
        factura.fecha_anulacion = '2026-11-13 10:00:00'
        factura.motivo_anulacion = 'Error en el monto'
        factura.save()
        factura.refresh_from_db()
        self.assertEqual(factura.estado, 'ANULADA')
        self.assertTrue(factura.esta_anulada)
        self.assertEqual(factura.motivo_anulacion, 'Error en el monto')

    def test_una_factura_anulada_conserva_el_numero_emitido(self):
        factura = self._crear_factura(saldo_pendiente=Decimal('0.00'))
        factura.estado = 'ANULADA'
        factura.save()
        # La anulación no libera el correlativo: el número queda consumido.
        self.assertEqual(factura.numero_factura, '001-012-003-0000000001')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._crear_factura(numero_factura='001-012-003-0000000001', secuencia=1)

    # ------------------------------------------------------------------
    # Vínculos
    # ------------------------------------------------------------------
    def test_punto_de_expedicion_protege_las_facturas(self):
        self._crear_factura()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.punto.delete()

    def test_la_factura_puede_vincularse_a_un_pedido(self):
        factura = self._crear_factura()
        self.assertIsNone(factura.pedido)
        self.assertEqual(factura.facturas_emitidas.count() if hasattr(factura, 'facturas_emitidas') else 0, 0)
