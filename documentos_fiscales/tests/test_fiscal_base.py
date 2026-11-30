from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.utils import timezone

from configuraciones_maestras.models import Empresa, Sucursal, PuntoExpedicion, Moneda
from documentos_fiscales import choices as c
from documentos_fiscales.models import DocumentoElectronico, InutilizacionNumeracion, EventoDocumento
from documentos_fiscales.services.cdc import generar_cdc
from documentos_fiscales.services.plazos import limite_cancelacion, limite_inutilizacion
from documentos_fiscales.services.estados import transicionar, bloqueo_cancelacion
from documentos_fiscales.services.sifen import registrar_respuesta_sifen, registrar_respuesta_evento
from documentos_fiscales.services.eventos import solicitar_cancelacion, solicitar_inutilizacion_dte
from documentos_fiscales.services.numeracion import reservar_numero_tipo, obtener_o_crear_secuencia


User = get_user_model()


class FiscalBaseTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser('admin_fiscal', 'a@a.com', 'pass12345')
        cls.empresa = Empresa.objects.create(
            nombre='Empresa Test SA', ruc='80012345-6', direccion='Dir', telefono='021', email='e@e.com',
        )
        cls.sucursal = Sucursal.objects.create(empresa=cls.empresa, nombre='Casa Central', direccion='Dir')
        cls.punto = PuntoExpedicion.objects.create(
            empresa=cls.empresa, sucursal=cls.sucursal, nombre='Punto 1',
            timbrado='12345678', establecimiento='001', punto_expedicion='001',
            inicio_vigencia=date.today() - timedelta(days=10),
            secuencia_actual=0, activo=True,
        )
        Moneda.ensure_defaults()

    def _crear_dte(self, **kwargs):
        defaults = dict(
            tipo_documento=c.TipoDocumento.FACTURA,
            estado=c.EstadoDocumento.BORRADOR,
            ambiente=c.AmbienteSifen.TEST,
            punto_expedicion=self.punto,
            numero=1,
            numero_formateado='001-001-0000001',
            fecha_emision=timezone.now(),
            receptor_nombre='Cliente',
            receptor_ruc='1234567-8',
            receptor_dv='8',
            receptor_naturaleza=c.NaturalezaReceptor.CONTRIBUYENTE,
            receptor_tipo_contribuyente=c.TipoContribuyente.PERSONA_JURIDICA,
            total_general=Decimal('110000'),
            total_iva=Decimal('10000'),
            total_gravada_10=Decimal('110000'),
            total_iva_10=Decimal('10000'),
            creado_por=self.user,
        )
        defaults.update(kwargs)
        doc = DocumentoElectronico(**defaults)
        doc.asegurar_cod_seguridad()
        doc.generar_cdc()
        doc.save()
        return doc


class CdcTests(FiscalBaseTest):
    def test_cdc_tiene_44_digitos(self):
        cdc = generar_cdc(
            tipo_documento='01', ruc='80012345', dv_ruc='6', establecimiento='001', punto='001',
            numero=1, tipo_contribuyente=2, fecha=date(2026, 1, 1), tipo_emision=1, codigo_seguridad='123456789',
        )
        self.assertEqual(len(cdc), 44)
        self.assertTrue(cdc.isdigit())

    def test_cdc_rechaza_secuencial_mayor_7_digitos(self):
        with self.assertRaises(ValueError):
            generar_cdc(
                tipo_documento='01', ruc='80012345', dv_ruc='6', establecimiento='001', punto='001',
                numero=10_000_000, tipo_contribuyente=2, fecha=date(2026, 1, 1), tipo_emision=1, codigo_seguridad='123456789',
            )


class PlazoTests(FiscalBaseTest):
    def test_limite_cancelacion_factura_48h(self):
        doc = self._crear_dte(estado=c.EstadoDocumento.APROBADO, fecha_aprobacion=timezone.now())
        limite = limite_cancelacion(doc)
        self.assertAlmostEqual((limite - doc.fecha_aprobacion).total_seconds(), 48 * 3600, delta=5)

    def test_limite_inutilizacion_dia_15_mes_siguiente(self):
        limite = limite_inutilizacion(date(2026, 11, 20))
        self.assertEqual(limite, date(2026, 12, 15))

    def test_limite_inutilizacion_respeta_fin_vigencia(self):
        limite = limite_inutilizacion(date(2026, 11, 20), vigente_hasta=date(2026, 12, 10))
        self.assertEqual(limite, date(2026, 12, 10))


