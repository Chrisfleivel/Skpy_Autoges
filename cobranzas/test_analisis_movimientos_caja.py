from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from configuraciones_maestras.models import Sucursal
from seguridad_usuarios.models import Empleado

from .models import AperturaCaja, Caja, CierreCaja, Pago


class AnalisisMovimientosCajaTests(TestCase):
    """Filtro por caja en el resumen y análisis de movimientos por caja."""

    def setUp(self):
        self.User = get_user_model()
        self.admin = self.User.objects.create_superuser(
            username='admin-movimientos-caja', password='x',
            email='admin-movimientos-caja@example.com',
        )
        self.sucursal = Sucursal.objects.create(nombre='Sucursal Movimientos', direccion='Calle 2')
        self.empleado = Empleado.objects.create(
            nombre='Ana', apellidos='Pérez', documento_identidad='7777777',
        )
        self.caja = Caja.objects.create(
            sucursal=self.sucursal, nombre='Caja Principal', estado='abierta',
            empleado_actual=self.empleado,
        )
        self.otra_caja = Caja.objects.create(
            sucursal=self.sucursal, nombre='Caja Secundaria', estado='cerrada',
        )
        self.hoy = timezone.localdate()

    def _crear_pago(self, caja, monto, metodo, vuelto=Decimal('0.00'), fecha=None):
        return Pago.objects.create(
            tipo_pago='pedido',
            sucursal=self.sucursal,
            caja=caja,
            empleado=self.empleado,
            monto=Decimal(str(monto)),
            monto_recibido=Decimal(str(monto)),
            vuelto=Decimal(str(vuelto)),
            metodo_pago=metodo,
            estado='confirmado',
            fecha_pago=fecha or timezone.now(),
        )

    def test_resumen_filtra_pagos_por_caja(self):
        self.client.force_login(self.admin)
        self._crear_pago(self.caja, '100.00', 'Efectivo')
        self._crear_pago(self.otra_caja, '50.00', 'Efectivo')

        response = self.client.get(reverse('reporte_caja'), {
            'fecha_inicio': self.hoy.isoformat(),
            'fecha_fin': self.hoy.isoformat(),
            'caja': self.caja.pk,
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['caja_seleccionada'], self.caja)
        self.assertEqual(response.context['total_cobrado'], Decimal('100.00'))
        self.assertEqual(len(response.context['pagos']), 1)
        self.assertContains(response, 'Caja Principal')

    def test_csv_de_resumen_respeta_la_caja_elegida(self):
        self.client.force_login(self.admin)
        self._crear_pago(self.caja, '100.00', 'Efectivo')
        self._crear_pago(self.otra_caja, '50.00', 'Efectivo')

        response = self.client.get(reverse('exportar_reporte_caja_csv'), {
            'fecha_inicio': self.hoy.isoformat(),
            'fecha_fin': self.hoy.isoformat(),
            'caja': self.caja.pk,
        })

        contenido = response.content.decode('utf-8')
        self.assertEqual(response.status_code, 200)
        self.assertIn('100.00', contenido)
        self.assertNotIn('50.00', contenido)

    def test_pdf_de_resumen_acepta_el_filtro_por_caja(self):
        self.client.force_login(self.admin)
        self._crear_pago(self.caja, '100.00', 'Efectivo')

        response = self.client.get(reverse('exportar_reporte_caja_pdf'), {
            'fecha_inicio': self.hoy.isoformat(),
            'fecha_fin': self.hoy.isoformat(),
            'caja': self.caja.pk,
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertIn('reporte_caja.pdf', response['Content-Disposition'])

    def test_analisis_muestra_aperturas_pagos_y_cierres_del_rango(self):
        self.client.force_login(self.admin)
        AperturaCaja.objects.create(
            caja=self.caja, empleado=self.empleado, monto_inicial=Decimal('1000.00'),
            fecha_hora=timezone.now(),
        )
        CierreCaja.objects.create(
            caja=self.caja, empleado=self.empleado,
            monto_esperado=Decimal('150.00'), monto_real=Decimal('145.00'),
            diferencia=Decimal('-5.00'), fecha_hora=timezone.now(),
        )
        self._crear_pago(self.caja, '100.00', 'Efectivo', vuelto=Decimal('10.00'))
        self._crear_pago(self.caja, '50.00', 'Transferencia')
        self._crear_pago(
            self.caja, '999.00', 'Efectivo',
            fecha=timezone.now() - timezone.timedelta(days=10),
        )

        response = self.client.get(reverse('analisis_movimientos_caja', args=[self.caja.pk]), {
            'fecha_inicio': self.hoy.isoformat(),
            'fecha_fin': self.hoy.isoformat(),
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {evento['tipo'] for evento in response.context['eventos']},
            {'apertura', 'pago', 'cierre'},
        )
        self.assertEqual(len(response.context['eventos']), 4)
        self.assertEqual(response.context['total_cobrado'], Decimal('150.00'))
        self.assertEqual(response.context['total_efectivo'], Decimal('100.00'))
        self.assertEqual(response.context['total_transferencia'], Decimal('50.00'))
        self.assertEqual(response.context['total_vuelto'], Decimal('10.00'))
        self.assertEqual(response.context['diferencia_cierres'], Decimal('-5.00'))
        self.assertContains(response, 'Vuelto: 10.00')

    def test_pdf_de_analisis_de_movimientos(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            reverse('exportar_analisis_movimientos_caja_pdf', args=[self.caja.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertIn(f'analisis_movimientos_caja_{self.caja.pk}.pdf', response['Content-Disposition'])

    def test_usuario_sin_permisos_no_puede_ver_el_analisis(self):
        usuario = self.User.objects.create_user(username='sin-analisis-caja', password='x')
        self.client.force_login(usuario)

        response = self.client.get(reverse('analisis_movimientos_caja', args=[self.caja.pk]))

        self.assertEqual(response.status_code, 302)
