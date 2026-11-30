"""Smoke tests de vistas de emisión mínima AFE/NRE/NDE."""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from configuraciones_maestras.models import Empresa, Moneda, PuntoExpedicion, Sucursal
from documentos_fiscales import choices as c
from documentos_fiscales.models import DocumentoElectronico
from documentos_fiscales.services.emision import crear_dte_desde_factura

User = get_user_model()


@override_settings(SIFEN_AMBIENTE='TEST', SIFEN_BACKEND='SIMULADO')
class EmisionViewsSmokeTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_superuser('admin_emision', 'admin_emision@test.com', 'pass12345')
        cls.empresa = Empresa.objects.create(nombre='Empresa Emision', ruc='80012347-8')
        cls.sucursal = Sucursal.objects.create(empresa=cls.empresa, nombre='Casa Matriz')
        cls.punto = PuntoExpedicion.objects.create(
            empresa=cls.empresa, sucursal=cls.sucursal, nombre='Caja 1',
            timbrado='12345680', establecimiento='001', punto_expedicion='003',
            inicio_vigencia=date.today() - timedelta(days=30), secuencia_actual=0,
        )
        Moneda.objects.get_or_create(codigo='PYG', defaults={'nombre': 'Guaraní', 'simbolo': 'Gs', 'es_moneda_base': True})

    def setUp(self):
        self.client.force_login(self.superuser)

    def _crear_dte_aprobado(self):
        from clientes_pedidos.models import Cliente
        from configuraciones_maestras.models import Factura
        from seguridad_usuarios.models import Empleado
        cliente = Cliente.objects.create(tipo_persona='FISICA', nombre='Cli', apellidos='Aprobado', ruc='1234567-8')
        empleado = Empleado.objects.create(tipo_persona='FISICA', nombre='Emp', apellidos='Aprobado', documento_identidad='7654321')
        factura = Factura.objects.create(
            cliente=cliente, sucursal=self.sucursal, empleado=empleado,
            punto_expedicion=self.punto, tipo_factura='CONTADO', tipo='CONTADO',
            timbrado=self.punto.timbrado, establecimiento=self.punto.establecimiento,
            punto=self.punto.punto_expedicion, secuencia=9001,
            numero_factura=f'{self.punto.timbrado}-{self.punto.establecimiento}-{self.punto.punto_expedicion}-0000009001',
            fecha_emision=timezone.now(),
            subtotal=Decimal('100000'), iva=Decimal('10000'), total=Decimal('110000'),
            saldo_pendiente=Decimal('110000'), estado='PENDIENTE',
        )
        dte = crear_dte_desde_factura(factura, usuario=self.superuser)
        dte.estado = c.EstadoDocumento.APROBADO
        dte.fecha_aprobacion = timezone.now()
        dte.cdc = dte.cdc or ('0' * 44)
        dte.save(update_fields=['estado', 'fecha_aprobacion', 'cdc'])
        return dte

    def test_emitir_autofactura_get_y_post_crea_borrador(self):
        url = reverse('documentos_fiscales:emitir_autofactura')
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)

        resp = self.client.post(url, {
            'vendedor_nombre': 'Proveedor No Contribuyente',
            'vendedor_numero_documento': '123456',
            'vendedor_tipo_documento': str(c.TipoDocumentoIdentidad.CEDULA),
            'vendedor_naturaleza': str(c.NaturalezaVendedor.NO_CONTRIBUYENTE),
            'vendedor_direccion': 'Calle 1',
            'descripcion': 'Compra de repuesto',
            'monto': '100000',
            'afectacion_iva': '10',
            'moneda': 'PYG',
        })
        self.assertEqual(resp.status_code, 302)
        dte = DocumentoElectronico.objects.get(tipo_documento=c.TipoDocumento.AUTOFACTURA)
        self.assertEqual(dte.estado, c.EstadoDocumento.BORRADOR)
        self.assertEqual(dte.receptor_nombre, 'Proveedor No Contribuyente')

    def test_emitir_nota_remision_get_y_post_crea_borrador(self):
        url = reverse('documentos_fiscales:emitir_nota_remision')
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)

        resp = self.client.post(url, {
            'motivo': str(c.MotivoRemision.TRASLADO_VENTA),
            'responsable': str(c.ResponsableRemision.EMISOR),
            'fecha_inicio_traslado': '2026-11-30T10:00',
            'receptor_nombre': 'Cliente Receptor',
            'receptor_ruc': '80000001-1',
            'receptor_documento': '',
            'receptor_direccion': 'Av. Principal 123',
            'direccion_entrega': 'Depósito Central',
            'ciudad_entrega': 'Asunción',
            'kilometros': '5',
            'vehiculo_chapa': 'ABC123',
            'vehiculo_marca': 'Toyota',
            'chofer_nombre': 'Juan Chofer',
            'chofer_documento': '4567890',
            'transportista_nombre': 'Transporte SA',
            'descripcion_item': 'Vehículo trasladado',
            'cantidad': '1',
        })
        self.assertEqual(resp.status_code, 302)
        dte = DocumentoElectronico.objects.get(tipo_documento=c.TipoDocumento.NOTA_REMISION)
        self.assertEqual(dte.estado, c.EstadoDocumento.BORRADOR)
        self.assertEqual(dte.receptor_nombre, 'Cliente Receptor')

    def test_emitir_nota_debito_post_crea_borrador(self):
        origen = self._crear_dte_aprobado()
        url = reverse('documentos_fiscales:emitir_nota_debito', args=[origen.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)

        resp = self.client.post(url, {
            'motivo_nd': str(c.MotivoNotaDebito.AJUSTE_PRECIO),
            'descripcion': 'Ajuste por diferencia',
        })
        self.assertEqual(resp.status_code, 302)
        nd = DocumentoElectronico.objects.get(tipo_documento=c.TipoDocumento.NOTA_DEBITO)
        self.assertEqual(nd.estado, c.EstadoDocumento.BORRADOR)
        self.assertEqual(nd.datos_nota.documento_asociado_id, origen.pk)

    def test_detalle_dte_con_factura_renderiza_enlace_correcto(self):
        """Regresión: el enlace a la factura usa 'detalle_factura', no 'ver_factura'."""
        dte = self._crear_dte_aprobado()
        url = reverse('documentos_fiscales:detalle_dte', args=[dte.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, reverse('detalle_factura', args=[dte.factura_id]))
