"""
Tests del informe de estado de la empresa (A8):
`reporte_empresa` — clientes, sucursales, empleados activos, vehículos,
pedidos, facturas y cobros, con filtro de periodo opcional.
"""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from clientes_pedidos.models import Cliente, Pedido
from configuraciones_maestras.models import Empresa, Factura, PuntoExpedicion, Sucursal
from configuraciones_maestras.test_utils_csv import afirmar_csv_excel
from inventario.models import Vehiculo
from seguridad_usuarios.models import Empleado

User = get_user_model()


class ReporteEmpresaTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='adminemp',
            email='adminemp@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)
        self.empresa = Empresa.objects.create(nombre='Empresa de Prueba', ruc='10101001')
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa,
            nombre='Punto A',
            timbrado='001',
            establecimiento='001',
            punto_expedicion='001',
        )
        self.sucursal = Sucursal.objects.create(nombre='Sucursal A')
        self.cliente = Cliente.objects.create(nombre='Cliente de Prueba', documento_identidad='123456')
        self.empleado = Empleado.objects.create(nombre='Empleado de Prueba', sucursal=self.sucursal)
        self.vehiculo = Vehiculo.objects.create(
            nombre='Vehículo de Prueba',
            año=2023,
            codigo_chasis='1HGCM82633A002222',
        )
        self.pedido = Pedido.objects.create(
            cliente=self.cliente, sucursal=self.sucursal, monto_total=Decimal('500.00'),
        )
        self.factura = Factura.objects.create(
            cliente=self.cliente,
            sucursal=self.sucursal,
            empleado=self.empleado,
            numero_factura='001-001-001-00000001',
            punto_expedicion=self.punto,
            timbrado=self.punto.timbrado,
            establecimiento=self.punto.establecimiento,
            punto=self.punto.punto_expedicion,
            secuencia=1,
            total=Decimal('500.00'),
            saldo_pendiente=Decimal('300.00'),
            estado='COBRADA',
        )

    def test_reporte_empresa_muestra_resumen(self):
        response = self.client.get(reverse('reporte_empresa'))
        self.assertEqual(response.status_code, 200)
        ctx = response.context
        self.assertEqual(ctx['total_clientes'], 1)
        self.assertEqual(ctx['total_sucursales'], 1)
        self.assertEqual(ctx['empleados_activos'], 1)
        self.assertEqual(ctx['total_vehiculos'], 1)
        self.assertEqual(ctx['total_pedidos'], 1)
        self.assertEqual(ctx['total_facturas'], 1)
        self.assertEqual(ctx['total_facturado'], Decimal('500.00'))
        self.assertIn(self.pedido, ctx['pedidos_recientes'])
        self.assertIn(self.factura, ctx['facturas_recientes'])

    def test_reporte_empresa_filtra_por_periodo(self):
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        response = self.client.get(reverse('reporte_empresa'), {'fecha_hasta': yesterday})
        self.assertEqual(response.context['total_pedidos'], 0)
        self.assertEqual(response.context['total_facturas'], 0)


class ReporteEmpresaPdfTests(ReporteEmpresaTests):
    """La exportación a PDF del informe de empresa responde con attachment."""

    def test_exportar_reporte_empresa_pdf(self):
        response = self.client.get(reverse('exportar_reporte_empresa_pdf'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn('filename="reporte_empresa.pdf"', response['Content-Disposition'])


class ReporteEmpresaCsvTests(ReporteEmpresaTests):
    """La exportación a CSV respeta los filtros y la cabecera estándar."""

    def test_exportar_reporte_empresa_csv(self):
        response = self.client.get(reverse('exportar_reporte_empresa_csv'))

        self.assertEqual(response.status_code, 200)
        contenido = afirmar_csv_excel(
            self, response, 'reporte_empresa.csv', 'Cliente de Prueba',
            documento='Estado de la empresa')
        self.assertIn('Clientes;1\r\n', contenido)
        self.assertIn('Pedidos recientes', contenido)
        self.assertIn('Facturas recientes', contenido)
        self.assertIn('001-001-001-00000001', contenido)

    def test_exportar_reporte_empresa_csv_respeta_filtro_de_periodo(self):
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        response = self.client.get(
            reverse('exportar_reporte_empresa_csv'), {'fecha_hasta': yesterday})

        self.assertEqual(response.status_code, 200)
        contenido = afirmar_csv_excel(
            self, response, documento='Estado de la empresa')
        self.assertIn('Pedidos;0\r\n', contenido)
        self.assertIn('Facturas;0\r\n', contenido)
        self.assertNotIn('001-001-001-00000001', contenido)