class EstadoTests(FiscalBaseTest):
    def test_transicion_cas_no_permite_salto_invalido(self):
        doc = self._crear_dte(estado=c.EstadoDocumento.BORRADOR)
        with self.assertRaises(ValidationError):
            transicionar(doc, c.EstadoDocumento.FIRMADO)

    def test_aprobado_solo_por_respuesta_sifen(self):
        doc = self._crear_dte(estado=c.EstadoDocumento.ENVIADO)
        with self.assertRaises(ValidationError):
            transicionar(doc, c.EstadoDocumento.APROBADO, interno=False)

    def test_registrar_respuesta_sifen_aprueba(self):
        doc = self._crear_dte(estado=c.EstadoDocumento.ENVIADO)
        registrar_respuesta_sifen(doc, estado=c.EstadoDocumento.APROBADO, codigo='0', mensaje='ok', protocolo='P1', origen=c.OrigenRespuestaSifen.SIMULADO)
        doc.refresh_from_db()
        self.assertEqual(doc.estado, c.EstadoDocumento.APROBADO)
        self.assertEqual(doc.protocolo, 'P1')


@override_settings(SIFEN_AMBIENTE='TEST', SIFEN_BACKEND='SIMULADO')
class EventoInutilizacionTests(FiscalBaseTest):
    def test_cancelacion_solo_aprobado(self):
        doc = self._crear_dte(estado=c.EstadoDocumento.BORRADOR)
        with self.assertRaises(ValidationError):
            solicitar_cancelacion(doc, 'motivo', self.user)

    def test_cancelacion_aprobada_crea_evento_pendiente(self):
        doc = self._crear_dte(estado=c.EstadoDocumento.APROBADO, fecha_aprobacion=timezone.now())
        ev = solicitar_cancelacion(doc, 'Error en datos', self.user)
        self.assertEqual(ev.estado, c.EstadoEvento.PENDIENTE)
        self.assertEqual(ev.tipo, c.TipoEvento.CANCELACION)

    def test_cancelacion_aceptada_pasa_dte_a_cancelado(self):
        doc = self._crear_dte(estado=c.EstadoDocumento.APROBADO, fecha_aprobacion=timezone.now())
        ev = solicitar_cancelacion(doc, 'Error', self.user)
        registrar_respuesta_evento(ev, estado=c.EstadoEvento.ACEPTADO, codigo='0', mensaje='ok', protocolo='E1', origen=c.OrigenRespuestaSifen.SIMULADO)
        doc.refresh_from_db()
        self.assertEqual(doc.estado, c.EstadoDocumento.CANCELADO)

    def test_dte_no_enviado_con_numero_se_inutiliza_no_cancela(self):
        doc = self._crear_dte(estado=c.EstadoDocumento.GENERADO, numero=55)
        inut = solicitar_inutilizacion_dte(doc, 'No se envió', self.user)
        doc.refresh_from_db()
        self.assertEqual(doc.estado, c.EstadoDocumento.INUTILIZADO)
        self.assertEqual(inut.numero_desde, 55)
        self.assertEqual(inut.estado, c.EstadoEvento.PENDIENTE)

    def test_rechazado_solo_inutilizacion(self):
        doc = self._crear_dte(estado=c.EstadoDocumento.RECHAZADO, numero=56)
        bloqueo = bloqueo_cancelacion(doc)
        self.assertIn('inutilizar', bloqueo.lower())
        inut = solicitar_inutilizacion_dte(doc, 'Rechazado', self.user)
        self.assertEqual(inut.numero_desde, 56)

    def test_enviado_sin_respuesta_bloquea_anulacion(self):
        doc = self._crear_dte(estado=c.EstadoDocumento.ENVIADO)
        bloqueo = bloqueo_cancelacion(doc)
        self.assertIn('Esperá la respuesta', bloqueo)


class NumeracionTipoTests(FiscalBaseTest):
    def test_reserva_secuencia_tipo_atomica(self):
        seq = obtener_o_crear_secuencia(self.punto, c.TipoDocumento.NOTA_CREDITO)
        n1 = reservar_numero_tipo(self.punto, c.TipoDocumento.NOTA_CREDITO)
        n2 = reservar_numero_tipo(self.punto, c.TipoDocumento.NOTA_CREDITO)
        self.assertEqual((n1, n2), (1, 2))

    def test_limite_secuencial_7_digitos(self):
        seq = obtener_o_crear_secuencia(self.punto, c.TipoDocumento.NOTA_REMISION)
        seq.ultimo_numero = 9_999_999
        seq.save(update_fields=['ultimo_numero'])
        with self.assertRaises(ValidationError):
            reservar_numero_tipo(self.punto, c.TipoDocumento.NOTA_REMISION)
