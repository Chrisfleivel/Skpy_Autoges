"""
Tests de los informes de empleados:

- `reporte_empleados_por_sucursal` — empleados agrupados por sucursal con
  conteos activos/inactivos.
- `reporte_empleados_por_cargo` — empleados agrupados por cargo y
  departamento.
"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from configuraciones_maestras.models import Cargo, Departamento, Empresa, Sucursal
from seguridad_usuarios.models import Empleado

User = get_user_model()


class ReportesEmpleadosTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='adminseg',
            email='adminseg@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)
        self.empresa = Empresa.objects.create(nombre='Empresa')
        self.sucursal = Sucursal.objects.create(empresa=self.empresa, nombre='Sucursal A')
        self.departamento = Departamento.objects.create(nombre='Ventas')
        self.cargo = Cargo.objects.create(nombre='Vendedor', departamento=self.departamento)

        self.emp_juan = Empleado.objects.create(
            nombre='Juan', apellidos='Pérez', cargo=self.cargo, sucursal=self.sucursal,
        )
        self.emp_ana = Empleado.objects.create(
            nombre='Ana', apellidos='López', cargo=self.cargo, sucursal=self.sucursal, estado=False,
        )
        self.emp_pedro = Empleado.objects.create(
            nombre='Pedro', apellidos='Gómez', sucursal=None,
        )

    def test_reporte_empleados_por_sucursal(self):
        response = self.client.get(reverse('reporte_empleados_por_sucursal'))
        self.assertEqual(response.status_code, 200)
        grupos = response.context['grupos']
        sucursales = [g['sucursal'] for g in grupos]
        self.assertIn(self.sucursal, sucursales)
        grupo = next(g for g in grupos if g['sucursal'] == self.sucursal)
        self.assertEqual(grupo['total'], 2)
        self.assertEqual(grupo['activos'], 1)
        self.assertEqual(grupo['inactivos'], 1)
        self.assertIn(self.emp_juan, grupo['empleados'])
        self.assertIn(self.emp_ana, grupo['empleados'])

    def test_reporte_empleados_por_cargo(self):
        response = self.client.get(reverse('reporte_empleados_por_cargo'))
        self.assertEqual(response.status_code, 200)
        grupos = response.context['grupos']
        grupo = next(g for g in grupos if g['cargo'] == self.cargo)
        self.assertEqual(grupo['total'], 2)
        self.assertEqual({e.nombre for e in grupo['empleados']}, {'Juan', 'Ana'})


class ReportesEmpleadosPdfTests(ReportesEmpleadosTests):
    """Las exportaciones a PDF responden con un attachment PDF."""

    def _pdf(self, url_name, archivo):
        response = self.client.get(reverse(url_name))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn(f'filename="{archivo}"', response['Content-Disposition'])

    def test_exportar_empleados_por_sucursal_pdf(self):
        self._pdf('exportar_reporte_empleados_por_sucursal_pdf', 'reporte_empleados_por_sucursal.pdf')

    def test_exportar_empleados_por_cargo_pdf(self):
        self._pdf('exportar_reporte_empleados_por_cargo_pdf', 'reporte_empleados_por_cargo.pdf')
