"""
Tests de la gestión de roles:

- `lista_roles` con filtros y resumen de estado/uso.
- Regla: un rol en uso (cargo o usuario) NO se puede editar ni eliminar;
  solo se puede inactivar.
- Exportación CSV/PDF del informe de roles.
"""

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from configuraciones_maestras.models import Cargo, Departamento, Empresa
from configuraciones_maestras.test_utils_csv import afirmar_csv_excel
from seguridad_usuarios.models import Permiso, Rol, UsuarioPerfil
from seguridad_usuarios.roles_operativos import ROLES_OPERATIVOS

User = get_user_model()


class GestionRolesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='adminroles',
            email='adminroles@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)

        self.empresa = Empresa.objects.create(nombre='Empresa')
        self.departamento = Departamento.objects.create(nombre='Ventas')
        self.cargo = Cargo.objects.create(nombre='Vendedor', departamento=self.departamento)

        self.rol_libre = Rol.objects.create(nombre='Rol Libre', descripcion='Sin asignar')
        self.rol_cargo = Rol.objects.create(nombre='Rol de Cargo', descripcion='Asignado a cargo')
        self.cargo.roles.add(self.rol_cargo)
        self.rol_usuario = Rol.objects.create(nombre='Rol de Usuario', descripcion='Asignado a perfil')
        self.perfil, _ = UsuarioPerfil.objects.get_or_create(user=self.user)
        self.perfil.roles.add(self.rol_usuario)

    def test_lista_roles_filtra_por_nombre_y_estado(self):
        response = self.client.get(reverse('lista_roles'), {'nombre': 'Cargo'})
        self.assertEqual(response.status_code, 200)
        nombres = [r.nombre for r in response.context['roles']]
        self.assertIn('Rol de Cargo', nombres)
        self.assertNotIn('Rol Libre', nombres)

        self.rol_libre.estado = False
        self.rol_libre.save()
        response = self.client.get(reverse('lista_roles'), {'estado': 'INACTIVO'})
        self.assertEqual([r.nombre for r in response.context['roles']], ['Rol Libre'])

    def test_resumen(self):
        response = self.client.get(reverse('lista_roles'))
        self.assertEqual(response.status_code, 200)
        ctx = response.context
        # 3 roles del setUp + 7 roles operativos creados por la migración 0012.
        self.assertEqual(ctx['total_roles'], 10)
        self.assertEqual(ctx['total_en_uso'], 2)
        self.assertEqual(ctx['total_sin_uso'], 8)
        self.assertEqual(ctx['total_activos'], 10)
        self.assertNotIn('sugerencias', ctx)

    def test_rol_en_uso_no_se_puede_editar(self):
        for rol in (self.rol_cargo, self.rol_usuario):
            response = self.client.get(reverse('editar_rol', args=[rol.pk]))
            self.assertEqual(response.status_code, 302)
            response = self.client.post(
                reverse('editar_rol', args=[rol.pk]),
                {'nombre': 'Nombre Cambiado', 'descripcion': 'x'},
            )
            self.assertEqual(response.status_code, 302)
            rol.refresh_from_db()
            self.assertNotEqual(rol.nombre, 'Nombre Cambiado')

    def test_rol_libre_si_se_puede_editar(self):
        response = self.client.post(
            reverse('editar_rol', args=[self.rol_libre.pk]),
            {'nombre': 'Rol Libre Editado', 'descripcion': 'Actualizado'},
        )
        self.assertEqual(response.status_code, 302)
        self.rol_libre.refresh_from_db()
        self.assertEqual(self.rol_libre.nombre, 'Rol Libre Editado')

    def test_roles_en_uso_no_se_pueden_eliminar(self):
        for rol in (self.rol_cargo, self.rol_usuario):
            response = self.client.post(reverse('eliminar_rol', args=[rol.pk]))
            self.assertEqual(response.status_code, 302)
            self.assertTrue(Rol.objects.filter(pk=rol.pk).exists())

    def test_rol_libre_si_se_puede_eliminar(self):
        response = self.client.post(reverse('eliminar_rol', args=[self.rol_libre.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Rol.objects.filter(pk=self.rol_libre.pk).exists())

    def test_rol_en_uso_si_se_puede_inactivar(self):
        response = self.client.post(reverse('inactivar_rol', args=[self.rol_cargo.pk]))
        self.assertEqual(response.status_code, 302)
        self.rol_cargo.refresh_from_db()
        self.assertFalse(self.rol_cargo.estado)

    def test_crear_administrador_3_con_todos_los_permisos(self):
        call_command('cargar_permisos')
        call_command('crear_roles', role='Administrador_3', force=True)

        rol = Rol.objects.get(nombre='Administrador_3')
        self.assertTrue(rol.estado)
        self.assertEqual(rol.permisos.count(), Permiso.objects.count())
        self.assertEqual(rol.permisos.count(), rol.permisos.distinct().count())

    def test_crear_administrador4_con_todos_los_permisos(self):
        call_command('cargar_permisos')
        call_command('crear_roles', role='Administrador4', force=True)

        rol = Rol.objects.get(nombre='Administrador4')
        self.assertTrue(rol.estado)
        self.assertEqual(rol.permisos.count(), Permiso.objects.count())
        self.assertEqual(rol.permisos.count(), rol.permisos.distinct().count())

    def test_roles_operativos_existen_con_permisos_limitados(self):
        # Los roles los crea la migración 0012 en la BD de tests.
        nombres = {r['nombre'] for r in ROLES_OPERATIVOS}
        self.assertTrue(nombres.issubset(set(Rol.objects.values_list('nombre', flat=True))))

        # `crear_roles` asigna solo los códigos definidos para cada rol.
        Permiso.objects.create(nombre='Panel de caja', codename='cobranzas.panel_caja', sector='Cobranzas')
        Permiso.objects.create(nombre='Cobrar pedido', codename='cobranzas.cobrar_pedido', sector='Cobranzas')
        Permiso.objects.create(nombre='Eliminar rol', codename='seguridad_usuarios.eliminar_rol', sector='Seguridad y Usuarios')

        call_command('crear_roles', role='Cajero')
        cajero = Rol.objects.get(nombre='Cajero')
        asignados = set(cajero.permisos.values_list('codename', flat=True))
        self.assertEqual(asignados, {'cobranzas.panel_caja', 'cobranzas.cobrar_pedido'})

    def test_exportar_roles_csv(self):
        response = self.client.get(reverse('exportar_roles_csv'))
        self.assertEqual(response.status_code, 200)
        contenido = afirmar_csv_excel(
            self, response, 'roles.csv', 'Rol de Cargo', documento='Roles')
        self.assertIn('En uso', contenido)

    def test_exportar_roles_pdf(self):
        response = self.client.get(reverse('exportar_roles_pdf'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn('filename="reporte_roles.pdf"', response['Content-Disposition'])
