"""
Tests de la reserva atómica del correlativo fiscal.

Verifica que dos cajeros que facturan al mismo tiempo nunca obtengan el
mismo número, que el formato sea el DNIT/SIFEN y que la resolución del
punto de expedición siga el orden definido.
"""
import threading
import time

from django.core.exceptions import ValidationError
from django.db import OperationalError, connection, connections
from django.test import TransactionTestCase, TestCase

from .models import Empresa, PuntoExpedicion, Sucursal
from .numeracion import (
    componer_numero,
    numero_completo,
    reservar_numero,
    resolver_punto_expedicion,
)


class ComponerNumeroTests(TestCase):
    def test_compone_las_cuatro_partes_del_formato_dnit(self):
        numero = componer_numero('001', '012', '003', 42)
        self.assertEqual(numero, '001-012-003-0000000042')

    def test_secuencial_se_rellena_con_ceros_a_la_izquierda(self):
        numero = componer_numero('001', '001', '001', 7)
        self.assertEqual(numero, '001-001-001-0000000007')

    def test_numero_completo_usa_la_configuracion_del_punto(self):
        empresa = Empresa.objects.create(nombre='SKPY')
        punto = PuntoExpedicion.objects.create(
            empresa=empresa, nombre='Matriz', timbrado='123',
            establecimiento='045', punto_expedicion='007')
        self.assertEqual(numero_completo(punto, 42), '123-045-007-0000000042')


class ReservarNumeroTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(nombre='SKPY')
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, nombre='Matriz', timbrado='001',
            establecimiento='001', punto_expedicion='001')

    def test_primer_numero_reservado_es_el_uno(self):
        self.assertEqual(reservar_numero(self.punto), 1)

    def test_los_numeros_se_entregan_en_correlativo(self):
        self.assertEqual([reservar_numero(self.punto) for _ in range(3)], [1, 2, 3])

    def test_el_contador_queda_persistido_en_la_base(self):
        reservar_numero(self.punto)
        reservar_numero(self.punto)
        self.punto.refresh_from_db()
        self.assertEqual(self.punto.secuencia_actual, 2)
        self.assertEqual(self.punto.proximo_numero, '001-001-001-0000000003')

    def test_el_numero_reservado_arranca_en_el_secuencial_inicial(self):
        punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, nombre='P2', timbrado='002',
            establecimiento='001', punto_expedicion='001', secuencia_inicial=50)
        self.assertEqual(reservar_numero(punto), 50)
        self.assertEqual(reservar_numero(punto), 51)

    def test_no_puede_emitir_desde_un_punto_inactivo(self):
        self.punto.activo = False
        self.punto.save(update_fields=['activo'])
        with self.assertRaises(ValidationError):
            reservar_numero(self.punto)

    def test_rechaza_un_punto_inexistente(self):
        with self.assertRaises(Exception):
            reservar_numero(999999)


class ReservaConcurrenteTests(TransactionTestCase):
    """Dos reservas simultáneas sobre el mismo punto deben dar números distintos."""

    reset_sequences = True

    def setUp(self):
        self.empresa = Empresa.objects.create(nombre='SKPY')
        self.punto = PuntoExpedicion.objects.create(
            empresa=self.empresa, nombre='Matriz', timbrado='001',
            establecimiento='001', punto_expedicion='001')

    def test_dos_hilos_no_obtienen_el_mismo_numero(self):
        cantidad = 8
        barrera = threading.Barrier(cantidad)
        resultados = []
        errores = []
        candado = threading.Lock()

        def reservar():
            try:
                barrera.wait(timeout=10)
                numero = None
                # La base de datos de los tests usa *shared cache*, donde
                # SQLite bloquea a nivel de tabla y no reintenta solo. El
                # servicio ya reintenta; acá se repite la reserva para que el
                # test mida la propiedad (números distintos) y no el bloqueo.
                for _ in range(20):
                    try:
                        numero = reservar_numero(self.punto.pk)
                        break
                    except OperationalError:
                        time.sleep(0.2)
                if numero is None:
                    raise AssertionError('No se pudo reservar el número tras varios intentos.')
                with candado:
                    resultados.append(numero)
            except Exception as exc:  # pragma: no cover - se reporta abajo
                with candado:
                    errores.append(exc)
            finally:
                connections.close_all()

        hilos = [threading.Thread(target=reservar) for _ in range(cantidad)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(timeout=60)

        self.assertEqual(errores, [], f'Fallaron reservas concurrentes: {errores}')
        self.assertEqual(len(resultados), cantidad)
        self.assertEqual(len(set(resultados)), cantidad, 'Se repitió un número correlativo')

        self.punto.refresh_from_db()
        self.assertEqual(self.punto.secuencia_actual, cantidad)


class ResolverPuntoExpedicionTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(nombre='SKPY')
        self.sucursal_a = Sucursal.objects.create(empresa=self.empresa, nombre='Matriz')
        self.sucursal_b = Sucursal.objects.create(empresa=self.empresa, nombre='Limpio')
        self.punto_a = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal_a, nombre='Punto Matriz',
            timbrado='001', establecimiento='001', punto_expedicion='001')
        self.punto_b = PuntoExpedicion.objects.create(
            empresa=self.empresa, sucursal=self.sucursal_b, nombre='Punto Limpio',
            timbrado='002', establecimiento='001', punto_expedicion='001')

    def test_resuelve_por_la_sucursal_ind(self):
        punto = resolver_punto_expedicion(sucursal=self.sucursal_b)
        self.assertEqual(punto, self.punto_b)

    def test_resuelve_por_la_sucursal_del_empleado(self):
        class EmpleadoFalso:
            sucursal = self.sucursal_a

        punto = resolver_punto_expedicion(empleado=EmpleadoFalso())
        self.assertEqual(punto, self.punto_a)

    def test_usa_el_unico_punto_activo_cuando_no_hay_sucursal(self):
        self.punto_b.activo = False
        self.punto_b.save(update_fields=['activo'])
        punto = resolver_punto_expedicion()
        self.assertEqual(punto, self.punto_a)

    def test_falla_si_no_hay_puntos_activos(self):
        PuntoExpedicion.objects.update(activo=False)
        with self.assertRaises(ValidationError) as contexto:
            resolver_punto_expedicion()
        self.assertIn('punto de expedición activo', str(contexto.exception))

    def test_falla_si_hay_varios_puntos_y_no_se_puede_decidir(self):
        with self.assertRaises(ValidationError) as contexto:
            resolver_punto_expedicion()
        mensaje = str(contexto.exception)
        self.assertIn('Punto Matriz', mensaje)
        self.assertIn('Punto Limpio', mensaje)

    def test_no_considera_los_puntos_inactivos_al_resolver(self):
        self.punto_b.activo = False
        self.punto_b.save(update_fields=['activo'])
        # La sucursal B ya no tiene punto activo: se cae al único restante.
        punto = resolver_punto_expedicion(sucursal=self.sucursal_b)
        self.assertEqual(punto, self.punto_a)
