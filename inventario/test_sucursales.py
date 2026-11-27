# inventario/test_sucursales.py
"""
Visibilidad de existencias por sucursal y transferencias entre depósitos.

Reglas que fija este módulo:

- Un usuario con sucursal asignada ve el stock de los depósitos de su sucursal
  más los depósitos centrales (`sucursal = NULL`), que abastecen a todas.
- Un usuario sin sucursal (superusuario o sin empleado) no tiene restricción.
- La consulta cruzada es de solo lectura; para mover unidades se usa
  `services.transferir`, que registra las dos patas del movimiento.
"""

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from configuraciones_maestras.models import Sucursal
from inventario.forms import TransferenciaStockForm
from inventario.models import Deposito, MovimientoStock, Repuesto, StockRepuesto
from inventario.services import (
    anotar_stock_visible,
    depositos_visibles,
    existencias_por_sucursal,
    sucursal_de_usuario,
    transferir,
)
from seguridad_usuarios.models import Empleado, Permiso, Rol

User = get_user_model()


class BaseSucursalTestCase(TestCase):
    """Dos sucursales con depósito propio, un depósito central y un repuesto."""

    def setUp(self):
        self.sucursal_a = Sucursal.objects.create(nombre='Sucursal A')
        self.sucursal_b = Sucursal.objects.create(nombre='Sucursal B')

        self.deposito_central = Deposito.objects.create(
            nombre='Depósito Central', codigo='CENTRAL', ubicacion='Central',
            sucursal=None,
        )
        self.deposito_a = Deposito.objects.create(
            nombre='Depósito A', codigo='DEP-A', ubicacion='Sucursal A',
            sucursal=self.sucursal_a,
        )
        self.deposito_b = Deposito.objects.create(
            nombre='Depósito B', codigo='DEP-B', ubicacion='Sucursal B',
            sucursal=self.sucursal_b,
        )

        self.repuesto = Repuesto.objects.create(
            nombre='Filtro de aceite',
            codigo_repuesto='FILTRO-SUC-001',
            costo_compra='10000',
            precio_venta='15000',
            stock_actual=22,
            stock_minimo=2,
        )
        # 10 en central + 5 en A (1 reservada) + 7 en B
        self.stock_central = StockRepuesto.objects.create(
            repuesto=self.repuesto, deposito=self.deposito_central, cantidad=10,
        )
        self.stock_a = StockRepuesto.objects.create(
            repuesto=self.repuesto, deposito=self.deposito_a, cantidad=5, reservado=1,
        )
        self.stock_b = StockRepuesto.objects.create(
            repuesto=self.repuesto, deposito=self.deposito_b, cantidad=7,
        )

        self.usuario_a = self._crear_usuario_con_sucursal('usuario_sucursal_a', self.sucursal_a)
        self.admin = User.objects.create_superuser(
            username='admin_sucursales', email='admin_sucursales@example.com',
            password='12345678',
        )

    def _crear_usuario_con_sucursal(self, username, sucursal, permisos=()):
        usuario = User.objects.create_user(
            username=username,
            email=f'{username}@example.com',
            password='12345678',
        )
        empleado = Empleado.objects.create(
            nombre='Empleado',
            apellidos=username,
            sucursal=sucursal,
        )
        perfil = usuario.perfil
        perfil.empleado = empleado
        perfil.save()

        if permisos:
            rol = Rol.objects.create(nombre=f'Rol {username}')
            for codename in permisos:
                permiso, _ = Permiso.objects.get_or_create(
                    codename=codename,
                    defaults={
                        'nombre': codename.replace('.', ' ').title(),
                        'sector': 'Inventario',
                    },
                )
                rol.permisos.add(permiso)
            perfil.roles.add(rol)
        return usuario


class SucursalDeUsuarioTests(BaseSucursalTestCase):
    def test_usuario_con_empleado_devuelve_su_sucursal(self):
        self.assertEqual(sucursal_de_usuario(self.usuario_a), self.sucursal_a)

    def test_superusuario_no_tiene_restriccion(self):
        self.assertIsNone(sucursal_de_usuario(self.admin))

    def test_usuario_sin_empleado_no_tiene_restriccion(self):
        usuario = User.objects.create_user(
            username='sin_empleado', email='sin_empleado@example.com', password='12345678',
        )
        self.assertIsNone(sucursal_de_usuario(usuario))

    def test_anonimo_no_tiene_restriccion(self):
        self.assertIsNone(sucursal_de_usuario(None))


