from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from compras.models import FacturaComercial, FacturaItem
from configuraciones_maestras.models import Proveedor
from importaciones.models import Embarque


class CargarFacturasEmbarquesPruebaTests(TestCase):
    def setUp(self):
        self.proveedor = Proveedor.objects.create(
            tipo_persona='JURIDICA', razon_social='Proveedor', nombre='Proveedor',
        )

    def _crear_embarque(self, **kwargs):
        datos = {'referencia_interna': 'E-PRUEBA', 'bl_numero': 'BL-1'}
        datos.update(kwargs)
        return Embarque.objects.create(**datos)

    def test_crea_factura_y_item_por_embarque(self):
        embarque = self._crear_embarque()

        out = StringIO()
        call_command(
            'cargar_facturas_embarques_prueba',
            proveedor_id=self.proveedor.pk,
            confirmar=True,
            stdout=out,
        )

        factura = FacturaComercial.objects.get(proveedor=self.proveedor, numero=f'PRUEBA-E{embarque.pk}-01')
        self.assertEqual(factura.moneda, 'USD')
        self.assertEqual(factura.total_declarado, factura.total_items)
        self.assertEqual(factura.diferencia_total, 0)
        self.assertEqual(factura.estado, FacturaComercial.Estado.CONFIRMADA)
        self.assertEqual(factura.items.count(), 1)
        item = factura.items.first()
        self.assertIsNone(item.vehiculo)
        self.assertIsNone(item.repuesto)
        self.assertEqual(item.chasis, '')
        # No toca el embarque.
        embarque.refresh_from_db()
        self.assertEqual(embarque.items.count(), 0)

    def test_es_idempotente(self):
        embarque = self._crear_embarque()
        call_command('cargar_facturas_embarques_prueba', proveedor_id=self.proveedor.pk, stdout=StringIO())
        call_command('cargar_facturas_embarques_prueba', proveedor_id=self.proveedor.pk, stdout=StringIO())

        self.assertEqual(
            FacturaComercial.objects.filter(proveedor=self.proveedor, numero=f'PRUEBA-E{embarque.pk}-01').count(), 1
        )
        self.assertEqual(FacturaItem.objects.count(), 1)

    def test_dry_run_no_escribe(self):
        self._crear_embarque()
        call_command('cargar_facturas_embarques_prueba', proveedor_id=self.proveedor.pk, dry_run=True, stdout=StringIO())
        self.assertEqual(FacturaComercial.objects.count(), 0)

    def test_sin_items_no_inventa_producto(self):
        embarque = self._crear_embarque()
        call_command('cargar_facturas_embarques_prueba', proveedor_id=self.proveedor.pk, stdout=StringIO())
        factura = FacturaComercial.objects.get(proveedor=self.proveedor, numero=f'PRUEBA-E{embarque.pk}-01')
        item = factura.items.first()
        self.assertFalse(item.embarque_items.exists())
