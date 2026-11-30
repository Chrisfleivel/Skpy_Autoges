from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from configuraciones_maestras.models import Empresa, Moneda, PuntoExpedicion, Sucursal
from documentos_fiscales import choices as c
from documentos_fiscales.models import DatosNotaCreditoDebito, DocumentoElectronico, ItemDocumento
from documentos_fiscales.services.emision import crear_dte_desde_factura, crear_nota_credito_desde_dte
from documentos_fiscales.services.flujo import consultar_dte, enviar_dte, firmar_dte, generar_xml_dte
from documentos_fiscales.services.xml_builder import construir_xml


User = get_user_model()


@override_settings(SIFEN_AMBIENTE='TEST', SIFEN_BACKEND='SIMULADO')
class FiscalPlanTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        from clientes_pedidos.models import Cliente
        from seguridad_usuarios.models import Empleado
        cls.user = User.objects.create_superuser('admin_plan', 'admin_plan@test.com', 'pass12345')
        cls.empresa = Empresa.objects.create(nombre='Empresa Test', ruc='80012345-6')
        cls.sucursal = Sucursal.objects.create(empresa=cls.empresa, nombre='Casa Matriz')
        cls.punto = PuntoExpedicion.objects.create(
            empresa=cls.empresa,
            sucursal=cls.sucursal,
            nombre='Caja 1',
            timbrado='12345678',
            establecimiento='001',
            punto_expedicion='001',
            inicio_vigencia=date.today() - timedelta(days=30),
            secuencia_actual=0,
        )
        Moneda.objects.get_or_create(codigo='PYG', defaults={'nombre': 'Guaraní', 'simbolo': 'Gs', 'es_moneda_base': True})
        cls.cliente = Cliente.objects.create(tipo_persona='FISICA', nombre='Cliente', apellidos='Test', ruc='1234567-8')
        cls.empleado = Empleado.objects.create(tipo_persona='FISICA', nombre='Emp', apellidos='Test', documento_identidad='1234567')

    def _crear_factura_modelo(self, total=110000):
        from configuraciones_maestras.models import Factura
        factura = Factura.objects.create(
            cliente=self.cliente,
            sucursal=self.sucursal,
            empleado=self.empleado,
            punto_expedicion=self.punto,
            tipo_factura='CONTADO',
            tipo='CONTADO',
            timbrado=self.punto.timbrado,
            establecimiento=self.punto.establecimiento,
            punto=self.punto.punto_expedicion,
            secuencia=1,
            numero_factura=f'{self.punto.establecimiento}-{self.punto.punto_expedicion}-{str(1).zfill(7)}',
            fecha_emision=timezone.now(),
            subtotal=Decimal(total) - Decimal(total) / Decimal('11'),
            iva=Decimal(total) / Decimal('11'),
            total=Decimal(total),
            saldo_pendiente=Decimal('0'),
            estado='COBRADA',
        )
        return factura

    def _crear_dte_fe(self, *, estado=c.EstadoDocumento.BORRADOR, aprobado_hace_dias=0):
        doc = DocumentoElectronico.objects.create(
            tipo_documento=c.TipoDocumento.FACTURA,
            estado=estado,
            ambiente=c.AmbienteSifen.TEST,
            punto_expedicion=self.punto,
            numero=1,
            numero_formateado='001-001-0000001',
            fecha_emision=timezone.now() - timedelta(days=aprobado_hace_dias),
            fecha_aprobacion=(timezone.now() - timedelta(days=aprobado_hace_dias)) if estado in c.ESTADOS_APROBADOS else None,
            receptor_nombre='Cliente Test',
            receptor_ruc='80012345',
            receptor_dv='6',
            receptor_naturaleza=c.NaturalezaReceptor.CONTRIBUYENTE,
            receptor_tipo_contribuyente=c.TipoContribuyente.PERSONA_JURIDICA,
            total_general=Decimal('110000'),
            total_iva=Decimal('10000'),
            total_gravada_10=Decimal('110000'),
            total_iva_10=Decimal('10000'),
            creado_por=self.user,
        )
        doc.asegurar_cod_seguridad()
        doc.generar_cdc()
        doc.save()
        ItemDocumento.objects.create(
            documento=doc, orden=1, codigo='P1', descripcion='Producto',
            unidad_medida='77', cantidad=Decimal('1'), precio_unitario=Decimal('110000'),
            afectacion_iva=10, subtotal=Decimal('110000'),
        )
        return doc

    def test_xml_fe_valida_xsd(self):
        doc = self._crear_dte_fe()
        res = construir_xml(doc)
        self.assertTrue(res.validado_xsd, f'XML FE no validó XSD: {res.advertencias}')
        self.assertIn('<rDE', res.xml)

    def test_xml_nc_valida_xsd_con_documento_asociado(self):
        original = self._crear_dte_fe(estado=c.EstadoDocumento.APROBADO, aprobado_hace_dias=5)
        nc = crear_nota_credito_desde_dte(original, usuario=self.user, motivo=1, descripcion='Plazo vencido')
        nc.asegurar_cod_seguridad()
        nc.generar_cdc()
        nc.save()
        res = construir_xml(nc)
        self.assertTrue(res.validado_xsd, f'XML NC no validó XSD: {res.advertencias}')
        self.assertIn('gCamDEAsoc', res.xml)
        self.assertIn('dCdCDERef', res.xml)

    def test_flujo_simulado_generar_firmar_enviar_consultar(self):
        doc = self._crear_dte_fe()
        res = generar_xml_dte(doc, usuario=self.user)
        self.assertTrue(res.xml)
        doc.refresh_from_db()
        self.assertEqual(doc.estado, c.EstadoDocumento.GENERADO)

        firmar_dte(doc, usuario=self.user)
        doc.refresh_from_db()
        self.assertEqual(doc.estado, c.EstadoDocumento.FIRMADO)

        enviar_dte(doc, usuario=self.user)
        doc.refresh_from_db()
        # En SIMULADO la respuesta se registra inmediatamente
        self.assertIn(doc.estado, c.ESTADOS_APROBADOS)

        # consultar en estado no ENVIADO debe fallar
        with self.assertRaises(Exception):
            consultar_dte(doc, usuario=self.user)

    def test_emitir_nota_credito_requiere_aprobado(self):
        doc = self._crear_dte_fe(estado=c.EstadoDocumento.GENERADO)
        with self.assertRaises(Exception):
            crear_nota_credito_desde_dte(doc, usuario=self.user, motivo=1, descripcion='x')

    def test_crear_dte_desde_factura(self):
        factura = self._crear_factura_modelo()
        dte = crear_dte_desde_factura(factura, usuario=self.user)
        self.assertIsNotNone(dte.pk)
        self.assertEqual(dte.factura_id, factura.pk)
        self.assertEqual(dte.tipo_documento, c.TipoDocumento.FACTURA)


