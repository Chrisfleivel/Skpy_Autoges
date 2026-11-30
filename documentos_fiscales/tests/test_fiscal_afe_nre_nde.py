from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from configuraciones_maestras.models import Empresa, Moneda, PuntoExpedicion, Sucursal
from documentos_fiscales import choices as c
from documentos_fiscales.models import DatosNotaCreditoDebito, DocumentoElectronico, ItemDocumento
from documentos_fiscales.services.emision import (
    crear_autofactura_dte,
    crear_nota_debito_desde_dte,
    crear_nota_remision_dte,
)
from documentos_fiscales.services.flujo import firmar_dte, generar_xml_dte
from documentos_fiscales.services.xml_builder import construir_xml

User = get_user_model()


@override_settings(SIFEN_AMBIENTE='TEST', SIFEN_BACKEND='SIMULADO')
class FiscalAfeNreNdeTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser(
            username='fiscal_afe', email='fiscal_afe@test.com', password='pass12345',
        )
        cls.empresa = Empresa.objects.create(
            nombre='Empresa Test', ruc='80012345-6', direccion='Av. Test 123',
            telefono='021123456', email='empresa@test.com',
        )
        cls.sucursal = Sucursal.objects.create(
            empresa=cls.empresa, nombre='Casa Central', direccion='Av. 1', activa=True,
        )
        cls.punto = PuntoExpedicion.objects.create(
            empresa=cls.empresa, sucursal=cls.sucursal, nombre='Caja 1',
            timbrado='12345678', establecimiento='001', punto_expedicion='001',
            secuencia_actual=0, activo=True, inicio_vigencia=date(2024, 1, 1),
            direccion='Av. Test 123', ciudad='1', departamento_geo='1',
        )
        Moneda.objects.get_or_create(codigo='PYG', defaults={'nombre': 'Guaraní', 'simbolo': 'Gs.'})

    def _assert_xml_valido(self, doc):
        doc.refresh_from_db()
        self.assertTrue(doc.xml_generado)
        res = construir_xml(doc)
        self.assertTrue(res.validado_xsd, f'XSD inválido para {doc.tipo_documento}: {res.advertencias[:5]}')
        advertencias_ok = [a for a in res.advertencias if 'QR generado en modo simulado' in a]
        self.assertEqual(res.advertencias, advertencias_ok)

    def test_autofactura_genera_xml_valido_xsd(self):
        dte = crear_autofactura_dte(
            usuario=self.user,
            punto=self.punto,
            vendedor_nombre='Vendedor No Contribuyente',
            vendedor_numero_documento='1234567',
            vendedor_tipo_documento=c.TipoDocumentoIdentidad.CEDULA,
            vendedor_naturaleza=c.NaturalezaVendedor.NO_CONTRIBUYENTE,
            vendedor_direccion='Calle 1',
            descripcion='Compra a no contribuyente',
            items=[{
                'codigo': 'SRV-001',
                'descripcion': 'Servicio',
                'cantidad': 1,
                'precio_unitario': Decimal('100000'),
                'afectacion_iva': 10,
                'unidad_medida': '77',
            }],
        )
        self.assertEqual(dte.tipo_documento, c.TipoDocumento.AUTOFACTURA)
        self.assertTrue(dte.cdc)
        self.assertEqual(len(dte.cdc), 44)
        self.assertTrue(hasattr(dte, 'datos_autofactura'))
        generar_xml_dte(dte, usuario=self.user)
        firmar_dte(dte, usuario=self.user)
        self._assert_xml_valido(dte)

    def test_nota_debito_genera_xml_valido_xsd(self):
        # Crear DTE origen aprobado
        origen = DocumentoElectronico.objects.create(
            tipo_documento=c.TipoDocumento.FACTURA,
            estado=c.EstadoDocumento.APROBADO,
            ambiente='TEST',
            punto_expedicion=self.punto,
            numero=9001,
            numero_formateado='12345678-001-001-0009001',
            fecha_emision=timezone.now(),
            receptor_nombre='Cliente Test', receptor_ruc='1234567-8',
            receptor_dv='8', receptor_tipo_documento=c.TipoDocumentoIdentidad.CEDULA,
            receptor_naturaleza=c.NaturalezaReceptor.CONTRIBUYENTE,
            receptor_tipo_contribuyente=1,
            condicion_operacion=c.CondicionOperacion.CONTADO,
            moneda='PYG',
            total_gravada_10=Decimal('110000'), total_iva_10=Decimal('10000'),
            total_iva=Decimal('10000'), total_general=Decimal('110000'),
            cod_seguridad='123456789',
        )
        origen.generar_cdc()
        origen.save()
        ItemDocumento.objects.create(
            documento=origen, orden=1, codigo='P1', descripcion='Prod', unidad_medida='77',
            cantidad=Decimal('1'), precio_unitario=Decimal('110000'), subtotal=Decimal('110000'),
            afectacion_iva=10,
        )

        nde = crear_nota_debito_desde_dte(origen, usuario=self.user, motivo_nd=8, descripcion_motivo='Ajuste')
        self.assertEqual(nde.tipo_documento, c.TipoDocumento.NOTA_DEBITO)
        self.assertEqual(nde.datos_nota.motivo_nd, 8)
        self.assertEqual(nde.datos_nota.cdc_asociado, origen.cdc)
        generar_xml_dte(nde, usuario=self.user)
        firmar_dte(nde, usuario=self.user)
        self._assert_xml_valido(nde)

    def test_nota_remision_genera_xml_valido_xsd(self):
        dte = crear_nota_remision_dte(
            usuario=self.user,
            punto=self.punto,
            motivo=c.MotivoRemision.TRASLADO_VENTA,
            responsable=c.ResponsableRemision.EMISOR,
            fecha_inicio_traslado=timezone.now(),
            direccion_entrega='Depósito 123',
            ciudad_entrega='Asunción',
            kilometros=5,
            receptor_nombre='Cliente Destino',
            receptor_ruc='1234567-8',
            receptor_dv='8',
            receptor_tipo_documento=c.TipoDocumentoIdentidad.CEDULA,
            receptor_direccion='Destino 123',
            transportista_nombre='Transportista SA',
            transportista_ruc='80000001-1',
            chofer_nombre='Juan Chofer',
            chofer_documento='4000001',
            vehiculo_chapa='ABC123',
            vehiculo_marca='Toyota',
            items=[{
                'codigo': 'REP-001',
                'descripcion': 'Repuesto trasladado',
                'cantidad': 2,
                'precio_unitario': Decimal('50000'),
                'afectacion_iva': 10,
                'unidad_medida': '77',
            }],
        )
        self.assertEqual(dte.tipo_documento, c.TipoDocumento.NOTA_REMISION)
        self.assertTrue(dte.cdc)
        self.assertTrue(hasattr(dte, 'datos_remision'))
        self.assertEqual(dte.datos_remision.motivo, c.MotivoRemision.TRASLADO_VENTA)
        generar_xml_dte(dte, usuario=self.user)
        firmar_dte(dte, usuario=self.user)
        self._assert_xml_valido(dte)
