"""Tests de la composición del menú principal.

Solo los menús Seguridad, Recursos Humanos, Configuración, Inventario y Ventas
se compactaron: las entradas secundarias se acceden desde hubs/botones internos.
"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class MenuPrincipalTests(TestCase):
    """Verifica que los menús principales solo muestren entradas primordiales."""

    def setUp(self):
        Usuario = get_user_model()
        self.admin = Usuario.objects.create_superuser(
            username='admin-menu', password='x', email='admin-menu@example.com',
        )
        self.client.force_login(self.admin)

    def _items_menu(self, contenido, aria_labelledby):
        """Extrae el texto de los dropdown-item de un menú."""
        from html.parser import HTMLParser

        class _Parser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.en_menu = False
                self.en_item = False
                self.actual = []
                self.items = []

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == 'ul' and attrs.get('aria-labelledby') == aria_labelledby:
                    self.en_menu = True
                if self.en_menu and tag == 'a' and 'dropdown-item' in attrs.get('class', ''):
                    self.en_item = True
                    self.actual = []

            def handle_endtag(self, tag):
                if self.en_menu and tag == 'ul':
                    self.en_menu = False
                if self.en_item and tag == 'a':
                    self.items.append(' '.join(''.join(self.actual).split()))
                    self.en_item = False

            def handle_data(self, data):
                if self.en_item:
                    self.actual.append(data)

        parser = _Parser()
        parser.feed(contenido)
        return parser.items

    def test_menu_ventas_solo_entradas_primordiales(self):
        contenido = self.client.get(reverse('home')).content.decode()
        self.assertEqual(self._items_menu(contenido, 'navbarDropdownVentas'), [
            'Pedidos', 'Pedidos Pendientes', 'Clientes', 'Análisis de ventas',
        ])

    def test_menu_inventario_solo_entradas_primordiales(self):
        contenido = self.client.get(reverse('home')).content.decode()
        self.assertEqual(self._items_menu(contenido, 'navbarDropdownInventario'), [
            'Vehículos', 'Repuestos', 'Depósitos', 'Taller (Mantenimientos)',
        ])

    def test_menu_configuracion_solo_entradas_primordiales(self):
        contenido = self.client.get(reverse('home')).content.decode()
        self.assertEqual(self._items_menu(contenido, 'navbarDropdownConfiguracion'), [
            'Empresa', 'Pagos exteriores', 'Bancos',
        ])

    def test_menu_recursos_humanos_solo_entradas_primordiales(self):
        contenido = self.client.get(reverse('home')).content.decode()
        self.assertEqual(self._items_menu(contenido, 'navbarDropdownRecursosHumanos'), [
            'Dependencias', 'Cargos', 'Empleados',
        ])

    def test_menu_seguridad_solo_entradas_primordiales(self):
        contenido = self.client.get(reverse('home')).content.decode()
        self.assertEqual(self._items_menu(contenido, 'navbarDropdown'), [
            'Usuarios', 'Manuales', 'Roles',
        ])

    def test_entradas_secundarias_no_estan_en_el_menu_pero_si_en_sus_hubs(self):
        home = self.client.get(reverse('home')).content.decode()
        for texto in [
            'Ventas por vendedor', 'Ventas por sucursal', 'Margen por vendedor',
            'Margen por sucursal', 'Marcas de Vehículos', 'Modelos de Vehículos',
            'Tipos de Transmisión', 'Tipos de Vehículos', 'Categorías de Repuestos',
            'Inventario general', 'Movimientos de stock', 'Estado de la empresa',
            'Sucursales', 'Puntos de Expedición', 'Cajas por sucursal',
            'Resumen de caja', 'Empleados por sucursal', 'Empleados por cargo',
            'Configurar Roles',
        ]:
            self.assertNotIn(texto, home)

        self.assertContains(
            self.client.get(reverse('analisis_ventas')), 'Ventas por vendedor')
        self.assertContains(
            self.client.get(reverse('configuracion_vehiculos')), 'Marcas de vehículos')
        self.assertContains(
            self.client.get(reverse('configuracion_repuestos')), 'Categorías de repuestos')
        self.assertContains(
            self.client.get(reverse('lista_empleados')), 'Empleados por sucursal')