class VisibilidadDeDepositosTests(BaseSucursalTestCase):
    def test_depositos_visibles_incluyen_mi_sucursal_y_el_central(self):
        visibles = set(depositos_visibles(usuario=self.usuario_a).values_list('pk', flat=True))
        self.assertEqual(visibles, {self.deposito_central.pk, self.deposito_a.pk})

    def test_usuario_sin_sucursal_ve_todos_los_depositos(self):
        visibles = set(depositos_visibles(usuario=self.admin).values_list('pk', flat=True))
        self.assertEqual(
            visibles,
            {self.deposito_central.pk, self.deposito_a.pk, self.deposito_b.pk},
        )

    def test_consulta_puntual_de_otra_sucursal_no_incluye_la_propia(self):
        visibles = set(
            depositos_visibles(usuario=self.usuario_a, sucursal_id=self.sucursal_b.pk)
            .values_list('pk', flat=True)
        )
        self.assertEqual(visibles, {self.deposito_central.pk, self.deposito_b.pk})


class StockAnotadoTests(BaseSucursalTestCase):
    def _repuesto_anotado(self, usuario):
        return (
            anotar_stock_visible(
                Repuesto.objects.filter(pk=self.repuesto.pk), usuario=usuario,
            ).get()
        )

    def test_stock_anotado_suma_solo_mi_sucursal_y_el_central(self):
        repuesto = self._repuesto_anotado(self.usuario_a)
        self.assertEqual(repuesto.stock_sucursal, 15)       # 10 central + 5 de A
        self.assertEqual(repuesto.reservado_sucursal, 1)    # la reserva de A
        self.assertEqual(repuesto.disponible_sucursal, 14)

    def test_stock_anotado_sin_restriccion_suma_todo(self):
        repuesto = self._repuesto_anotado(self.admin)
        self.assertEqual(repuesto.stock_sucursal, 22)
        self.assertEqual(repuesto.disponible_sucursal, 21)

    def test_existencias_por_sucursal_marca_la_sucursal_propia(self):
        filas = existencias_por_sucursal(self.repuesto, self.sucursal_a)
        por_deposito = {fila['deposito'].pk: fila for fila in filas}

        self.assertEqual(len(filas), 3)
        self.assertTrue(por_deposito[self.deposito_a.pk]['es_mi_sucursal'])
        self.assertFalse(por_deposito[self.deposito_b.pk]['es_mi_sucursal'])
        self.assertFalse(por_deposito[self.deposito_central.pk]['es_mi_sucursal'])
        self.assertEqual(por_deposito[self.deposito_central.pk]['sucursal_nombre'], 'Central')
        self.assertEqual(por_deposito[self.deposito_a.pk]['disponible'], 4)


