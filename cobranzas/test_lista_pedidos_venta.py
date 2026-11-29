"""
Tests del listado `/cobranzas/pedidos-venta/` y su exportación CSV.

Cubre el permiso propio, la entrada del menú Cobranza, el filtro estricto por
tipo de pedido, cada filtro disponible (incluido el tipo de venta), la
paginación, los importes agrupados por moneda, el combo de vendedores con
usuario y el CSV con los mismos filtros.
"""

from datetime import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import resolve, reverse
from django.utils import timezone

from clientes_pedidos.models import Cliente, ItemPedido, Pedido
from configuraciones_maestras.models import Moneda, Sucursal
from configuraciones_maestras.test_utils_csv import afirmar_csv_excel
from inventario.models import MarcaVehiculo, ModeloVehiculo, Repuesto, UnidadMedida, Vehiculo
from seguridad_usuarios.models import Empleado, Permiso, Rol


class ListaPedidosVentaTests(TestCase):
    """Listado de pedidos de venta dentro de la app de cobranzas."""

    URL = '/cobranzas/pedidos-venta/'
    URL_EXPORTAR = '/cobranzas/pedidos-venta/exportar_csv/'
    PERMISO = 'cobranzas.lista_pedidos_venta'

    def setUp(self):
        Usuario = get_user_model()
        self.admin = Usuario.objects.create_superuser(
            username='admin-pedidos-venta', password='x', email='admin-pedidos-venta@example.com',
        )
        self.usuario = Usuario.objects.create_user(username='cobro-pedidos-venta', password='x')
        self.rol = Rol.objects.create(nombre='Consulta de Pedidos Venta')
        self.usuario.perfil.roles.add(self.rol)

        self.sucursal_norte = Sucursal.objects.create(nombre='Sucursal Norte Venta')
        self.sucursal_sur = Sucursal.objects.create(nombre='Sucursal Sur Venta')
        self.vendedor_uno = Empleado.objects.create(
            nombre='Ana Vendedora', sucursal=self.sucursal_norte,
        )
        self.vendedor_dos = Empleado.objects.create(
            nombre='Beto Vendedor', sucursal=self.sucursal_sur,
        )
        self.vendedor_sin_usuario = Empleado.objects.create(
            nombre='Carlos Sin Usuario', sucursal=self.sucursal_norte,
        )
        for username, empleado in (
            ('vendedor-uno-pv', self.vendedor_uno),
            ('vendedor-dos-pv', self.vendedor_dos),
        ):
            usuario_vendedor = Usuario.objects.create_user(username=username, password='x')
            usuario_vendedor.perfil.empleado = empleado
            usuario_vendedor.perfil.save(update_fields=['empleado'])
        self.cliente_uno = Cliente.objects.create(
            nombre='Juan', apellidos='Pérez', razon_social='Comercial Juan',
        )
        self.cliente_dos = Cliente.objects.create(
            nombre='María', apellidos='López', razon_social='Distribuidora María',
        )
        self.usd, _ = Moneda.objects.get_or_create(
            codigo='USD', defaults={'nombre': 'Dólar Estadounidense'},
        )
        self.pyg, _ = Moneda.objects.get_or_create(
            codigo='PYG', defaults={'nombre': 'Guaraní'},
        )

        self.venta_uno = Pedido.objects.create(
            cliente=self.cliente_uno, tipo='venta', venta_tipo='repuesto',
            estado='aprobado', sucursal=self.sucursal_norte, vendedor=self.vendedor_uno,
            moneda=self.usd, monto_total=Decimal('100.00'), iva=Decimal('10.00'),
        )
        self.venta_dos = Pedido.objects.create(
            cliente=self.cliente_dos, tipo='venta', venta_tipo='vehiculo',
            estado='pagado', sucursal=self.sucursal_sur, vendedor=self.vendedor_dos,
            moneda=self.pyg, monto_total=Decimal('500000.00'), iva=Decimal('50000.00'),
        )
        self.venta_tres = Pedido.objects.create(
            cliente=self.cliente_uno, tipo='venta', venta_tipo='repuesto',
            estado='completado', sucursal=self.sucursal_norte, vendedor=self.vendedor_uno,
            moneda=self.usd, monto_total=Decimal('200.00'), iva=Decimal('20.00'),
        )
        self.pedido_busqueda = Pedido.objects.create(
            cliente=self.cliente_uno, tipo='busqueda', estado='pendiente',
            moneda=self.usd, monto_total=Decimal('999.00'),
        )
        self.pedido_abastecimiento = Pedido.objects.create(
            cliente=self.cliente_uno, tipo='abastecimiento', estado='pendiente',
            moneda=self.usd, monto_total=Decimal('888.00'),
        )

        self.repuesto = Repuesto.objects.create(
            nombre='Filtro Pedidos Venta',
            codigo_repuesto='FILTRO-PV-001',
            unidad_medida=UnidadMedida.objects.create(nombre='Unidad PV', abreviatura='UN'),
            costo_compra=Decimal('50.00'), precio_venta=Decimal('120.00'),
            stock_actual=10, stock_minimo=1,
        )
        ItemPedido.objects.create(
            pedido=self.venta_uno, tipo_producto='repuesto', repuesto=self.repuesto,
            cantidad=1, precio_unitario=Decimal('100.00'), subtotal=Decimal('100.00'),
        )

        marca = MarcaVehiculo.objects.create(nombre='Marca Pedidos Venta')
        modelo = ModeloVehiculo.objects.create(marca=marca, nombre='Modelo Pedidos Venta')
        self.vehiculo = Vehiculo.objects.create(
            nombre='Vehículo Pedidos Venta', marca=marca, modelo=modelo, año=2024,
            codigo_chasis='KMHUDM20260000001', costo_compra=Decimal('400000.00'),
            precio_venta=Decimal('500000.00'), estado='disponible',
        )
        ItemPedido.objects.create(
            pedido=self.venta_dos, tipo_producto='vehiculo', vehiculo=self.vehiculo,
            cantidad=1, precio_unitario=Decimal('500000.00'), subtotal=Decimal('500000.00'),
        )

    def _dar_permiso(self):
        permiso, _ = Permiso.objects.get_or_create(
            codename=self.PERMISO, defaults={'nombre': 'Listar Pedidos Venta'},
        )
        self.rol.permisos.add(permiso)

    def _ids(self, respuesta):
        return set(respuesta.context['pedidos'].paginator.object_list.values_list('id', flat=True))

    def test_permiso_se_carga_con_cargar_permisos(self):
        call_command('cargar_permisos', verbosity=0)

        self.assertTrue(Permiso.objects.filter(codename=self.PERMISO).exists())

    def test_url_resuelta_y_entrada_del_menu_con_permiso(self):
        self._dar_permiso()
        self.assertEqual(resolve(self.URL).url_name, 'lista_pedidos_venta')
        self.client.force_login(self.usuario)

        inicio = self.client.get(reverse('home'))
        vista = self.client.get(self.URL)

        self.assertEqual(vista.status_code, 200)
        self.assertContains(inicio, 'Pedidos Venta')
        self.assertContains(inicio, reverse('lista_pedidos_venta'))
        self.assertContains(vista, 'Pedidos Venta')

    def test_sin_permiso_no_ve_la_entrada_ni_accede_a_la_vista(self):
        self.client.force_login(self.usuario)

        inicio = self.client.get(reverse('home'))
        vista = self.client.get(self.URL)

        self.assertNotContains(inicio, 'Pedidos Venta')
        self.assertNotContains(inicio, reverse('lista_pedidos_venta'))
        self.assertEqual(vista.status_code, 302)
        self.assertEqual(vista.url, reverse('home'))

    def test_la_vista_solo_muestra_pedidos_de_tipo_venta(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)

        respuesta = self.client.get(self.URL)

        self.assertEqual(
            self._ids(respuesta),
            {self.venta_uno.id, self.venta_dos.id, self.venta_tres.id},
        )
        self.assertEqual(respuesta.context['resultados_encontrados'], 3)

    def test_el_combo_de_estados_solo_ofrece_estados_de_venta(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)

        respuesta = self.client.get(self.URL)
        estados = [valor for valor, _ in respuesta.context['estados']]

        self.assertIn('pendiente_cobro', estados)
        self.assertIn('facturado_contado', estados)
        self.assertIn('rechazado', estados)
        self.assertNotIn('espera_de_busqueda', estados)
        self.assertNotIn('buscando', estados)
        self.assertNotIn('abastecimiento_aprobado', estados)

    def test_filtro_por_estado(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)

        respuesta = self.client.get(self.URL, {'estado': 'pagado'})

        self.assertEqual(self._ids(respuesta), {self.venta_dos.id})
        self.assertContains(respuesta, 'Pagado')

    def test_el_combo_de_tipos_de_venta_ofrece_repuesto_y_vehiculo(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)

        respuesta = self.client.get(self.URL)
        tipos = dict(respuesta.context['tipos_venta'])

        self.assertEqual(tipos, {
            'repuesto': 'Venta de Repuesto',
            'vehiculo': 'Venta de Vehículo',
        })
        self.assertContains(respuesta, 'name="venta_tipo"')
        self.assertContains(respuesta, 'Venta de Repuesto')
        self.assertContains(respuesta, 'Venta de Vehículo')

    def test_filtro_por_tipo_de_venta(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)

        por_repuesto = self.client.get(self.URL, {'venta_tipo': 'repuesto'})
        por_vehiculo = self.client.get(self.URL, {'venta_tipo': 'vehiculo'})

        self.assertEqual(
            self._ids(por_repuesto), {self.venta_uno.id, self.venta_tres.id},
        )
        self.assertEqual(self._ids(por_vehiculo), {self.venta_dos.id})
        self.assertContains(por_repuesto, ' selected>Venta de Repuesto</option>')
        self.assertContains(por_vehiculo, ' selected>Venta de Vehículo</option>')

    def test_filtro_por_tipo_de_venta_se_combina_con_los_demas(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)

        combinado = self.client.get(self.URL, {
            'venta_tipo': 'repuesto',
            'estado': 'aprobado',
            'sucursal_id': str(self.sucursal_norte.id),
            'vendedor_id': str(self.vendedor_uno.id),
        })
        sin_coincidencias = self.client.get(self.URL, {
            'venta_tipo': 'vehiculo', 'estado': 'aprobado',
        })

        self.assertEqual(self._ids(combinado), {self.venta_uno.id})
        self.assertEqual(self._ids(sin_coincidencias), set())
        self.assertEqual(sin_coincidencias.context['resultados_encontrados'], 0)

    def test_filtro_por_sucursal_y_vendedor(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)

        por_sucursal = self.client.get(self.URL, {'sucursal_id': str(self.sucursal_norte.id)})
        por_vendedor = self.client.get(self.URL, {'vendedor_id': str(self.vendedor_dos.id)})

        self.assertEqual(self._ids(por_sucursal), {self.venta_uno.id, self.venta_tres.id})
        self.assertEqual(self._ids(por_vendedor), {self.venta_dos.id})

    def test_buscador_por_cliente_id_y_producto(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)

        por_cliente = self.client.get(self.URL, {'search_query': 'Juan'})
        por_id = self.client.get(self.URL, {'search_query': str(self.venta_dos.id)})
        por_codigo = self.client.get(self.URL, {'search_query': 'FILTRO-PV-001'})
        por_nombre_repuesto = self.client.get(self.URL, {'search_query': 'Filtro Pedidos Venta'})
        por_vehiculo = self.client.get(self.URL, {'search_query': 'Vehículo Pedidos Venta'})

        self.assertEqual(self._ids(por_cliente), {self.venta_uno.id, self.venta_tres.id})
        self.assertEqual(self._ids(por_id), {self.venta_dos.id})
        # Un pedido con un solo ítem no debe duplicarse al buscar por producto.
        self.assertEqual(self._ids(por_codigo), {self.venta_uno.id})
        self.assertEqual(self._ids(por_nombre_repuesto), {self.venta_uno.id})
        self.assertEqual(self._ids(por_vehiculo), {self.venta_dos.id})

    def test_filtro_por_rango_de_fechas(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)
        fecha = timezone.make_aware(datetime(2026, 1, 15, 12, 0))
        Pedido.objects.filter(id=self.venta_uno.id).update(fecha_pedido=fecha)

        dentro = self.client.get(self.URL, {
            'fecha_desde': '2026-01-01', 'fecha_hasta': '2026-01-31',
        })
        fuera = self.client.get(self.URL, {'fecha_desde': '2026-02-01'})

        self.assertEqual(self._ids(dentro), {self.venta_uno.id})
        self.assertNotIn(self.venta_uno.id, self._ids(fuera))

    def test_los_filtros_se_combinan(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)

        respuesta = self.client.get(self.URL, {
            'estado': 'aprobado',
            'sucursal_id': str(self.sucursal_norte.id),
            'vendedor_id': str(self.vendedor_uno.id),
        })

        self.assertEqual(self._ids(respuesta), {self.venta_uno.id})

    def test_importes_se_agrupan_por_moneda(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)

        respuesta = self.client.get(self.URL)
        importes = {
            item['moneda__codigo']: item
            for item in respuesta.context['importes_por_moneda']
        }

        self.assertEqual(set(importes), {'USD', 'PYG'})
        self.assertEqual(importes['USD']['cantidad'], 2)
        self.assertEqual(importes['USD']['total'], Decimal('300.00'))
        self.assertEqual(importes['PYG']['cantidad'], 1)
        self.assertEqual(importes['PYG']['total'], Decimal('500000.00'))
        self.assertContains(respuesta, 'Importes por moneda')
        self.assertContains(respuesta, 'USD')
        self.assertContains(respuesta, 'PYG')

    def test_paginacion_y_filtros_en_los_enlaces(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)
        for numero in range(50):
            Pedido.objects.create(
                cliente=self.cliente_uno, tipo='venta', venta_tipo='repuesto',
                estado='aprobado', sucursal=self.sucursal_norte,
                vendedor=self.vendedor_uno, moneda=self.usd,
                monto_total=Decimal('1.00'),
            )

        respuesta = self.client.get(self.URL, {
            'estado': 'aprobado',
            'sucursal_id': str(self.sucursal_norte.id),
            'page': 2,
        })

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context['pedidos'].number, 2)
        self.assertEqual(respuesta.context['resultados_encontrados'], 51)
        self.assertIn('estado=aprobado', respuesta.context['filtros_query'])
        self.assertContains(respuesta, 'page=1')

    def test_el_combo_de_vendedores_solo_ofrece_empleados_con_usuario(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)

        respuesta = self.client.get(self.URL)
        vendedores = list(respuesta.context['vendedores'])

        self.assertIn(self.vendedor_uno, vendedores)
        self.assertIn(self.vendedor_dos, vendedores)
        self.assertNotIn(self.vendedor_sin_usuario, vendedores)
        self.assertNotContains(respuesta, self.vendedor_sin_usuario.nombre)

    def test_boton_exportar_csv_preserva_filtros_y_quita_pagina(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)

        respuesta = self.client.get(self.URL, {
            'estado': 'aprobado', 'venta_tipo': 'repuesto',
            'search_query': 'Juan', 'page': 2,
        })
        filtros_query = respuesta.context['filtros_query']

        self.assertContains(respuesta, 'Exportar CSV')
        self.assertContains(respuesta, reverse('exportar_pedidos_venta_csv'))
        self.assertIn('estado=aprobado', filtros_query)
        self.assertIn('venta_tipo=repuesto', filtros_query)
        self.assertIn('search_query=Juan', filtros_query)
        self.assertNotIn('page=', filtros_query)

    def test_exportar_csv_requiere_permiso(self):
        self.client.force_login(self.usuario)

        respuesta = self.client.get(self.URL_EXPORTAR)

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta.url, reverse('home'))

    def test_exportar_csv_respeta_filtros_y_formato_excel(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)

        respuesta = self.client.get(self.URL_EXPORTAR, {'estado': 'aprobado'})
        contenido = afirmar_csv_excel(
            self, respuesta,
            nombre_archivo='pedidos_venta.csv',
            documento='Pedidos Venta',
        )

        self.assertIn(
            'N°;Fecha;Cliente;Tipo de venta;Vendedor;Sucursal;Estado;Moneda;Total;IVA\r\n',
            contenido,
        )
        self.assertIn(f'{self.venta_uno.pk};', contenido)
        self.assertIn('Ana Vendedora', contenido)
        self.assertIn('USD', contenido)
        self.assertIn('100.00', contenido)
        self.assertNotIn(f'{self.venta_dos.pk};', contenido)
        self.assertNotIn(f'{self.venta_tres.pk};', contenido)
        self.assertIn('Totales por moneda', contenido)
        self.assertIn('USD;1;100.00\r\n', contenido)

    def test_exportar_csv_respeta_filtro_por_tipo_de_venta(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)

        respuesta = self.client.get(self.URL_EXPORTAR, {'venta_tipo': 'vehiculo'})
        contenido = afirmar_csv_excel(self, respuesta)

        filas = contenido.splitlines()
        self.assertTrue(any(
            fila.startswith(f'{self.venta_dos.pk};') for fila in filas
        ))
        self.assertIn('Venta de Vehículo', contenido)
        for pedido in (self.venta_uno, self.venta_tres):
            self.assertFalse(any(
                fila.startswith(f'{pedido.pk};') for fila in filas
            ))
        self.assertIn('PYG;1;500000.00\r\n', contenido)
        self.assertNotIn('USD;', contenido)

    def test_exportar_csv_incluye_todos_los_resultados_sin_paginar(self):
        self._dar_permiso()
        self.client.force_login(self.usuario)

        respuesta = self.client.get(self.URL_EXPORTAR, {'page': 2})
        contenido = afirmar_csv_excel(self, respuesta)

        for pedido in (self.venta_uno, self.venta_dos, self.venta_tres):
            self.assertIn(f'{pedido.pk};', contenido)
        self.assertIn('USD;2;300.00\r\n', contenido)
        self.assertIn('PYG;1;500000.00\r\n', contenido)
