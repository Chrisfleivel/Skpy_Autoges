"""
Tests de la vista de detalle de sucursal: empleados, cajas, puntos de
expedición, depósitos y talleres, y la pestaña de actividad.

Reglas que fija este módulo:

- El detalle muestra solo lo de la sucursal que se consulta (no el de otras).
- Los conteos y totales del contexto son consistentes con los datos reales
  de ``Sucursal`` y sus relaciones (``empleados``, ``cajas_operativas``,
  ``puntos_expedicion``, ``deposito_set``, ``talleres``, ``facturas``,
  ``cobros``, ``pedidos``).
- Una sucursal sin datos muestra estados vacíos.
"""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from clientes_pedidos.models import Cliente
from configuraciones_maestras.models import (
    Cobro,
    Empresa,
    Factura,
    MedioPago,
    PuntoExpedicion,
    Sucursal,
)
from configuraciones_maestras.models import Caja as CajaLegacy
from cobranzas.models import Caja
from inventario.models import Deposito, Repuesto, StockRepuesto, Taller
from seguridad_usuarios.models import Empleado

User = get_user_model()


class DetalleSucursalViewTests(TestCase):
    """Detalle de una sucursal con datos de todas las secciones."""

    def setUp(self):
        self.user = User.objects.create_superuser(
            username='admin',
            email='admin@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)

        self.empresa = Empresa.objects.create(
            nombre='Empresa Matriz',
            ruc='10101001',
            telefono='1234',
            email='matriz@ejemplo.com',
            direccion='Calle Falsa 123',
        )
        self.sucursal = Sucursal.objects.create(
            empresa=self.empresa,
            nombre='Sucursal A',
            direccion='Av. Sur 100',
            telefono='555',
            email='a@ejemplo.com',
        )
        self.otra_sucursal = Sucursal.objects.create(nombre='Sucursal B')

        # Empleados: dos de la sucursal (uno inactivo), uno de otra sucursal.
        self.emp_juan = Empleado.objects.create(
            nombre='Juan Perez',
            documento_identidad='11111111',
            telefono='11111',
            email='juan@ejemplo.com',
            sucursal=self.sucursal,
        )
        self.emp_ana = Empleado.objects.create(
            nombre='Ana Gómez',
            sucursal=self.sucursal,
            estado=False,
        )
        self.emp_pedro = Empleado.objects.create(
            nombre='Pedro Vintage',
            sucursal=self.otra_sucursal,
        )

        # Caja operativa abierta con saldo registrado.
        self.caja = Caja.objects.create(
            sucursal=self.sucursal,
            nombre='Caja principal',
            tipo='EFECTIVO',
            estado='abierta',
            saldo_actual=Decimal('1500.00'),
        )

        # Punto de expedición de la sucursal.
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa,
            sucursal=self.sucursal,
            nombre='Punto A',
            timbrado='0001',
            establecimiento='001',
            punto_expedicion='002',
            secuencia_actual=5,
        )

        # Depósito con stock físico.
        self.repo = Repuesto.objects.create(
            nombre='Filtro de aceite',
            codigo_repuesto='FILTRO-A',
        )
        self.deposito = Deposito.objects.create(
            nombre='Depósito Sucursal A',
            codigo='DEP-A',
            ubicacion='Sucursal A',
            sucursal=self.sucursal,
        )
        StockRepuesto.objects.create(
            repuesto=self.repo, deposito=self.deposito, cantidad=7,
        )

        # Taller asociado.
        self.taller = Taller.objects.create(
            nombre='Taller Sucursal A',
            sucursal=self.sucursal,
        )

        # Factura y cobro de la sucursal para la pestaña de actividad.
        self.cliente = Cliente.objects.create(nombre='Cliente Sol')
        self.empleado_fact = Empleado.objects.create(
            nombre='Cajero', sucursal=self.sucursal,
        )
        self.medio_pago = MedioPago.objects.create(nombre='Efectivo')
        self.factura = Factura.objects.create(
            cliente=self.cliente,
            sucursal=self.sucursal,
            empleado=self.empleado_fact,
            numero_factura='001-001-001-00000001',
            timbrado=self.punto.timbrado,
            establecimiento=self.punto.establecimiento,
            punto=self.punto.punto_expedicion,
            secuencia=1,
            punto_expedicion=self.punto,
            total=Decimal('1000.00'),
            saldo_pendiente=Decimal('600.00'),
            estado='PENDIENTE',
        )
        # El Cobro apunta a la Caja maestra heredada (el detalle de la sucursal
        # usa las cajas operativas de cobranzas).
        self.caja_legacy = CajaLegacy.objects.create(
            sucursal=self.sucursal, nombre='Caja legacy',
        )
        self.cobro = Cobro.objects.create(
            factura=self.factura,
            cliente=self.cliente,
            sucursal=self.sucursal,
            caja=self.caja_legacy,
            empleado=self.empleado_fact,
            medio_pago=self.medio_pago,
            monto=Decimal('400.00'),
            estado='COBRADO',
        )

    def _detalle(self, sucursal):
        return self.client.get(reverse('detalle_sucursal', args=[sucursal.pk]))

    def test_el_detalle_devuelve_200_y_los_datos_de_la_sucursal(self):
        response = self._detalle(self.sucursal)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Sucursal A')
        self.assertContains(response, 'Sucursal de Empresa Matriz')

    def test_conteos_y_saldos_del_contexto(self):
        response = self._detalle(self.sucursal)
        ctx = response.context
        self.assertEqual(ctx['total_empleados'], 3)
        self.assertEqual(ctx['total_activos'], 2)
        self.assertEqual(ctx['total_inactivos'], 1)
        self.assertEqual(ctx['total_cajas'], 1)
        self.assertEqual(ctx['total_abiertas'], 1)
        self.assertEqual(ctx['total_cerradas'], 0)
        self.assertEqual(ctx['saldo_cajas'], Decimal('1500.00'))
        self.assertEqual(ctx['total_puntos'], 1)
        self.assertEqual(ctx['total_puntos_activos'], 1)
        self.assertEqual(ctx['total_talleres'], 1)
        self.assertEqual(ctx['total_talleres_activos'], 1)
        self.assertEqual(len(ctx['depositos']), 1)

    def test_solo_aparecen_los_datos_de_la_sucursal_consultada(self):
        response = self._detalle(self.sucursal)
        ctx = response.context
        self.assertEqual(
            {e.nombre for e in ctx['empleados']},
            {'Juan Perez', 'Ana Gómez', 'Cajero'},
        )
        self.assertNotContains(response, 'Pedro Vintage')
        self.assertEqual(ctx['cajas'].count(), 1)
        self.assertEqual(ctx['puntos'].count(), 1)
        self.assertEqual(ctx['talleres'].count(), 1)

    def test_detalle_de_la_otra_sucursal(self):
        response = self._detalle(self.otra_sucursal)
        self.assertEqual(response.status_code, 200)
        ctx = response.context
        self.assertEqual(ctx['empleados'][0].nombre, 'Pedro Vintage')
        self.assertEqual(ctx['total_empleados'], 1)
        self.assertNotContains(response, 'Juan Perez')

    def test_deposito_anotado_con_stock_fisico_y_repuestos(self):
        response = self._detalle(self.sucursal)
        deposito = response.context['depositos'][0]
        self.assertEqual(deposito.nombre, 'Depósito Sucursal A')
        self.assertEqual(deposito.total_fisico, 7)
        self.assertEqual(deposito.total_repuestos, 1)

    def test_actividad_facturacion_cobros_y_pedidos(self):
        response = self._detalle(self.sucursal)
        ctx = response.context
        self.assertEqual(ctx['total_facturado'], Decimal('1000.00'))
        self.assertEqual(ctx['total_saldo_pendiente'], Decimal('600.00'))
        self.assertEqual(ctx['total_cobrado'], Decimal('400.00'))
        self.assertIn(
            self.factura.numero_factura,
            [f.numero_factura for f in ctx['facturas']],
        )
        self.assertEqual(ctx['cobros'][0].monto, Decimal('400.00'))
        self.assertContains(response, 'Cliente Sol')

    def test_sucursal_vacia_muestra_estados_vacios(self):
        sucursal_vacia = Sucursal.objects.create(nombre='Sucursal Vacía')
        response = self._detalle(sucursal_vacia)
        self.assertEqual(response.status_code, 200)
        contenido = response.content.decode('utf-8')
        self.assertIn('no tiene empleados asignados', contenido)
        self.assertIn('no tiene cajas registradas', contenido)
        self.assertIn('no tiene puntos de expedición', contenido)
        self.assertIn('no tiene depósitos', contenido)
        self.assertIn('no tiene talleres', contenido)
        self.assertIn('No hay facturas emitidas', contenido)
        self.assertIn('No hay cobros registrados', contenido)

    def test_el_detalle_no_es_modificable_desde_aqui(self):
        """La página es de lectura: el formulario de edición está aparte."""
        response = self._detalle(self.sucursal)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('editar_sucursal', args=[self.sucursal.pk]))
