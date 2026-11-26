"""
Tests de las listas de dependencias y cargos: filtros, KPIs, enlaces al
detalle desde el nombre, exportación CSV/PDF y detalles enriquecidos.
"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from configuraciones_maestras.models import Cargo, Departamento, Empresa
from seguridad_usuarios.models import Empleado

User = get_user_model()


class ListasMaestrasTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='adminmaestras',
            email='adminmaestras@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)

        self.empresa = Empresa.objects.create(nombre='Empresa Activa', ruc='80000001-0')
        self.departamento = Departamento.objects.create(
            empresa=self.empresa,
            nombre='Ventas',
            descripcion='Departamento comercial',
            estado=True,
        )
        self.otro_departamento = Departamento.objects.create(
            empresa=self.empresa,
            nombre='Logística',
            descripcion='Almacén y despachos',
            estado=False,
        )
        self.cargo = Cargo.objects.create(
            nombre='Vendedor',
            departamento=self.departamento,
            vacantes=2,
            salario='2500000',
            estado=True,
        )
        self.empleado = Empleado.objects.create(
            nombre='Ana',
            apellidos='Pérez',
            documento_identidad='1234567',
            cargo=self.cargo,
            estado=True,
        )

    def test_lista_departamentos_filtros_y_kpis(self):
        response = self.client.get(reverse('lista_departamentos'))
        self.assertEqual(response.status_code, 200)
        ctx = response.context
        self.assertEqual(ctx['total_departamentos'], 2)
        self.assertEqual(ctx['total_activos'], 1)
        self.assertEqual(ctx['total_inactivos'], 1)
        ventas = next(d for d in ctx['departamentos'] if d.nombre == 'Ventas')
        self.assertEqual(ventas.total_cargos, 1)
        self.assertContains(response, reverse('detalle_departamento', args=[self.departamento.pk]))

        response = self.client.get(reverse('lista_departamentos'), {'q': 'comercial'})
        self.assertEqual([d.nombre for d in response.context['departamentos']], ['Ventas'])

        response = self.client.get(reverse('lista_departamentos'), {'estado': 'INACTIVO'})
        self.assertEqual([d.nombre for d in response.context['departamentos']], ['Logística'])

    def test_lista_cargos_filtros_y_kpis(self):
        response = self.client.get(reverse('lista_cargos'))
        self.assertEqual(response.status_code, 200)
        ctx = response.context
        self.assertEqual(ctx['total_cargos'], 1)
        self.assertEqual(ctx['total_empleados'], 1)
        self.assertEqual(ctx['cargos'][0].total_empleados, 1)
        self.assertContains(response, reverse('detalle_cargo', args=[self.cargo.pk]))

        response = self.client.get(reverse('lista_cargos'), {'q': 'Vendedor'})
        self.assertEqual(len(response.context['cargos']), 1)

        response = self.client.get(reverse('lista_cargos'), {'departamento_id': self.otro_departamento.pk})
        self.assertEqual(len(response.context['cargos']), 0)

        response = self.client.get(reverse('lista_cargos'), {'estado': 'INACTIVO'})
        self.assertEqual(len(response.context['cargos']), 0)

    def test_exportar_departamentos_csv_y_pdf(self):
        response = self.client.get(reverse('exportar_departamentos_csv'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('text/csv'))
        self.assertIn('filename="departamentos.csv"', response['Content-Disposition'])
        self.assertIn('Ventas', response.content.decode('utf-8-sig'))

        response = self.client.get(reverse('exportar_departamentos_pdf'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn('filename="reporte_departamentos.pdf"', response['Content-Disposition'])

    def test_exportar_cargos_csv_y_pdf(self):
        response = self.client.get(reverse('exportar_cargos_csv'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('text/csv'))
        self.assertIn('filename="cargos.csv"', response['Content-Disposition'])
        self.assertIn('Vendedor', response.content.decode('utf-8-sig'))

        response = self.client.get(reverse('exportar_cargos_pdf'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn('filename="reporte_cargos.pdf"', response['Content-Disposition'])

    def test_detalle_departamento_muestra_sus_cargos(self):
        response = self.client.get(reverse('detalle_departamento', args=[self.departamento.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Vendedor')
        self.assertContains(response, reverse('detalle_cargo', args=[self.cargo.pk]))

    def test_detalle_cargo_muestra_sus_empleados(self):
        response = self.client.get(reverse('detalle_cargo', args=[self.cargo.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Ana Pérez')
        self.assertContains(response, reverse('detalle_empleado', args=[self.empleado.pk]))