@override_settings(SIFEN_AMBIENTE='TEST', SIFEN_BACKEND='SIMULADO')
class FiscalPermisosYAnulacionTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        from clientes_pedidos.models import Cliente
        from seguridad_usuarios.models import Empleado
        cls.superuser = User.objects.create_superuser('admin_p2', 'admin_p2@test.com', 'pass12345')
        cls.user = User.objects.create_user('user_p2', 'user_p2@test.com', 'pass12345')
        cls.empresa = Empresa.objects.create(nombre='Empresa P2', ruc='80012346-7')
        cls.sucursal = Sucursal.objects.create(empresa=cls.empresa, nombre='Casa Matriz')
        cls.punto = PuntoExpedicion.objects.create(
            empresa=cls.empresa, sucursal=cls.sucursal, nombre='Caja 1',
            timbrado='12345679', establecimiento='001', punto_expedicion='002',
            inicio_vigencia=date.today() - timedelta(days=30), secuencia_actual=0,
        )
        Moneda.objects.get_or_create(codigo='PYG', defaults={'nombre': 'Guaraní', 'simbolo': 'Gs', 'es_moneda_base': True})
        cls.cliente = Cliente.objects.create(tipo_persona='FISICA', nombre='Cliente', apellidos='P2', ruc='1234567-8')
        cls.empleado = Empleado.objects.create(tipo_persona='FISICA', nombre='Emp', apellidos='P2', documento_identidad='7654321')

    def _crear_factura(self, secuencia, estado='PENDIENTE'):
        from configuraciones_maestras.models import Factura
        return Factura.objects.create(
            cliente=self.cliente,
            sucursal=self.sucursal,
            empleado=self.empleado,
            punto_expedicion=self.punto,
            tipo_factura='CONTADO',
            tipo='CONTADO',
            timbrado=self.punto.timbrado,
            establecimiento=self.punto.establecimiento,
            punto=self.punto.punto_expedicion,
            secuencia=secuencia,
            numero_factura=f'{self.punto.establecimiento}-{self.punto.punto_expedicion}-{str(secuencia).zfill(7)}',
            fecha_emision=timezone.now(),
            subtotal=Decimal('100000'),
            iva=Decimal('10000'),
            total=Decimal('110000'),
            saldo_pendiente=Decimal('0'),
            estado=estado,
        )

    def _crear_dte(self, estado, **kwargs):
        defaults = dict(
            tipo_documento=c.TipoDocumento.FACTURA,
            estado=estado,
            ambiente=c.AmbienteSifen.TEST,
            punto_expedicion=self.punto,
            numero=1,
            numero_formateado='001-002-0000001',
            fecha_emision=timezone.now(),
            receptor_nombre='Cliente Test',
            receptor_ruc='80012345',
            receptor_dv='6',
            receptor_naturaleza=c.NaturalezaReceptor.CONTRIBUYENTE,
            receptor_tipo_contribuyente=c.TipoContribuyente.PERSONA_JURIDICA,
            total_general=Decimal('110000'),
            total_iva=Decimal('10000'),
            total_gravada_10=Decimal('110000'),
            total_iva_10=Decimal('10000'),
            creado_por=self.superuser,
        )
        defaults.update(kwargs)
        doc = DocumentoElectronico.objects.create(**defaults)
        if not doc.cdc:
            doc.asegurar_cod_seguridad(); doc.generar_cdc(); doc.save()
        return doc

    def test_registrar_respuesta_manual_solo_superusuario(self):
        doc = self._crear_dte(c.EstadoDocumento.ENVIADO)
        self.client.force_login(self.user)
        self.client.post(f'/documentos_fiscales/{doc.pk}/respuesta-manual/', {
            'estado': c.EstadoDocumento.APROBADO, 'codigo': '0', 'mensaje': 'ok',
            'protocolo': 'P1', 'origen': c.OrigenRespuestaSifen.SIMULADO,
        })
        doc.refresh_from_db()
        self.assertEqual(doc.estado, c.EstadoDocumento.ENVIADO)

        self.client.force_login(self.superuser)
        self.client.post(f'/documentos_fiscales/{doc.pk}/respuesta-manual/', {
            'estado': c.EstadoDocumento.APROBADO, 'codigo': '0', 'mensaje': 'ok',
            'protocolo': 'P1', 'origen': c.OrigenRespuestaSifen.SIMULADO,
        })
        doc.refresh_from_db()
        self.assertIn(doc.estado, c.ESTADOS_APROBADOS)

    def test_anular_factura_bloquea_enviado(self):
        from cobranzas.facturacion import anular_factura
        factura = self._crear_factura(2)
        self._crear_dte(c.EstadoDocumento.ENVIADO, factura=factura, numero=2, numero_formateado='001-002-0000002')
        with self.assertRaises(Exception):
            anular_factura(factura, usuario=self.superuser, motivo='test')

    def test_anular_factura_no_enviado_crea_inutilizacion(self):
        from cobranzas.facturacion import anular_factura
        from documentos_fiscales.models import InutilizacionNumeracion
        factura = self._crear_factura(3)
        dte = self._crear_dte(c.EstadoDocumento.GENERADO, factura=factura, numero=3, numero_formateado='001-002-0000003')
        anular_factura(factura, usuario=self.superuser, motivo='error de carga')
        dte.refresh_from_db()
        self.assertEqual(dte.estado, c.EstadoDocumento.INUTILIZADO)
        self.assertTrue(InutilizacionNumeracion.objects.filter(punto_expedicion=self.punto, numero_desde=3, numero_hasta=3).exists())

    def test_anular_factura_aprobado_vencido_bloquea_y_sugiere_nc(self):
        from cobranzas.facturacion import anular_factura
        factura = self._crear_factura(4)
        # Aprobado hace 50 días: vencido (>48h por defecto)
        self._crear_dte(
            c.EstadoDocumento.APROBADO,
            factura=factura, numero=4, numero_formateado='001-002-0000004',
            fecha_emision=timezone.now() - timedelta(days=50),
            fecha_aprobacion=timezone.now() - timedelta(days=50),
        )
        with self.assertRaises(Exception) as ctx:
            anular_factura(factura, usuario=self.superuser, motivo='error tardío')
        self.assertIn('nota de crédito', str(ctx.exception).lower())

    def test_anular_factura_rechazado_solo_inutiliza(self):
        from cobranzas.facturacion import anular_factura
        from documentos_fiscales.models import InutilizacionNumeracion
        factura = self._crear_factura(5)
        dte = self._crear_dte(
            c.EstadoDocumento.RECHAZADO,
            factura=factura, numero=5, numero_formateado='001-002-0000005',
        )
        anular_factura(factura, usuario=self.superuser, motivo='rechazado por SIFEN')
        dte.refresh_from_db()
        factura.refresh_from_db()
        self.assertEqual(dte.estado, c.EstadoDocumento.INUTILIZADO)
        self.assertEqual(factura.estado, 'ANULADA')
        self.assertTrue(InutilizacionNumeracion.objects.filter(
            punto_expedicion=self.punto, numero_desde=5, numero_hasta=5,
        ).exists())

    def test_ver_dte_requiere_permiso(self):
        doc = self._crear_dte(c.EstadoDocumento.BORRADOR)
        self.client.force_login(self.user)  # sin permiso ver_dte
        resp = self.client.get('/documentos_fiscales/')
        self.assertEqual(resp.status_code, 302)
        resp2 = self.client.get(f'/documentos_fiscales/{doc.pk}/')
        self.assertEqual(resp2.status_code, 302)


