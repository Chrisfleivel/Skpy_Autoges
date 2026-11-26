"""
Tests de la lista, filtros, informes, detalle y CRUD de órdenes de pago exterior.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock
from unittest.mock import PropertyMock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from configuraciones_maestras.forms import OrdenPagoExteriorForm
from configuraciones_maestras.models import Banco, Moneda, OrdenPagoExterior

User = get_user_model()


class OrdenesPagoExteriorTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='adminops',
            email='adminops@example.com',
            password='pass12345',
        )
        self.client.force_login(self.user)

        self.banco_py = Banco.objects.create(
            codigo='ITAU-PY', nombre='Banco Itaú Paraguay',
            pais_codigo='PY', swift='ITAUPYPX', activo=True,
        )
        self.banco_kr = Banco.objects.create(
            codigo='KB-KR', nombre='KB Kookmin Bank',
            pais_codigo='KR', swift='CZNBKRSE', activo=True,
        )

        self.usd, _ = Moneda.objects.get_or_create(
            codigo='USD', defaults={'nombre': 'Dólar Estadounidense'},
        )
        self.pyg, _ = Moneda.objects.get_or_create(
            codigo='PYG', defaults={'nombre': 'Guaraní Paraguayo'},
        )

        self.orden_usd = self._crear_orden(
            referencia_op='OP-001',
            beneficiario='Korean Auto Parts Co.',
            fecha_operacion=date(2026, 11, 10),
            moneda=self.usd,
            estado='PENDIENTE',
            importe=Decimal('1000.00'),
            comision=Decimal('10.00'),
            banco_beneficiario=self.banco_kr,
        )
        self.orden_usd_aprobada = self._crear_orden(
            referencia_op='OP-002',
            beneficiario='Hyundai Motor Company',
            fecha_operacion=date(2026, 11, 18),
            moneda=self.usd,
            estado='APROBADA',
            importe=Decimal('2000.00'),
            comision=Decimal('20.00'),
            banco_beneficiario=self.banco_kr,
        )
        self.orden_pyg = self._crear_orden(
            referencia_op='OP-003',
            beneficiario='Proveedor Local S.A.',
            fecha_operacion=date(2026, 9, 1),
            moneda=self.pyg,
            estado='BORRADOR',
            importe=Decimal('8500000.00'),
            comision=Decimal('45000.00'),
            banco_beneficiario=self.banco_py,
        )

    def _crear_orden(self, **kwargs):
        datos = {
            'tipo_documento_remitente': 'RUC',
            'numero_documento_remitente': '80012345-6',
            'remitente_nombre': 'SKPY AutoGest S.A.',
            'forma_pago': 'TRANSFERENCIA',
            'ordenante': 'SKPY AutoGest S.A.',
            'cotizacion': Decimal('7300.0000'),
            'banco_corresponsal': self.banco_py,
        }
        if 'importe' in kwargs:
            kwargs['importe_orden'] = kwargs.pop('importe')
        if 'comision' in kwargs:
            kwargs['comision_orden'] = kwargs.pop('comision')
        datos.update(kwargs)
        return OrdenPagoExterior.objects.create(**datos)

    # ---- Lista y filtros -------------------------------------------------

    def test_filtro_texto(self):
        response = self.client.get(reverse('lista_ordenes_pago_exterior'), {'q': 'Kookmin'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {orden.pk for orden in response.context['ordenes']},
            {self.orden_usd.pk, self.orden_usd_aprobada.pk},
        )

        response = self.client.get(
            reverse('lista_ordenes_pago_exterior'), {'q': 'Proveedor Local'},
        )
        self.assertEqual(
            [orden.pk for orden in response.context['ordenes']], [self.orden_pyg.pk],
        )

    def test_filtro_estado_pago_y_moneda(self):
        response = self.client.get(
            reverse('lista_ordenes_pago_exterior'), {'estado': 'APROBADA'},
        )
        self.assertEqual(
            [orden.pk for orden in response.context['ordenes']],
            [self.orden_usd_aprobada.pk],
        )

        response = self.client.get(
            reverse('lista_ordenes_pago_exterior'), {'moneda': 'PYG'},
        )
        self.assertEqual([orden.pk for orden in response.context['ordenes']], [self.orden_pyg.pk])

        response = self.client.get(
            reverse('lista_ordenes_pago_exterior'), {'pago': 'PENDIENTE'},
        )
        self.assertEqual(response.context['total_ordenes'], 3)

        response = self.client.get(
            reverse('lista_ordenes_pago_exterior'), {'pago': 'REGISTRADO'},
        )
        self.assertEqual(response.context['total_ordenes'], 0)

    def test_filtro_rango_fechas(self):
        response = self.client.get(reverse('lista_ordenes_pago_exterior'), {
            'fecha_desde': '2026-11-01',
            'fecha_hasta': '2026-11-30',
        })
        self.assertEqual(
            {orden.pk for orden in response.context['ordenes']},
            {self.orden_usd.pk, self.orden_usd_aprobada.pk},
        )

    def test_totales_e_importes_por_moneda(self):
        response = self.client.get(reverse('lista_ordenes_pago_exterior'))
        self.assertEqual(response.context['total_ordenes'], 3)
        self.assertEqual(response.context['total_registrados'], 0)
        self.assertEqual(response.context['total_pendientes'], 3)

        por_moneda = {item['moneda__codigo']: item for item in response.context['importes_por_moneda']}
        self.assertEqual(por_moneda['USD']['cantidad'], 2)
        self.assertEqual(por_moneda['USD']['total'], Decimal('3030.00'))
        self.assertEqual(por_moneda['PYG']['cantidad'], 1)
        self.assertEqual(por_moneda['PYG']['total'], Decimal('8545000.00'))

    def test_lista_muestra_detalle_acciones_e_informes(self):
        response = self.client.get(reverse('lista_ordenes_pago_exterior'))
        self.assertContains(response, 'rounded-circle')
        self.assertContains(response, 'h3 fw-bold')
        self.assertContains(response, reverse('detalle_orden_pago_exterior', args=[self.orden_usd.pk]))
        self.assertContains(response, reverse('editar_orden_pago_exterior', args=[self.orden_usd.pk]))
        self.assertContains(response, reverse('eliminar_orden_pago_exterior', args=[self.orden_usd.pk]))
        self.assertContains(response, reverse('exportar_ordenes_pago_exterior_csv'))
        self.assertContains(response, reverse('exportar_ordenes_pago_exterior_pdf'))
        self.assertContains(response, 'Korean Auto Parts Co.')

    # ---- Informes --------------------------------------------------------

    def test_exportar_csv_con_filtros(self):
        response = self.client.get(
            reverse('exportar_ordenes_pago_exterior_csv'), {'moneda': 'USD'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('text/csv'))
        self.assertIn('filename="ordenes_pago_exterior.csv"', response['Content-Disposition'])
        contenido = response.content.decode('utf-8-sig')
        self.assertIn('Korean Auto Parts Co.', contenido)
        self.assertIn('Hyundai Motor Company', contenido)
        self.assertNotIn('Proveedor Local S.A.', contenido)

    def test_exportar_pdf_con_filtros(self):
        response = self.client.get(
            reverse('exportar_ordenes_pago_exterior_pdf'), {'estado': 'PENDIENTE'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('application/pdf'))
        self.assertIn('filename="reporte_ordenes_pago_exterior.pdf"', response['Content-Disposition'])

    # ---- Detalle y CRUD --------------------------------------------------

    def test_detalle_orden(self):
        response = self.client.get(
            reverse('detalle_orden_pago_exterior', args=[self.orden_usd.pk]),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'OP-001')
        self.assertContains(response, 'Korean Auto Parts Co.')
        self.assertContains(response, 'País del beneficiario')
        self.assertContains(response, 'Pago pendiente')
        self.assertContains(response, reverse('editar_orden_pago_exterior', args=[self.orden_usd.pk]))

    def test_agregar_orden(self):
        response = self.client.post(reverse('agregar_orden_pago_exterior'), {
            'tipo_documento_remitente': 'RUC',
            'numero_documento_remitente': '80099999-1',
            'remitente_nombre': 'Empresa Nueva',
            'forma_pago': 'TRANSFERENCIA',
            'moneda': self.usd.codigo,
            'importe_orden': '1500.00',
            'comision_orden': '15.00',
            'referencia_op': 'OP-NUEVA-001',
            'fecha_operacion': '2026-11-20',
            'ordenante': 'Empresa Nueva',
            'banco_corresponsal': self.banco_py.pk,
            'beneficiario': 'Nuevo Proveedor',
            'pais_beneficiario': 'KR',
            'cotizacion': '7300.0000',
            'estado': 'BORRADOR',
        })
        self.assertRedirects(response, reverse('lista_ordenes_pago_exterior'))
        orden = OrdenPagoExterior.objects.get(referencia_op='OP-NUEVA-001')
        self.assertEqual(orden.beneficiario, 'Nuevo Proveedor')
        self.assertEqual(orden.total_orden, Decimal('1515.00'))
        self.assertEqual(orden.usuario_creo, self.user)

    def test_editar_orden(self):
        response = self.client.post(
            reverse('editar_orden_pago_exterior', args=[self.orden_pyg.pk]),
            {
                'tipo_documento_remitente': 'RUC',
                'numero_documento_remitente': '80012345-6',
                'remitente_nombre': 'SKPY AutoGest S.A.',
                'forma_pago': 'DBCUENTA',
                'moneda': self.pyg.codigo,
                'importe_orden': '9000000.00',
                'comision_orden': '50000.00',
                'referencia_op': 'OP-003',
                'fecha_operacion': '2026-09-01',
                'ordenante': 'SKPY AutoGest S.A.',
                'banco_corresponsal': self.banco_py.pk,
                'beneficiario': 'Proveedor Local Actualizado',
                'pais_beneficiario': 'PY',
                'cotizacion': '1.0000',
                'estado': 'PENDIENTE',
            },
        )
        self.assertRedirects(
            response, reverse('detalle_orden_pago_exterior', args=[self.orden_pyg.pk]),
        )
        self.orden_pyg.refresh_from_db()
        self.assertEqual(self.orden_pyg.beneficiario, 'Proveedor Local Actualizado')
        self.assertEqual(self.orden_pyg.estado, 'PENDIENTE')
        self.assertEqual(self.orden_pyg.total_orden, Decimal('9050000.00'))

    def test_eliminar_orden(self):
        response = self.client.post(
            reverse('eliminar_orden_pago_exterior', args=[self.orden_pyg.pk]),
        )
        self.assertRedirects(response, reverse('lista_ordenes_pago_exterior'))
        self.assertFalse(OrdenPagoExterior.objects.filter(pk=self.orden_pyg.pk).exists())

    def test_no_elimina_orden_con_pago_registrado(self):
        with mock.patch.object(
            OrdenPagoExterior, 'pago_registrado', new_callable=PropertyMock,
        ) as pago:
            pago.return_value = True
            response = self.client.post(
                reverse('eliminar_orden_pago_exterior', args=[self.orden_usd.pk]),
            )
        self.assertRedirects(
            response, reverse('detalle_orden_pago_exterior', args=[self.orden_usd.pk]),
        )
        self.assertTrue(OrdenPagoExterior.objects.filter(pk=self.orden_usd.pk).exists())

    # ---- Tipografía ------------------------------------------------------

    def test_formulario_sin_caracteres_corruptos(self):
        form = OrdenPagoExteriorForm()
        etiquetas = ' '.join(str(field.label) for field in form)
        self.assertNotIn('Ã', etiquetas)
        self.assertNotIn('\xad', etiquetas)
        self.assertIn('País del Beneficiario', etiquetas)

    def test_models_sin_mojibake(self):
        ruta = Path(__file__).resolve().parent / 'models.py'
        contenido = ruta.read_text(encoding='utf-8')
        self.assertNotIn('Ã', contenido)
        self.assertNotIn('â', contenido)
