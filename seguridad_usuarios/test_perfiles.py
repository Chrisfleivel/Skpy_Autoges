"""
Tests de la gestión de perfiles de usuario:

- `lista_perfiles` con filtros (usuario, documento, estado, rol) y KPIs.
- Exportación CSV/PDF del informe de perfiles.
- Edición de roles directos (además de los heredados por cargo).
- Detalle de perfil con roles directos/heredados y permisos efectivos.
"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from configuraciones_maestras.models import Cargo, Departamento
from seguridad_usuarios.models import Empleado, Permiso, Rol, UsuarioPerfil

User = get_user_model()


class GestionPerfilesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='adminperfiles',
            email='adminperfiles@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)
        self.perfil, _ = UsuarioPerfil.objects.get_or_create(user=self.user)

        self.departamento = Departamento.objects.create(nombre='Ventas')
        self.cargo = Cargo.objects.create(nombre='Vendedor', departamento=self.departamento)
        self.empleado = Empleado.objects.create(
            nombre='Juan',
            apellidos='Pérez',
            documento_identidad='1234567',
            cargo=self.cargo,
            tiene_usuario=True,
        )
        self.perfil.empleado = self.empleado
        self.perfil.save()

        self.rol_directo = Rol.objects.create(nombre='Rol Directo')
        self.rol_cargo = Rol.objects.create(nombre='Rol Cargo')
        self.cargo.roles.add(self.rol_cargo)
        self.perfil.roles.add(self.rol_directo)

        self.permiso = Permiso.objects.create(
            nombre='Listar pedidos',
            codename='clientes_pedidos.listar_pedidos',
            sector='Clientes y Pedidos',
        )
        self.rol_directo.permisos.add(self.permiso)

    def test_lista_perfiles_filtra_por_usuario_documento_estado_y_rol(self):
        response = self.client.get(reverse('lista_perfiles'), {'username': 'adminperfiles'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'adminperfiles')
        self.assertEqual(len(response.context['perfiles']), 1)

        response = self.client.get(reverse('lista_perfiles'), {'documento_identidad': '1234567'})
        self.assertEqual(len(response.context['perfiles']), 1)

        response = self.client.get(reverse('lista_perfiles'), {'estado': 'INACTIVO'})
        self.assertEqual(len(response.context['perfiles']), 0)

        response = self.client.get(reverse('lista_perfiles'), {'rol_id': self.rol_cargo.pk})
        self.assertEqual(len(response.context['perfiles']), 1)

        response = self.client.get(reverse('lista_perfiles'), {'rol_id': self.rol_directo.pk})
        self.assertEqual(len(response.context['perfiles']), 1)

    def test_kpis_del_contexto(self):
        response = self.client.get(reverse('lista_perfiles'))
        ctx = response.context
        self.assertEqual(ctx['total_perfiles'], 1)
        self.assertEqual(ctx['total_activos'], 1)
        self.assertEqual(ctx['total_inactivos'], 0)
        self.assertEqual(ctx['total_con_empleado'], 1)
        self.assertEqual(ctx['total_sin_empleado'], 0)
        self.assertEqual(ctx['total_con_roles'], 1)
        self.assertNotContains(response, 'Roles sugeridos')

    def test_exportar_perfiles_csv(self):
        response = self.client.get(reverse('exportar_perfiles_csv'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('text/csv'))
        self.assertIn('filename="perfiles.csv"', response['Content-Disposition'])
        contenido = response.content.decode('utf-8-sig')
        self.assertIn('adminperfiles', contenido)
        self.assertIn('Rol Directo', contenido)
        self.assertIn('Rol Cargo', contenido)

    def test_exportar_perfiles_pdf(self):
        response = self.client.get(reverse('exportar_perfiles_pdf'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn('filename="reporte_perfiles.pdf"', response['Content-Disposition'])

    def test_editar_perfil_asigna_roles_directos(self):
        response = self.client.post(
            reverse('editar_perfil_usuario', args=[self.empleado.pk]),
            {
                'empleado': self.empleado.pk,
                'tema': 'theme-default',
                'roles': [self.rol_directo.pk, self.rol_cargo.pk],
            },
        )
        self.assertEqual(response.status_code, 302)
        self.perfil.refresh_from_db()
        asignados = set(self.perfil.roles.values_list('nombre', flat=True))
        self.assertEqual(asignados, {'Rol Directo', 'Rol Cargo'})
        # El empleado asociado se preserva (campo oculto del formulario).
        self.assertEqual(self.perfil.empleado_id, self.empleado.pk)

    def test_detalle_perfil_muestra_roles_y_permisos(self):
        response = self.client.get(reverse('perfil_usuario', args=[self.empleado.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Rol Directo')
        self.assertContains(response, 'Rol Cargo')
        self.assertContains(response, 'Permisos efectivos')
