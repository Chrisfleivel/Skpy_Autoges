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
from configuraciones_maestras.test_utils_csv import afirmar_csv_excel
from seguridad_usuarios.models import Empleado, Permiso, Rol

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


class ReportesEmpleadosCsvTests(ReportesEmpleadosTests):
    """Las exportaciones a CSV incluyen la cabecera estándar y los datos del informe."""

    def test_exportar_empleados_por_sucursal_csv(self):
        response = self.client.get(
            reverse('exportar_reporte_empleados_por_sucursal_csv'))

        self.assertEqual(response.status_code, 200)
        contenido = afirmar_csv_excel(
            self, response, 'reporte_empleados_por_sucursal.csv',
            'Juan Pérez', documento='Empleados por sucursal')
        self.assertIn('Resumen por sucursal', contenido)
        self.assertIn('Sucursal A;1;1;2\r\n', contenido)
        self.assertIn('Sin sucursal', contenido)
        self.assertIn('Inactivo', contenido)

    def test_exportar_empleados_por_cargo_csv(self):
        response = self.client.get(
            reverse('exportar_reporte_empleados_por_cargo_csv'))

        self.assertEqual(response.status_code, 200)
        contenido = afirmar_csv_excel(
            self, response, 'reporte_empleados_por_cargo.csv',
            'Pedro', documento='Empleados por cargo')
        self.assertIn('Resumen por cargo', contenido)
        self.assertIn('Vendedor;Ventas;1;1;2\r\n', contenido)
        self.assertIn('Sin cargo', contenido)


class BotonesInformesEmpleadosTests(TestCase):
    """Los accesos a los informes respetan los permisos calculados en la vista."""

    def _crear_usuario_con_permisos(self, username, *codenames):
        rol = Rol.objects.create(nombre=f'Rol {username}')
        for codename in codenames:
            permiso, _ = Permiso.objects.get_or_create(
                codename=codename,
                defaults={'nombre': codename.rsplit('.', 1)[-1]},
            )
            rol.permisos.add(permiso)
        usuario = User.objects.create_user(username=username, password='pass12345')
        usuario.perfil.roles.add(rol)
        return usuario

    def _lista_empleados(self, usuario):
        self.client.force_login(usuario)
        response = self.client.get(reverse('lista_empleados'))
        self.assertEqual(response.status_code, 200)
        return response

    def test_superusuario_ve_ambos_botones(self):
        usuario = User.objects.create_superuser(
            username='adminbotones', email='adminbotones@example.com', password='pass12345')
        response = self._lista_empleados(usuario)

        self.assertTrue(response.context['puede_reporte_empleados_por_sucursal'])
        self.assertTrue(response.context['puede_reporte_empleados_por_cargo'])
        self.assertContains(response, 'id="reporte-empleados-por-sucursal"')
        self.assertContains(response, 'id="reporte-empleados-por-cargo"')

    def test_usuario_solo_con_listar_no_ve_botones(self):
        usuario = self._crear_usuario_con_permisos(
            'solo_lista', 'seguridad_usuarios.listar_empleados')
        response = self._lista_empleados(usuario)

        self.assertFalse(response.context['puede_reporte_empleados_por_sucursal'])
        self.assertFalse(response.context['puede_reporte_empleados_por_cargo'])
        self.assertNotContains(response, 'id="reporte-empleados-por-sucursal"')
        self.assertNotContains(response, 'id="reporte-empleados-por-cargo"')

    def test_usuario_con_informe_por_sucursal_ve_solo_ese_boton(self):
        usuario = self._crear_usuario_con_permisos(
            'informe_sucursal', 'seguridad_usuarios.listar_empleados',
            'seguridad_usuarios.reporte_empleados_por_sucursal')
        response = self._lista_empleados(usuario)

        self.assertTrue(response.context['puede_reporte_empleados_por_sucursal'])
        self.assertFalse(response.context['puede_reporte_empleados_por_cargo'])
        self.assertContains(response, 'id="reporte-empleados-por-sucursal"')
        self.assertNotContains(response, 'id="reporte-empleados-por-cargo"')

    def test_usuario_con_informe_por_cargo_ve_solo_ese_boton(self):
        usuario = self._crear_usuario_con_permisos(
            'informe_cargo', 'seguridad_usuarios.listar_empleados',
            'seguridad_usuarios.reporte_empleados_por_cargo')
        response = self._lista_empleados(usuario)

        self.assertFalse(response.context['puede_reporte_empleados_por_sucursal'])
        self.assertTrue(response.context['puede_reporte_empleados_por_cargo'])
        self.assertNotContains(response, 'id="reporte-empleados-por-sucursal"')
        self.assertContains(response, 'id="reporte-empleados-por-cargo"')
