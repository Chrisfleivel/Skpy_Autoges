"""
Tests de la numeración fiscal de documentos.

El `PuntoExpedicion` es la unidad que emite y numera los documentos con el
formato DNIT/SIFEN: ``AAA-BBB-CCC-DDDDDDDDDD`` (timbrado, establecimiento,
punto de expedición y secuencial).

Este módulo cubre el modelo. La reserva atómica del correlativo se prueba en
`test_reserva_numerica.py`.
"""
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from .models import Empresa, PuntoExpedicion, Sucursal


class PuntoExpedicionTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(nombre='SKPY', ruc='4040174-0')
        self.sucursal = Sucursal.objects.create(
            empresa=self.empresa, nombre='Matriz', activa=True)

    def _crear(self, **kwargs):
        datos = {
            'empresa': self.empresa,
            'sucursal': self.sucursal,
            'nombre': 'Punto Matriz',
            'timbrado': '001',
            'establecimiento': '001',
            'punto_expedicion': '001',
        }
        datos.update(kwargs)
        return PuntoExpedicion.objects.create(**datos)

    # ------------------------------------------------------------------
    # Formato del número
    # ------------------------------------------------------------------
    def test_prefijo_compone_timbrado_establecimiento_y_punto(self):
        punto = self._crear(timbrado='123', establecimiento='045', punto_expedicion='007')
        self.assertEqual(punto.prefijo, '123-045-007')

    def test_proximo_numero_usa_diez_digitos_de_secuencial(self):
        punto = self._crear()
        self.assertEqual(punto.proximo_numero, '001-001-001-0000000001')

    def test_proximo_numero_incrementa_con_el_contador(self):
        punto = self._crear()
        punto.secuencia_actual = 41
        punto.save(update_fields=['secuencia_actual'])
        self.assertEqual(punto.proximo_numero, '001-001-001-0000000042')

    def test_numero_secuencial_actual_usa_ceros_a_la_izquierda(self):
        punto = self._crear()
        punto.secuencia_actual = 7
        punto.save(update_fields=['secuencia_actual'])
        self.assertEqual(punto.numero_secuencial_actual, '0000000007')

    def test_longitud_de_secuencial_configurable(self):
        punto = self._crear(longitud_secuencial=6)
        self.assertEqual(punto.proximo_numero, '001-001-001-000001')

    def test_proximo_numero_no_reserva_nada(self):
        punto = self._crear()
        punto.proximo_numero
        punto.refresh_from_db()
        self.assertEqual(punto.secuencia_actual, 0)

    # ------------------------------------------------------------------
    # Contador
    # ------------------------------------------------------------------
    def test_contador_arranca_en_el_numero_inicial_menos_uno(self):
        punto = self._crear(secuencia_inicial=1)
        self.assertEqual(punto.secuencia_actual, 0)

    def test_contador_arranca_en_el_numero_inicial_indicado(self):
        punto = self._crear(secuencia_inicial=50)
        self.assertEqual(punto.secuencia_actual, 49)
        self.assertEqual(punto.proximo_numero, '001-001-001-0000000050')

    def test_contador_no_se_reinicia_al_editar(self):
        punto = self._crear()
        punto.secuencia_actual = 10
        punto.save(update_fields=['secuencia_actual'])
        punto.nombre = 'Renombrado'
        punto.save()
        punto.refresh_from_db()
        self.assertEqual(punto.secuencia_actual, 10)

    # ------------------------------------------------------------------
    # Validaciones
    # ------------------------------------------------------------------
    def test_rechaza_timbrado_que_no_tiene_tres_digitos(self):
        for valor in ['99899988887', '12', 'abc']:
            with self.subTest(valor=valor):
                punto = PuntoExpedicion(
                    empresa=self.empresa, nombre='X', timbrado=valor,
                    establecimiento='001', punto_expedicion='001')
                with self.assertRaises(ValidationError) as contexto:
                    punto.full_clean(exclude=['sucursal'])
                self.assertIn('timbrado', contexto.exception.message_dict)

    def test_rechaza_establecimiento_que_no_tiene_tres_digitos(self):
        punto = PuntoExpedicion(
            empresa=self.empresa, nombre='X', timbrado='001',
            establecimiento='1', punto_expedicion='001')
        with self.assertRaises(ValidationError) as contexto:
            punto.full_clean(exclude=['sucursal'])
        self.assertIn('establecimiento', contexto.exception.message_dict)

    def test_rechaza_punto_de_expedicion_que_no_tiene_tres_digitos(self):
        punto = PuntoExpedicion(
            empresa=self.empresa, nombre='X', timbrado='001',
            establecimiento='001', punto_expedicion='1234')
        with self.assertRaises(ValidationError) as contexto:
            punto.full_clean(exclude=['sucursal'])
        self.assertIn('punto_expedicion', contexto.exception.message_dict)

    def test_rechaza_longitud_de_secuencial_fuera_de_rango(self):
        punto = PuntoExpedicion(
            empresa=self.empresa, nombre='X', timbrado='001',
            establecimiento='001', punto_expedicion='001', longitud_secuencial=0)
        with self.assertRaises(ValidationError) as contexto:
            punto.full_clean(exclude=['sucursal'])
        self.assertIn('longitud_secuencial', contexto.exception.message_dict)

    # ------------------------------------------------------------------
    # Unicidad
    # ------------------------------------------------------------------
    def test_no_permite_dos_puntos_iguales_en_la_misma_empresa(self):
        self._crear()
        duplicado = PuntoExpedicion(
            empresa=self.empresa, nombre='Otro', timbrado='001',
            establecimiento='001', punto_expedicion='001')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                duplicado.save()

    def test_permite_el_mismo_punto_en_otra_empresa(self):
        self._crear()
        otra_empresa = Empresa.objects.create(nombre='Otra', ruc='8001234-5')
        otro = PuntoExpedicion(
            empresa=otra_empresa, nombre='Punto', timbrado='001',
            establecimiento='001', punto_expedicion='001')
        otro.full_clean(exclude=['sucursal'])
        otro.save()
        self.assertEqual(PuntoExpedicion.objects.count(), 2)

    # ------------------------------------------------------------------
    # Relaciones
    # ------------------------------------------------------------------
    def test_empresa_protege_sus_puntos_de_expedicion(self):
        punto = self._crear()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.empresa.delete()

    def test_sucursal_protege_sus_puntos_de_expedicion(self):
        punto = self._crear()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.sucursal.delete()


