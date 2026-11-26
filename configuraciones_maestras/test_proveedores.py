"""
Tests de la lista de proveedores: filtros, KPIs, enlace al detalle,
informes CSV/PDF y detalle enriquecido con relaciones.
"""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from configuraciones_maestras.models import ContactoProveedor, Proveedor
from importaciones.models import Importacion
from inventario.models import Repuesto, Vehiculo

User = get_user_model()


class ListaProveedoresTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='adminproveedores',
            email='adminproveedores@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)

        self.proveedor = Proveedor.objects.create(
            nombre='Importadora Corea',
            razon_social='Importadora Corea S.A.',
            tipo_persona='JURIDICA',
            ruc='80012345-6',
            tax_id='TAX-001',
            pais='Corea del Sur',
            contacto='Kim Park',
            email='contacto@importadoracorea.kr',
            telefono='+82-2-555-1234',
            direccion='Seúl',
            banco='Banco Corea',
            estado=True,
        )
        self.proveedor_inactivo = Proveedor.objects.create(
            nombre='Proveedor Local',
            tipo_persona='FISICA',
            documento_identidad='1234567',
            pais='Paraguay',
            estado=False,
        )

        self.repuesto = Repuesto.objects.create(
            nombre='Filtro de prueba',
            codigo_repuesto='FILTRO-PROV-1',
            proveedor=self.proveedor,
            costo_compra=Decimal('10000'),
        )
        self.vehiculo = Vehiculo.objects.create(
            nombre='Vehículo de prueba',
            año=2023,
            codigo_chasis='1HGCM82633A003333',
            costo_compra=Decimal('5000000'),
            proveedor=self.proveedor,
        )
        ContactoProveedor.objects.create(
            proveedor=self.proveedor,
            nombre='Ana',
            apellidos='Lee',
            cargo='Export Manager',
            email='ana@importadoracorea.kr',
        )
        Importacion.objects.create(
            codigo_seguimiento='IMP-PROV-001',
            proveedor=self.proveedor,
            estado='solicitada',
        )

    def test_filtros_y_kpis(self):
        response = self.client.get(reverse('lista_proveedores'))
        self.assertEqual(response.status_code, 200)
        ctx = response.context
        self.assertEqual(ctx['total_proveedores'], 2)
        self.assertEqual(ctx['total_activos'], 1)
        self.assertEqual(ctx['total_inactivos'], 1)
        self.assertEqual(ctx['total_con_ruc'], 1)
        self.assertEqual(ctx['total_juridicos'], 1)
        self.assertContains(response, reverse('detalle_proveedor', args=[self.proveedor.pk]))

        response = self.client.get(reverse('lista_proveedores'), {'q': 'Corea'})
        self.assertEqual([p.pk for p in response.context['proveedores']], [self.proveedor.pk])

        response = self.client.get(reverse('lista_proveedores'), {'estado': 'INACTIVO'})
        self.assertEqual([p.pk for p in response.context['proveedores']], [self.proveedor_inactivo.pk])

        response = self.client.get(reverse('lista_proveedores'), {'pais': 'Paraguay'})
        self.assertEqual([p.pk for p in response.context['proveedores']], [self.proveedor_inactivo.pk])

        response = self.client.get(reverse('lista_proveedores'), {'tipo_persona': 'JURIDICA'})
        self.assertEqual([p.pk for p in response.context['proveedores']], [self.proveedor.pk])

    def test_exportar_proveedores_csv(self):
        response = self.client.get(reverse('exportar_proveedores_csv'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('text/csv'))
        self.assertIn('filename="proveedores.csv"', response['Content-Disposition'])
        contenido = response.content.decode('utf-8-sig')
        self.assertIn('Importadora Corea S.A.', contenido)
        self.assertIn('Tax ID', contenido)

    def test_exportar_proveedores_pdf(self):
        response = self.client.get(reverse('exportar_proveedores_pdf'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn('filename="reporte_proveedores.pdf"', response['Content-Disposition'])

    def test_detalle_enriquecido(self):
        response = self.client.get(reverse('detalle_proveedor', args=[self.proveedor.pk]))
        self.assertEqual(response.status_code, 200)
        ctx = response.context
        self.assertEqual(ctx['total_repuestos'], 1)
        self.assertEqual(ctx['total_vehiculos'], 1)
        self.assertEqual(ctx['total_contactos'], 1)
        self.assertEqual(ctx['total_importaciones'], 1)
        self.assertContains(response, 'Filtro de prueba')
        self.assertContains(response, 'Vehículo de prueba')
        self.assertContains(response, 'Ana Lee')
        self.assertContains(response, 'IMP-PROV-001')
        self.assertContains(response, 'Banco Corea')
        self.assertContains(response, 'TAX-001')


class DetalleProveedorFuncionesTests(TestCase):
    """KPIs financieros, actividad reciente, accesos rápidos y ficha PDF."""

    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username='adminficha',
            email='adminficha@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)
        self.proveedor = Proveedor.objects.create(
            nombre='Proveedor Finanzas',
            razon_social='Proveedor Finanzas S.A.',
            ruc='80099999-0',
            banco='Banco Demo',
            cuenta_bancaria='CTA-001',
            estado=True,
        )

    def test_resumen_financiero_y_actividad(self):
        from clientes_pedidos.models import FacturaCompraProveedor
        from compras.models import FacturaComercial
        from datetime import date

        FacturaCompraProveedor.objects.create(
            proveedor=self.proveedor,
            numero_factura='COMP-001',
            fecha_factura=date(2026, 11, 1),
            monto_total=Decimal('1000.00'),
        )
        FacturaComercial.objects.create(
            proveedor=self.proveedor,
            numero='FC-001',
            fecha=date(2026, 11, 1),
            total_declarado=Decimal('2000.00'),
            monto_pagado=Decimal('500.00'),
        )

        response = self.client.get(reverse('detalle_proveedor', args=[self.proveedor.pk]))
        self.assertEqual(response.status_code, 200)
        ctx = response.context
        self.assertEqual(ctx['total_compras'], Decimal('1000.00'))
        self.assertEqual(ctx['total_declarado'], Decimal('2000.00'))
        self.assertEqual(ctx['total_pagado'], Decimal('500.00'))
        self.assertEqual(ctx['saldo_pendiente'], Decimal('1500.00'))
        self.assertContains(response, 'Actividad reciente')
        self.assertContains(response, 'COMP-001')
        self.assertContains(response, 'Ficha PDF')
        self.assertContains(response, 'Editar contactos')
        self.assertContains(response, 'btn-copiar')

    def test_exportar_ficha_pdf(self):
        response = self.client.get(reverse('exportar_ficha_proveedor_pdf', args=[self.proveedor.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn(f'filename="ficha_proveedor_{self.proveedor.pk}.pdf"', response['Content-Disposition'])


class EdicionDatosProveedorTests(TestCase):
    """Los datos legales/fiscales y bancarios se editan desde el formulario."""

    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username='adminedicion',
            email='adminedicion@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)
        self.proveedor = Proveedor.objects.create(
            nombre='Proveedor Edición',
            tipo_persona='FISICA',
            documento_identidad='1234567',
            estado=True,
        )

    def _post_data(self, **extra):
        datos = {
            'tipo_persona': 'FISICA',
            'nombre': 'Proveedor Edición',
            'documento_identidad': '1234567',
            'ruc': '',
            'pais': 'Corea del Sur',
            'tax_id': 'TAX-999',
            'direccion': 'Seúl',
            'telefono': '+82-2-555-8888',
            'email': 'proveedor@edicion.test',
            'contacto': 'Kim Lee',
            'banco': 'Banco Corea',
            'cuenta_bancaria': 'CTA-999',
            'swift': 'ABCDUS33',
            'estado': 'on',
            'activo': 'on',
            'contactos-TOTAL_FORMS': '0',
            'contactos-INITIAL_FORMS': '0',
            'contactos-MIN_NUM_FORMS': '0',
            'contactos-MAX_NUM_FORMS': '1000',
        }
        datos.update(extra)
        return datos

    def test_form_expone_campos_legales_y_bancarios(self):
        from configuraciones_maestras.forms import ProveedorForm
        form = ProveedorForm()
        for campo in ('pais', 'tax_id', 'banco', 'cuenta_bancaria', 'swift', 'activo'):
            self.assertIn(campo, form.fields)

    def test_editar_datos_legales_y_bancarios(self):
        response = self.client.post(
            reverse('editar_proveedor', args=[self.proveedor.pk]),
            self._post_data(),
        )
        self.assertEqual(response.status_code, 302)
        self.proveedor.refresh_from_db()
        self.assertEqual(self.proveedor.pais, 'Corea del Sur')
        self.assertEqual(self.proveedor.tax_id, 'TAX-999')
        self.assertEqual(self.proveedor.banco, 'Banco Corea')
        self.assertEqual(self.proveedor.cuenta_bancaria, 'CTA-999')
        self.assertEqual(self.proveedor.swift, 'ABCDUS33')
        self.assertTrue(self.proveedor.activo)

        detalle = self.client.get(reverse('detalle_proveedor', args=[self.proveedor.pk]))
        self.assertContains(detalle, 'TAX-999')
        self.assertContains(detalle, 'CTA-999')
        self.assertContains(detalle, 'ABCDUS33')
        self.assertContains(detalle, 'Editar datos bancarios')

    def test_cuenta_o_swift_sin_banco_es_invalido(self):
        from configuraciones_maestras.forms import ProveedorForm
        datos = self._post_data()
        datos['banco'] = ''
        form = ProveedorForm(data=datos, instance=self.proveedor)
        self.assertFalse(form.is_valid())
        self.assertIn('banco', form.errors)
