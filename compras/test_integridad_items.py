"""Regresiones: una línea con chasis debe estar vinculada a su vehículo."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from compras.forms import FacturaItemForm
from compras.models import FacturaComercial, FacturaItem, validar_item_con_vehiculo
from configuraciones_maestras.models import Proveedor
from core.models import TransicionInvalida
from inventario.models import Vehiculo


def _vehiculo(chasis):
    return Vehiculo.objects.create(
        nombre='Vehículo de prueba',
        codigo_chasis=chasis,
        **{'año': 2026},
        costo_compra=Decimal('0.00'),
    )


class FacturaItemIntegridadTests(TestCase):
    def setUp(self):
        self.proveedor = Proveedor.objects.create(
            nombre='Proveedor', razon_social='Proveedor SA', tipo_persona='JURIDICA',
        )
        self.factura = FacturaComercial.objects.create(
            proveedor=self.proveedor, numero='INT-1', fecha='2026-11-27',
            moneda='USD', total_declarado=Decimal('100.00'),
        )
        self.vehiculo = _vehiculo('KMHUDM20260000001')
        self.otro = _vehiculo('KNMUDM20260000002')

    def _datos_item(self, **overrides):
        datos = {
            'descripcion': 'Vehículo',
            'cantidad': '1',
            'precio_unitario': '100.00',
            'anio': '2026',
            'chasis': '',
            'motor': '',
            'peso_kg': '',
            'cbm': '',
        }
        datos.update(overrides)
        return datos

    def test_form_rechaza_chasis_sin_vehiculo(self):
        form = FacturaItemForm(self._datos_item(chasis='KMHUDM20260000001'))
        self.assertFalse(form.is_valid())
        self.assertIn('vehiculo', form.errors)

    def test_form_rechaza_chasis_distinto_del_vehiculo(self):
        form = FacturaItemForm(self._datos_item(
            vehiculo=self.vehiculo.pk,
            chasis='KNMUDM20260000002',
        ))
        self.assertFalse(form.is_valid())
        self.assertIn('chasis', form.errors)

    def test_form_normaliza_chasis(self):
        form = FacturaItemForm(self._datos_item(
            vehiculo=self.vehiculo.pk,
            chasis=' kmhu-dm20260000001 ',
        ))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['chasis'], 'KMHUDM20260000001')

    def test_model_clean_devuelve_error_por_campo(self):
        item = FacturaItem(
            factura=self.factura, descripcion='Vehículo', cantidad=1,
            precio_unitario=Decimal('100.00'), chasis='KMHUDM20260000001',
        )
        with self.assertRaises(ValidationError) as ctx:
            item.clean()
        self.assertIn('vehiculo', ctx.exception.message_dict)

    def test_no_se_puede_guardar_chasis_sin_vehiculo(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            FacturaItem.objects.create(
                factura=self.factura, descripcion='Vehículo', cantidad=1,
                precio_unitario=Decimal('100.00'), chasis='KMHUDM20260000001',
            )

    def test_confirmar_rechaza_chasis_distinto_del_vehiculo(self):
        FacturaItem.objects.create(
            factura=self.factura, descripcion='Vehículo', cantidad=1,
            precio_unitario=Decimal('100.00'), vehiculo=self.vehiculo,
            chasis='KNMUDM20260000002',
        )
        with self.assertRaises(TransicionInvalida) as ctx:
            self.factura.cambiar_estado(FacturaComercial.Estado.CONFIRMADA)
        self.assertIn('no coincide', str(ctx.exception))
        self.factura.refresh_from_db()
        self.assertEqual(self.factura.estado, FacturaComercial.Estado.BORRADOR)

    def test_confirmar_acepta_chasis_coincidente(self):
        FacturaItem.objects.create(
            factura=self.factura, descripcion='Vehículo', cantidad=1,
            precio_unitario=Decimal('100.00'), vehiculo=self.vehiculo,
            chasis='KMHUDM20260000001',
        )
        self.factura.cambiar_estado(FacturaComercial.Estado.CONFIRMADA)
        self.assertEqual(self.factura.estado, FacturaComercial.Estado.CONFIRMADA)

    def test_helper_no_da_errores_cuando_coincide(self):
        item = FacturaItem(
            factura=self.factura, descripcion='Vehículo', cantidad=1,
            precio_unitario=Decimal('100.00'), vehiculo=self.vehiculo,
            chasis='KMHUDM20260000001',
        )
        self.assertEqual(validar_item_con_vehiculo(item), {})