class PuntoExpedicionViewsTests(TestCase):
    """CRUD de puntos de expedición."""

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='admin', password='secret123', is_superuser=True, is_staff=True)
        self.client.force_login(self.user)
        self.empresa = Empresa.objects.create(nombre='SKPY', ruc='4040174-0')
        self.sucursal = Sucursal.objects.create(
            empresa=self.empresa, nombre='Matriz', activa=True)

    def _datos(self, **kwargs):
        datos = {
            'sucursal': self.sucursal.id,
            'nombre': 'Punto Matriz',
            'timbrado': '001',
            'establecimiento': '012',
            'punto_expedicion': '003',
            'secuencia_inicial': 1,
            'longitud_secuencial': 10,
            'activo': 'on',
        }
        datos.update(kwargs)
        return datos

    def test_la_lista_muestra_los_puntos(self):
        PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal, nombre='Punto Matriz',
            timbrado='001', establecimiento='012', punto_expedicion='003')
        response = self.client.get(reverse('lista_puntos_expedicion'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Punto Matriz')
        self.assertContains(response, '001-012-003')

    def test_agregar_registra_el_punto(self):
        response = self.client.post(reverse('agregar_punto_expedicion'), self._datos())
        self.assertEqual(response.status_code, 302)
        punto = PuntoExpedicion.objects.get()
        self.assertEqual(punto.timbrado, '001')
        self.assertEqual(punto.empresa, self.empresa)
        self.assertEqual(punto.sucursal, self.sucursal)

    def test_agregar_rechaza_un_timbrado_invalido(self):
        response = self.client.post(
            reverse('agregar_punto_expedicion'), self._datos(timbrado='99899988887'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(PuntoExpedicion.objects.count(), 0)

    def test_editar_actualiza_el_punto(self):
        punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal, nombre='Punto Matriz',
            timbrado='001', establecimiento='012', punto_expedicion='003')
        response = self.client.post(
            reverse('editar_punto_expedicion', kwargs={'pk': punto.id}),
            self._datos(nombre='Punto Centro'),
        )
        self.assertEqual(response.status_code, 302)
        punto.refresh_from_db()
        self.assertEqual(punto.nombre, 'Punto Centro')

    def test_eliminar_borra_el_punto(self):
        punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal, nombre='Punto Matriz',
            timbrado='001', establecimiento='012', punto_expedicion='003')
        response = self.client.post(
            reverse('eliminar_punto_expedicion', kwargs={'pk': punto.id}))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(PuntoExpedicion.objects.count(), 0)
