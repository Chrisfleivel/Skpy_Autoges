from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventario.models import MarcaVehiculo, ModeloVehiculo, Vehiculo


class ListaVehiculosDisponiblesTests(TestCase):
    """Lista `/inventario/vehiculos/`: solo venta, filtros por nombre de marca/modelo."""

    URL = '/inventario/vehiculos/'

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username='admin-lista-vehiculos', password='x',
            email='admin-lista-vehiculos@example.com',
        )
        self.client.force_login(self.admin)

        self.hyundai = MarcaVehiculo.objects.create(nombre='Hyundai')
        self.kia = MarcaVehiculo.objects.create(nombre='Kia')
        self.tucson = ModeloVehiculo.objects.create(marca=self.hyundai, nombre='Tucson')
        self.creta = ModeloVehiculo.objects.create(marca=self.hyundai, nombre='Creta')
        self.sportage = ModeloVehiculo.objects.create(marca=self.kia, nombre='Sportage')

        self.veh_tucson = self._crear_vehiculo(
            self.tucson, 2024, 'KMHUDM20260000001', 'disponible',
        )
        self.veh_creta = self._crear_vehiculo(
            self.creta, 2025, 'KNMUDM20260000002', 'disponible',
        )
        self.veh_sportage = self._crear_vehiculo(
            self.sportage, 2024, 'KPTUDM20260000003', 'disponible',
        )
        self.veh_vendido = self._crear_vehiculo(
            self.tucson, 2024, 'KMTUDM20260000004', 'vendido',
        )
        self.veh_reservado = self._crear_vehiculo(
            self.creta, 2025, 'KMRUDM20260000005', 'reservado',
        )

    def _crear_vehiculo(self, modelo, anio, chasis, estado):
        return Vehiculo.objects.create(
            nombre=f'Vehículo {chasis}', marca=modelo.marca, modelo=modelo,
            año=anio, codigo_chasis=chasis, estado=estado,
            costo_compra=100, tipo='vehiculo',
        )

    def _chasis(self, respuesta):
        return {
            vehiculo.codigo_chasis for vehiculo in respuesta.context['vehiculos']
        }

    def test_solo_se_muestran_vehiculos_disponibles(self):
        respuesta = self.client.get(self.URL)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(self._chasis(respuesta), {
            self.veh_tucson.codigo_chasis,
            self.veh_creta.codigo_chasis,
            self.veh_sportage.codigo_chasis,
        })
        self.assertNotContains(respuesta, self.veh_vendido.codigo_chasis)
        self.assertNotContains(respuesta, self.veh_reservado.codigo_chasis)
        self.assertNotContains(respuesta, 'Vendido')

    def test_las_opciones_de_sugerencias_son_nombres_no_ids(self):
        respuesta = self.client.get(self.URL)

        self.assertContains(respuesta, 'id="sugerencias-marcas"')
        self.assertContains(respuesta, '<option value="Hyundai"></option>')
        self.assertContains(respuesta, '<option value="Kia"></option>')
        self.assertContains(respuesta, '<option value="Tucson"></option>')
        self.assertContains(respuesta, '<option value="Creta"></option>')
        self.assertNotContains(respuesta, f'<option value="{self.hyundai.pk}">')
        self.assertNotContains(respuesta, f'<option value="{self.tucson.pk}">')
        self.assertIn('Hyundai', respuesta.context['marcas'])
        self.assertIn('Tucson', respuesta.context['modelos'])

    def test_filtro_por_marca_es_por_nombre_y_no_distingue_mayusculas(self):
        respuesta = self.client.get(self.URL, {'marca': 'hyu'})

        self.assertEqual(self._chasis(respuesta), {self.veh_tucson.codigo_chasis, self.veh_creta.codigo_chasis})
        self.assertEqual(respuesta.context['marca'], 'hyu')

        respuesta = self.client.get(self.URL, {'marca': 'KIA'})
        self.assertEqual(self._chasis(respuesta), {self.veh_sportage.codigo_chasis})

    def test_filtro_por_modelo_es_por_nombre_y_no_distingue_mayusculas(self):
        respuesta = self.client.get(self.URL, {'modelo': 'tuc'})

        self.assertEqual(self._chasis(respuesta), {self.veh_tucson.codigo_chasis})
        self.assertEqual(respuesta.context['modelo'], 'tuc')

        respuesta = self.client.get(self.URL, {'modelo': 'SPORTAGE'})
        self.assertEqual(self._chasis(respuesta), {self.veh_sportage.codigo_chasis})

    def test_filtros_se_combinan_y_se_mantienen_en_el_formulario(self):
        respuesta = self.client.get(self.URL, {
            'search_query': 'tuc', 'marca': 'Hyundai', 'modelo': 'Tucson',
            'anio_min': '2024', 'anio_max': '2024',
        })

        self.assertEqual(self._chasis(respuesta), {self.veh_tucson.codigo_chasis})
        self.assertContains(respuesta, 'value="Hyundai"')
        self.assertContains(respuesta, 'value="Tucson"')
        self.assertContains(respuesta, 'value="tuc"')

    def test_valores_numericos_son_compatibles_con_enlaces_anteriores(self):
        respuesta = self.client.get(self.URL, {
            'marca': str(self.hyundai.pk), 'modelo': str(self.creta.pk),
        })

        self.assertEqual(self._chasis(respuesta), {self.veh_creta.codigo_chasis})

    def test_sugerencias_de_modelo_se_limitan_a_la_marca_elegida(self):
        respuesta = self.client.get(self.URL, {'marca': 'Kia'})

        self.assertEqual(list(respuesta.context['modelos']), ['Sportage'])
        self.assertEqual(list(respuesta.context['marcas']), ['Hyundai', 'Kia'])

    def test_kpis_reflejan_disponibles_y_resultados(self):
        respuesta = self.client.get(self.URL, {'marca': 'Hyundai'})

        self.assertEqual(respuesta.context['total_disponibles'], 3)
        self.assertEqual(len(respuesta.context['vehiculos']), 2)
        self.assertContains(respuesta, 'Disponibles para venta')
        self.assertContains(respuesta, 'Marca filtrada')
        self.assertContains(respuesta, 'Modelo filtrado')