class ListaRepuestosPorSucursalTests(BaseSucursalTestCase):
    def test_lista_muestra_solo_el_stock_de_mi_sucursal(self):
        usuario = self._crear_usuario_con_sucursal(
            'lista_sucursal_a', self.sucursal_a,
            permisos=('inventario.listar_repuestos',),
        )
        self.client.force_login(usuario)

        respuesta = self.client.get(reverse('lista_repuestos'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context['sucursal_actual'], self.sucursal_a)
        self.assertFalse(respuesta.context['puede_ver_todas'])
        self.assertEqual(respuesta.context['total_unidades'], 15)
        self.assertEqual(respuesta.context['total_disponibles'], 14)
        self.assertContains(respuesta, 'Sucursal A')
        # La sucursal B no aparece en el filtro porque el usuario no puede verla.
        self.assertNotContains(respuesta, 'Sucursal B')

    def test_admin_puede_filtrar_por_sucursal(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse('lista_repuestos'), {'sucursal': self.sucursal_b.pk},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context['sucursal_filtro'], self.sucursal_b)
        # Solo el depósito de B (7) más el central (10).
        self.assertEqual(respuesta.context['total_unidades'], 17)


class TransferenciaStockTests(BaseSucursalTestCase):
    def test_formulario_limita_origen_a_depositos_visibles(self):
        form = TransferenciaStockForm(usuario=self.usuario_a)

        origenes = set(form.fields['deposito_origen'].queryset.values_list('pk', flat=True))
        destinos = set(form.fields['deposito_destino'].queryset.values_list('pk', flat=True))

        self.assertEqual(origenes, {self.deposito_central.pk, self.deposito_a.pk})
        self.assertEqual(destinos, {self.deposito_a.pk})

    def test_transferir_mueve_stock_y_registra_las_dos_patas(self):
        salida, entrada = transferir(
            self.repuesto,
            3,
            deposito_origen=self.deposito_central,
            deposito_destino=self.deposito_a,
            motivo='Reposición de sucursal',
            usuario=self.usuario_a,
        )

        self.stock_central.refresh_from_db()
        self.stock_a.refresh_from_db()
        self.assertEqual(self.stock_central.cantidad, 7)
        self.assertEqual(self.stock_a.cantidad, 8)
        self.assertEqual(salida.grupo, entrada.grupo)
        self.assertEqual(salida.cantidad, 3)
        self.assertEqual(entrada.cantidad, 3)
        self.assertEqual(salida.saldo_posterior, 7)
        self.assertEqual(entrada.saldo_posterior, 8)
        self.assertEqual(
            MovimientoStock.objects.filter(grupo=salida.grupo).count(), 2,
        )

    def test_transferir_rechaza_stock_insuficiente(self):
        with self.assertRaises(ValidationError):
            transferir(
                self.repuesto,
                100,
                deposito_origen=self.deposito_central,
                deposito_destino=self.deposito_a,
            )

    def test_transferir_rechaza_origen_y_destino_iguales(self):
        with self.assertRaises(ValidationError):
            transferir(
                self.repuesto,
                1,
                deposito_origen=self.deposito_a,
                deposito_destino=self.deposito_a,
            )

    def test_vista_transferir_registra_la_transferencia(self):
        usuario = self._crear_usuario_con_sucursal(
            'transferidor_a', self.sucursal_a,
            permisos=('inventario.transferir_stock',),
        )
        self.client.force_login(usuario)

        respuesta = self.client.post(
            reverse('transferir_stock'),
            {
                'repuesto': self.repuesto.pk,
                'deposito_origen': self.deposito_central.pk,
                'deposito_destino': self.deposito_a.pk,
                'cantidad': 4,
                'motivo': 'Prueba de vista',
            },
        )

        self.assertRedirects(
            respuesta,
            reverse('detalle_repuesto', args=[self.repuesto.pk]),
            fetch_redirect_response=False,
        )
        self.stock_central.refresh_from_db()
        self.stock_a.refresh_from_db()
        self.assertEqual(self.stock_central.cantidad, 6)
        self.assertEqual(self.stock_a.cantidad, 9)
        self.assertEqual(
            MovimientoStock.objects.filter(motivo='Prueba de vista').count(), 2,
        )


class CrudDepositosPorSucursalTests(BaseSucursalTestCase):
    """CRUD de depósitos respeta la visibilidad por sucursal."""

    PERMISOS_DEPOSITOS = (
        'inventario.listar_depositos',
        'inventario.detallar_deposito',
        'inventario.agregar_deposito',
        'inventario.editar_deposito',
        'inventario.eliminar_deposito',
    )

    def setUp(self):
        super().setUp()
        self.usuario = self._crear_usuario_con_sucursal(
            'crud_dep_a', self.sucursal_a, permisos=self.PERMISOS_DEPOSITOS,
        )
        self.client.force_login(self.usuario)

    def _nuevo_deposito_sucursal_a(self, nombre='Depósito Aux A'):
        return Deposito.objects.create(
            nombre=nombre, codigo='AUX-A', ubicacion='Sucursal A',
            sucursal=self.sucursal_a,
        )

    # ------------------------------------------------------------------
    # Listado y detalle
    # ------------------------------------------------------------------
    def test_lista_depositos_solo_muestra_mi_sucursal_y_central(self):
        respuesta = self.client.get(reverse('lista_depositos'))
        self.assertEqual(respuesta.status_code, 200)
        contenido = respuesta.content.decode()
        self.assertIn('Depósito A', contenido)
        self.assertIn('Depósito Central', contenido)
        self.assertNotIn('Depósito B', contenido)

    def test_lista_depositos_resumen_respeta_visibilidad(self):
        respuesta = self.client.get(reverse('lista_depositos'))
        resumen = respuesta.context['resumen']
        self.assertEqual(resumen['total'], 2)  # propio + central
        self.assertEqual(resumen['con_sucursal'], 1)
        self.assertEqual(resumen['centrales'], 1)

    def test_usuario_sin_sucursal_ve_todos_los_depositos(self):
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('lista_depositos'))
        resumen = respuesta.context['resumen']
        self.assertEqual(resumen['total'], 3)
        contenido = respuesta.content.decode()
        self.assertIn('Depósito B', contenido)

    def test_detalle_deposito_de_otra_sucursal_404(self):
        respuesta = self.client.get(
            reverse('detalle_deposito', args=[self.deposito_b.pk]))
        self.assertEqual(respuesta.status_code, 404)

    def test_editar_deposito_de_otra_sucursal_404(self):
        respuesta = self.client.get(
            reverse('editar_deposito', args=[self.deposito_b.pk]))
        self.assertEqual(respuesta.status_code, 404)

    def test_eliminar_deposito_de_otra_sucursal_404(self):
        respuesta = self.client.post(
            reverse('eliminar_deposito', args=[self.deposito_b.pk]))
        self.assertEqual(respuesta.status_code, 404)
        self.assertTrue(Deposito.objects.filter(pk=self.deposito_b.pk).exists())

    # ------------------------------------------------------------------
    # Alta
    # ------------------------------------------------------------------
    def test_form_alta_usuario_con_sucursal_limita_sucursal_y_oculta_principal(self):
        respuesta = self.client.get(reverse('agregar_deposito'))
        form = respuesta.context['form']
        self.assertNotIn('es_principal', form.fields)
        ids = list(form.fields['sucursal'].queryset.values_list('pk', flat=True))
        self.assertEqual(ids, [self.sucursal_a.pk])

    def test_alta_usuario_con_sucursal_crea_en_su_sucursal(self):
        respuesta = self.client.post(reverse('agregar_deposito'), {
            'nombre': 'Depósito Nuevo',
            'codigo': 'N-A',
            'ubicacion': 'Sucursal A',
            'sucursal': str(self.sucursal_a.pk),
            'capacidad_maxima': '100',
        })
        self.assertEqual(respuesta.status_code, 302)
        deposito = Deposito.objects.get(nombre='Depósito Nuevo')
        self.assertEqual(deposito.sucursal, self.sucursal_a)

    def test_alta_no_permite_asignar_otra_sucursal(self):
        respuesta = self.client.post(reverse('agregar_deposito'), {
            'nombre': 'Depósito Hack',
            'codigo': 'H-B',
            'ubicacion': 'Sucursal B',
            'sucursal': str(self.sucursal_b.pk),
            'capacidad_maxima': '100',
        })
        self.assertEqual(respuesta.status_code, 200)  # formulario inválido
        self.assertFalse(Deposito.objects.filter(nombre='Depósito Hack').exists())

    def test_alta_no_permite_marcar_principal_para_usuario_de_sucursal(self):
        self.client.post(reverse('agregar_deposito'), {
            'nombre': 'Depósito Nuevo',
            'codigo': 'N-A',
            'ubicacion': 'Sucursal A',
            'sucursal': str(self.sucursal_a.pk),
            'capacidad_maxima': '100',
            'es_principal': 'on',  # no está en el form → se ignora
        })
        deposito = Deposito.objects.get(nombre='Depósito Nuevo')
        self.assertFalse(deposito.es_principal)

    # ------------------------------------------------------------------
    # Baja por POST
    # ------------------------------------------------------------------
    def test_eliminar_get_muestra_confirmacion_y_no_borra(self):
        deposito = self._nuevo_deposito_sucursal_a()
        respuesta = self.client.get(reverse('eliminar_deposito', args=[deposito.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(Deposito.objects.filter(pk=deposito.pk).exists())

    def test_eliminar_post_borra_deposito_sin_stock(self):
        deposito = self._nuevo_deposito_sucursal_a()
        respuesta = self.client.post(reverse('eliminar_deposito', args=[deposito.pk]))
        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(Deposito.objects.filter(pk=deposito.pk).exists())

    def test_eliminar_post_no_borra_deposito_con_stock(self):
        respuesta = self.client.post(reverse('eliminar_deposito', args=[self.deposito_a.pk]))
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(Deposito.objects.filter(pk=self.deposito_a.pk).exists())

    # ------------------------------------------------------------------
    # Navegación
    # ------------------------------------------------------------------
    def test_navbar_tiene_entrada_depositos(self):
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('lista_depositos'))
        self.assertIn(reverse('lista_depositos'), respuesta.content.decode())