@override_settings(SIFEN_AMBIENTE='TEST', SIFEN_BACKEND='SIMULADO')
class EmitirFacturaCreaDTETest(TestCase):
    @classmethod
    def setUpTestData(cls):
        from clientes_pedidos.models import Cliente, Pedido
        from seguridad_usuarios.models import Empleado
        cls.user = User.objects.create_superuser('admin_emite', 'admin_emite@test.com', 'pass12345')
        cls.empresa = Empresa.objects.create(nombre='Empresa Emite', ruc='80012347-8')
        cls.sucursal = Sucursal.objects.create(empresa=cls.empresa, nombre='Casa Matriz')
        cls.punto = PuntoExpedicion.objects.create(
            empresa=cls.empresa, sucursal=cls.sucursal, nombre='Caja 1',
            timbrado='12345680', establecimiento='001', punto_expedicion='003',
            inicio_vigencia=date.today() - timedelta(days=30), secuencia_actual=0,
        )
        Moneda.objects.get_or_create(codigo='PYG', defaults={'nombre': 'Guaraní', 'simbolo': 'Gs', 'es_moneda_base': True})
        cls.cliente = Cliente.objects.create(tipo_persona='FISICA', nombre='Cliente', apellidos='Emite', ruc='1234567-8')
        cls.empleado = Empleado.objects.create(tipo_persona='FISICA', nombre='Emp', apellidos='Emite', documento_identidad='7654322')
        cls.pedido = Pedido.objects.create(
            cliente=cls.cliente,
            vendedor=cls.empleado,
            sucursal=cls.sucursal,
            tipo='venta',
            venta_tipo='repuesto',
            estado='cobranzas',
            monto_total=Decimal('110000.00'),
            iva=Decimal('10000.00'),
        )

    def test_emitir_factura_crea_dte(self):
        from cobranzas.facturacion import emitir_factura
        factura = emitir_factura(self.pedido, usuario=self.user)
        self.assertIsNotNone(factura.pk)
        dte = getattr(factura, 'documento_electronico', None)
        self.assertIsNotNone(dte, 'emitir_factura debe crear un DTE enlazado')
        self.assertEqual(dte.tipo_documento, c.TipoDocumento.FACTURA)
        self.assertEqual(dte.factura_id, factura.pk)
