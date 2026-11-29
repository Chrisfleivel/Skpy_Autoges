"""
Tests del hub `/ventas/reportes/analisis/`.

Cubre el permiso propio, la visibilidad condicional de los accesos y el
análisis comparativo de ventas y facturas emitidas por periodo y moneda.
"""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import resolve, reverse
from django.utils import timezone

from clientes_pedidos.models import Cliente
from configuraciones_maestras.models import Empresa, Factura, Moneda, PuntoExpedicion, Sucursal
from seguridad_usuarios.models import Empleado, Permiso, Rol
from ventas.models import Venta


class AnalisisVentasTests(TestCase):
    """Hub de análisis de ventas y sus accesos a informes."""

    URL_HUB = '/ventas/reportes/analisis/'

    def setUp(self):
        self.User = get_user_model()
        self.admin = self.User.objects.create_superuser(
            username='admin-analisis-ventas', password='x',
            email='admin-analisis-ventas@example.com',
        )
        self.usuario = self.User.objects.create_user(username='analista-ventas', password='x')
        self.rol = Rol.objects.create(nombre='Analista de Ventas')
        self.usuario.perfil.roles.add(self.rol)

        self.sucursal = Sucursal.objects.create(nombre='Sucursal Análisis')
        self.empleado = Empleado.objects.create(nombre='Vendedor Análisis', sucursal=self.sucursal)
        self.cliente = Cliente.objects.create(
            nombre='Cliente Análisis', documento_identidad='99999999',
        )
        self.empresa = Empresa.objects.create(nombre='Empresa Análisis', ruc='99999999-9')
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa,
            nombre='Punto Análisis',
            timbrado='001',
            establecimiento='001',
            punto_expedicion='001',
        )
        self.moneda, _ = Moneda.objects.get_or_create(
            codigo='USD', defaults={'nombre': 'Dólar Estadounidense'},
        )

        self.venta = Venta.objects.create(
            numero='AV-1',
            sucursal=self.sucursal,
            empleado=self.empleado,
            total=Decimal('1000.00'),
            monto_pagado=Decimal('400.00'),
            moneda='USD',
        )
        self.factura = self._crear_factura(
            secuencia=1,
            numero='001-001-001-00000001',
            total=Decimal('1100.00'),
            iva=Decimal('100.00'),
            saldo=Decimal('700.00'),
            estado='PARCIAL',
        )
        self.factura_anulada = self._crear_factura(
            secuencia=2,
            numero='001-001-001-00000002',
            total=Decimal('500.00'),
            estado='ANULADA',
        )

    def _crear_factura(self, secuencia, numero, total, estado, iva=Decimal('0.00'), saldo=Decimal('0.00')):
        return Factura.objects.create(
            cliente=self.cliente,
            sucursal=self.sucursal,
            empleado=self.empleado,
            numero_factura=numero,
            punto_expedicion=self.punto,
            timbrado=self.punto.timbrado,
            establecimiento=self.punto.establecimiento,
            punto=self.punto.punto_expedicion,
            secuencia=secuencia,
            moneda=self.moneda,
            total=total,
            iva=iva,
            saldo_pendiente=saldo,
            estado=estado,
        )

    def _dar_permisos(self, *codenames):
        for codename in codenames:
            permiso, _ = Permiso.objects.get_or_create(
                codename=codename, defaults={'nombre': codename},
            )
            self.rol.permisos.add(permiso)

    def test_permiso_nuevo_se_carga_con_cargar_permisos(self):
        call_command('cargar_permisos', verbosity=0)

        self.assertTrue(Permiso.objects.filter(codename='ventas.analisis_ventas').exists())

    def test_url_y_entrada_del_menu(self):
        self.assertEqual(resolve(self.URL_HUB).url_name, 'analisis_ventas')

        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('lista_pedidos'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Análisis de ventas')
        self.assertContains(respuesta, reverse('analisis_ventas'))

    def test_sin_permiso_no_ve_la_entrada_ni_puede_entrar_al_hub(self):
        self._dar_permisos('ventas.reporte_ventas_por_vendedor')
        self.client.force_login(self.usuario)

        reporte = self.client.get(reverse('reporte_ventas_por_vendedor'))
        hub = self.client.get(self.URL_HUB)

        self.assertEqual(reporte.status_code, 200)
        self.assertNotContains(reporte, 'Análisis de ventas')
        self.assertEqual(hub.status_code, 302)

    def test_con_permiso_ve_solo_las_tarjetas_permitidas(self):
        self._dar_permisos(
            'ventas.analisis_ventas',
            'ventas.reporte_ventas_por_vendedor',
            'cobranzas.listar_facturas',
        )
        self.client.force_login(self.usuario)

        hub = self.client.get(self.URL_HUB)

        self.assertEqual(hub.status_code, 200)
        nombres = [seccion['nombre'] for seccion in hub.context['secciones']]
        self.assertEqual(nombres, ['Ventas por vendedor', 'Facturas emitidas'])
        self.assertContains(hub, reverse('reporte_ventas_por_vendedor'))
        self.assertContains(hub, reverse('lista_facturas'))
        self.assertNotContains(hub, reverse('reporte_ventas_por_sucursal'))
        self.assertNotContains(hub, reverse('reporte_margen_por_vendedor'))

    def test_el_hub_no_escala_permisos_a_los_informes(self):
        self._dar_permisos('ventas.analisis_ventas')
        self.client.force_login(self.usuario)

        hub = self.client.get(self.URL_HUB)

        self.assertEqual(hub.status_code, 200)
        self.assertEqual(hub.context['secciones'], [])
        self.assertContains(hub, 'Sin secciones disponibles')

    def test_analisis_muestra_ventas_y_facturas_vigentes_por_moneda(self):
        self.client.force_login(self.admin)

        hub = self.client.get(self.URL_HUB)

        self.assertEqual(hub.status_code, 200)
        contexto = hub.context
        self.assertEqual(contexto['total_ventas'], 1)
        self.assertEqual(contexto['total_facturas'], 2)
        self.assertEqual(contexto['facturas_anuladas'], 1)
        self.assertEqual(contexto['ventas_por_moneda'][0]['moneda'], 'USD')
        self.assertEqual(contexto['ventas_por_moneda'][0]['total'], Decimal('1000.00'))
        self.assertEqual(contexto['facturas_por_moneda'][0]['moneda__codigo'], 'USD')
        self.assertEqual(contexto['facturas_por_moneda'][0]['cantidad'], 1)
        self.assertEqual(contexto['facturas_por_moneda'][0]['total'], Decimal('1100.00'))
        self.assertEqual(contexto['facturas_por_moneda'][0]['iva'], Decimal('100.00'))
        self.assertEqual(len(contexto['serie_diaria']), 1)
        fila = contexto['serie_diaria'][0]
        self.assertEqual(fila['fecha'], timezone.localdate())
        self.assertEqual(fila['moneda'], 'USD')
        self.assertEqual(fila['total_ventas'], Decimal('1000.00'))
        self.assertEqual(fila['total_facturado'], Decimal('1100.00'))
        self.assertContains(hub, 'Análisis de ventas')
        self.assertContains(hub, 'USD')

    def test_el_filtro_de_fechas_respeta_el_periodo(self):
        ayer = (timezone.localdate() - timezone.timedelta(days=1)).isoformat()
        self.client.force_login(self.admin)

        hub = self.client.get(self.URL_HUB, {'fecha_hasta': ayer})

        self.assertEqual(hub.status_code, 200)
        self.assertEqual(hub.context['total_ventas'], 0)
        self.assertEqual(hub.context['total_facturas'], 0)
        self.assertEqual(hub.context['serie_diaria'], [])
