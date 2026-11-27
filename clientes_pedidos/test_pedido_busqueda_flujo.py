"""Tests HTTP del flujo completo de pedido de búsqueda.

Cubre alta, búsqueda (repuesto y vehículo), cancelación, rechazo, selección,
cotización estimada, envío/confirmación de precio y exportación PDF.
"""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from configuraciones_maestras.models import Moneda, TasaCambio
from inventario.models import MarcaVehiculo, Repuesto, TipoTransmision, Vehiculo

from .models import (
    CandidatoVehiculoBuscado, Cliente, Cotizacion, ItemPedido, Pedido,
    ProductoBuscado, SeleccionProductoBuscado,
)
from .services import recomendar_vehiculos_por_especificaciones, resumen_desde_filtros


class PedidoBusquedaFlujoTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(
            username='busqueda_admin', password='clave123', is_superuser=True, is_staff=True,
        )
        self.client.force_login(self.usuario)
        self.moneda, _ = Moneda.objects.get_or_create(
            codigo='USD', defaults={'nombre': 'Dólar Estadounidense'},
        )
        self.cliente = Cliente.objects.create(
            tipo_persona='JURIDICA',
            nombre='Cliente de Prueba',
            razon_social='Cliente de Prueba SRL',
            documento_identidad='',
            ruc='80000000-0',
        )
        self.vehiculo = Vehiculo.objects.create(
            nombre=' SUV 4x4 ',
            año=2023,
            codigo_chasis='KIA1234567890123',  # VIN de 17 caracteres, sin I/O/Q
            costo_compra=Decimal('15000.00'),
            precio_venta=Decimal('18000.00'),
            estado='elegible_importacion',
        )
        self.repuesto = Repuesto.objects.create(
            nombre='Radiador de prueba', codigo_repuesto='RAD-TEST-01',
            estado='elegible_importacion', costo_compra=Decimal('100.00'),
            costo_unitario=Decimal('100.00'),
        )
        TasaCambio.objects.create(
            moneda_origen='USD', moneda_destino='PYG', valor=Decimal('7000.0000'),
            fecha=timezone.now().date(),
        )

    def _crear_pedido(self, estado='buscando', tipo_producto='repuesto', descripcion='Repuesto buscado'):
        pedido = Pedido.objects.create(
            cliente=self.cliente, tipo='busqueda', estado=estado, moneda=self.moneda,
        )
        producto = ProductoBuscado.objects.create(
            pedido=pedido, tipo_producto=tipo_producto, descripcion=descripcion,
            cantidad=2,
            vehiculo=self.vehiculo if tipo_producto == 'vehiculo' else None,
            repuesto=self.repuesto if tipo_producto == 'repuesto' else None,
        )
        return pedido, producto

    def test_alta_pedido_busqueda_con_vehiculo_y_repuesto(self):
        response = self.client.post(
            reverse('realizar_pedido_busqueda', kwargs={'cliente_id': self.cliente.pk}),
            {
                'cliente': str(self.cliente.pk),
                'moneda': str(self.moneda.pk),
                'observaciones': 'Pedido de búsqueda mixto',
                'monto_total': '0',
                'iva': '0',
                'productos-TOTAL_FORMS': '2',
                'productos-INITIAL_FORMS': '0',
                'productos-0-tipo_producto': 'vehiculo',
                'productos-0-descripcion': 'SUV 4x4 2023',
                'productos-0-cantidad': '1',
                'productos-1-tipo_producto': 'repuesto',
                'productos-1-descripcion': 'Radiador',
                'productos-1-cantidad': '2',
            },
        )
        self.assertEqual(response.status_code, 302)
        pedido = Pedido.objects.get(observaciones='Pedido de búsqueda mixto')
        self.assertEqual(pedido.estado, 'espera_de_busqueda')
        self.assertEqual(pedido.cliente, self.cliente)
        self.assertEqual(pedido.productos_buscados.count(), 2)
        self.assertEqual(
            set(pedido.productos_buscados.values_list('tipo_producto', flat=True)),
            {'vehiculo', 'repuesto'},
        )

    def test_flujo_repuesto_hasta_aprobacion(self):
        pedido, producto = self._crear_pedido(estado='espera_de_busqueda')
        url = lambda accion: reverse('avanzar_pedido_busqueda', args=[pedido.pk, accion])

        self.client.post(url('buscar'))
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, 'buscando')

        self.client.post(url('ingresar_repuesto'), {'producto_buscado_id': producto.pk})
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, 'espera_aprovacion')

        self.client.post(url('aprobar_repuesto'), {'producto_buscado_id': producto.pk})
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, 'buqueda_concluida_aprobada')

    def test_flujo_vehiculo_con_confirmacion_de_eleccion(self):
        pedido, producto = self._crear_pedido(
            estado='espera_de_busqueda', tipo_producto='vehiculo', descripcion='Kia 2026 deportivo',
        )
        url = lambda accion: reverse('avanzar_pedido_busqueda', args=[pedido.pk, accion])

        self.client.post(url('buscar'))
        self.client.post(url('ingresar_lista_vehiculos'))
        self.client.post(url('confirmar_eleccion'), {'producto_buscado_id': producto.pk})

        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, 'buqueda_concluida_aprobada')
        self.vehiculo.refresh_from_db()
        self.assertEqual(self.vehiculo.estado, 'pendiente_importacion')

    def test_accion_invalida_segun_estado_no_cambia_estado(self):
        pedido, _ = self._crear_pedido(estado='espera_de_busqueda')
        self.client.post(reverse('avanzar_pedido_busqueda', args=[pedido.pk, 'aprobar_repuesto']))
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, 'espera_de_busqueda')

    def test_cancelar_y_rechazar_con_motivo(self):
        cancelado, _ = self._crear_pedido(estado='espera_de_busqueda')
        self.client.post(
            reverse('avanzar_pedido_busqueda', args=[cancelado.pk, 'cancelar_busqueda']),
            {'motivo_cancelacion': 'El cliente desistió'},
        )
        cancelado.refresh_from_db()
        self.assertEqual(cancelado.estado, 'cancelado')
        self.assertEqual(cancelado.motivo_cancelacion, 'El cliente desistió')

        rechazado, _ = self._crear_pedido(estado='buscando')
        # Rechazar exige espera_aprovacion o seleccion_pendiente.
        rechazado.estado = 'seleccion_pendiente'
        rechazado.save(update_fields=['estado'])
        self.client.post(
            reverse('avanzar_pedido_busqueda', args=[rechazado.pk, 'rechazar_busqueda']),
            {'motivo_cancelacion': 'No hay stock disponible'},
        )
        rechazado.refresh_from_db()
        self.assertEqual(rechazado.estado, 'rechazado')
        self.assertEqual(rechazado.motivo_cancelacion, 'No hay stock disponible')

    def test_enviar_a_seleccion_desde_espera_de_busqueda(self):
        pedido, _ = self._crear_pedido(estado='espera_de_busqueda')
        detalle = self.client.get(reverse('detalle_pedido', args=[pedido.pk]))
        self.assertContains(detalle, 'Enviar a Selección')

        response = self.client.post(reverse('enviar_a_seleccion', args=[pedido.pk]))
        self.assertEqual(response.status_code, 302)
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, 'seleccion_pendiente')

        detalle = self.client.get(reverse('detalle_pedido', args=[pedido.pk]))
        self.assertContains(detalle, 'Productos Buscados')

    def test_confirmar_producto_vehiculo_y_repuesto(self):
        for tipo, producto, id_key in (
            ('vehiculo', self.vehiculo, 'vehiculo_id'),
            ('repuesto', self.repuesto, 'repuesto_id'),
        ):
            with self.subTest(tipo=tipo):
                pedido, buscado = self._crear_pedido(estado='seleccion_pendiente', tipo_producto=tipo)
                url = reverse('confirmar_producto_buscado', args=[pedido.pk, buscado.pk])
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f'name="{id_key}"')

                self.client.post(url, {id_key: str(producto.pk), 'precio_unitario': '150.00'})
                seleccion = SeleccionProductoBuscado.objects.get(producto_buscado=buscado)
                self.assertEqual(seleccion.estado, 'encontrado')
                self.assertEqual(seleccion.precio_unitario, Decimal('150.00'))
                self.assertEqual(seleccion.precio_total, Decimal('300.00'))
                pedido.refresh_from_db()
                self.assertEqual(pedido.estado, 'seleccion_confirmada')

    def test_confirmar_producto_rechaza_tipo_incorrecto(self):
        pedido, buscado = self._crear_pedido(estado='seleccion_pendiente', tipo_producto='vehiculo')
        url = reverse('confirmar_producto_buscado', args=[pedido.pk, buscado.pk])
        response = self.client.post(url, {
            'repuesto_id': str(self.repuesto.pk), 'precio_unitario': '100.00',
        })
        self.assertEqual(response.status_code, 302)
        self.assertFalse(SeleccionProductoBuscado.objects.filter(producto_buscado=buscado).exists())

    def test_cotizacion_estimada_se_guarda_y_se_muestra(self):
        pedido, _ = self._crear_pedido(estado='seleccion_confirmada')
        SeleccionProductoBuscado.objects.create(
            producto_buscado=pedido.productos_buscados.first(),
            repuesto=self.repuesto, estado='encontrado',
            precio_unitario=Decimal('100.00'), precio_total=Decimal('200.00'),
        )
        url = reverse('cotizar_estimado', args=[pedido.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

        response = self.client.post(url, {
            'flete_usd': '100.00',
            'seguro_usd': '20.00',
            'comision_bancaria_usd': '10.00',
            'otros_usd': '5.00',
            'arancel_porcentaje': '10.00',
            'iva_porcentaje': '10.00',
            'descripcion_solicitud': 'Estimado de prueba',
        })
        self.assertEqual(response.status_code, 302)
        cotizacion = Cotizacion.objects.get(pedido=pedido)
        self.assertEqual(cotizacion.fob_usd, Decimal('200.00'))
        self.assertFalse(cotizacion.es_oficial)

        detalle = self.client.get(reverse('detalle_pedido', args=[pedido.pk]))
        self.assertContains(detalle, 'Estimado de importación')
        self.assertContains(detalle, 'Total estimado (PYG)')

    def test_enviar_y_confirmar_precio_crea_items_y_convierte_a_importacion(self):
        pedido, buscado = self._crear_pedido(estado='seleccion_confirmada')
        SeleccionProductoBuscado.objects.create(
            producto_buscado=buscado, repuesto=self.repuesto, estado='encontrado',
            precio_unitario=Decimal('100.00'), precio_total=Decimal('200.00'),
        )
        Cotizacion.objects.create(
            pedido=pedido, descripcion_solicitud='Estimado',
            fob_usd=Decimal('200.00'), tasa_cambio=Decimal('7000.0000'),
        )

        # El botón debe estar visible en el detalle del pedido de búsqueda.
        detalle = self.client.get(reverse('detalle_pedido', args=[pedido.pk]))
        self.assertContains(detalle, 'Enviar Precio al Cliente')

        response = self.client.get(reverse('enviar_precio_cliente', args=[pedido.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Estimado de importación')

        self.client.post(reverse('enviar_precio_cliente', args=[pedido.pk]))
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, 'precio_enviado_cliente')

        detalle = self.client.get(reverse('detalle_pedido', args=[pedido.pk]))
        self.assertContains(detalle, 'Confirmar Precio')

        self.client.post(reverse('confirmar_precio_cliente', args=[pedido.pk]))
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, 'precio_confirmado_cliente')
        self.assertEqual(pedido.tipo, 'importacion')
        self.assertEqual(pedido.items.count(), 1)
        self.assertTrue(ItemPedido.objects.filter(pedido=pedido, repuesto=self.repuesto).exists())
        self.assertEqual(pedido.monto_total, Decimal('200.00'))

    def test_exportar_pdf_incluye_busquedas_y_estimado(self):
        pedido, buscado = self._crear_pedido(estado='seleccion_confirmada')
        SeleccionProductoBuscado.objects.create(
            producto_buscado=buscado, repuesto=self.repuesto, estado='encontrado',
            precio_unitario=Decimal('100.00'), precio_total=Decimal('200.00'),
        )
        Cotizacion.objects.create(
            pedido=pedido, descripcion_solicitud='Estimado',
            fob_usd=Decimal('200.00'), tasa_cambio=Decimal('7000.0000'),
        )
        response = self.client.get(reverse('exportar_pedido_pdf', args=[pedido.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertIn('pedido_', response['Content-Disposition'])
        self.assertTrue(response.content.startswith(b'%PDF'))

    def test_alta_guarda_caracteristicas_tecnicas_del_vehiculo_buscado(self):
        marca = MarcaVehiculo.objects.create(nombre='Hyundai')
        transmision = TipoTransmision.objects.create(nombre='Automática')
        response = self.client.post(
            reverse('realizar_pedido_busqueda', kwargs={'cliente_id': self.cliente.pk}),
            {
                'cliente': str(self.cliente.pk),
                'moneda': str(self.moneda.pk),
                'observaciones': 'Búsqueda por especificaciones',
                'monto_total': '0',
                'iva': '0',
                'productos-TOTAL_FORMS': '1',
                'productos-INITIAL_FORMS': '0',
                'productos-0-tipo_producto': 'vehiculo',
                'productos-0-descripcion': 'SUV diesel automático',
                'productos-0-cantidad': '1',
                'productos-0-marca_vehiculo': str(marca.pk),
                'productos-0-anio_desde': '2018',
                'productos-0-anio_hasta': '2023',
                'productos-0-combustible': 'diesel',
                'productos-0-transmision': str(transmision.pk),
                'productos-0-cilindrada_desde': '1800',
                'productos-0-cilindrada_hasta': '2500',
                'productos-0-volante_derecha': 'si',
            },
        )
        self.assertEqual(response.status_code, 302)
        producto = ProductoBuscado.objects.get(
            pedido__observaciones='Búsqueda por especificaciones'
        )
        self.assertEqual(producto.marca_vehiculo, marca)
        self.assertEqual(producto.anio_desde, 2018)
        self.assertEqual(producto.anio_hasta, 2023)
        self.assertEqual(producto.combustible, 'diesel')
        self.assertEqual(producto.transmision, transmision)
        self.assertEqual(producto.cilindrada_desde, 1800)
        self.assertEqual(producto.volante_derecha, 'si')
        self.assertIn('Diésel', producto.resumen_especificaciones())

    def test_recomendar_por_especificaciones_incluye_encontrados_y_deduplica(self):
        marca = MarcaVehiculo.objects.create(nombre='Kia')
        transmision = TipoTransmision.objects.create(nombre='Automática')
        disponible = Vehiculo.objects.create(
            nombre='Kia Sorento diesel', año=2021, cilindrada_cc=2200,
            codigo_chasis='ABC1234567890001', costo_compra=Decimal('10000.00'),
            estado='elegible_importacion', marca=marca, transmision=transmision,
            combustible='diesel', volante_a_la_derecha=True,
        )
        encontrado = Vehiculo.objects.create(
            nombre='Kia Sportage encontrado', año=2020, cilindrada_cc=2000,
            codigo_chasis='ABC1234567890002', costo_compra=Decimal('10000.00'),
            estado='vendido', marca=marca, transmision=transmision,
            combustible='diesel', volante_a_la_derecha=True,
        )
        descartado = Vehiculo.objects.create(
            nombre='Kia nafta', año=2021, cilindrada_cc=2200,
            codigo_chasis='ABC1234567890003', costo_compra=Decimal('10000.00'),
            estado='elegible_importacion', marca=marca, transmision=transmision,
            combustible='nafta', volante_a_la_derecha=True,
        )
        otro_pedido, otro_producto = self._crear_pedido(
            estado='buscando', tipo_producto='vehiculo', descripcion='Otro pedido',
        )
        SeleccionProductoBuscado.objects.create(
            producto_buscado=otro_producto, vehiculo=encontrado, estado='encontrado',
            precio_unitario=Decimal('100.00'), precio_total=Decimal('100.00'),
        )

        resultados, aviso = recomendar_vehiculos_por_especificaciones(
            pedido_tipo='busqueda', marca_id=marca.pk, anio_desde='2019',
            anio_hasta='2022', combustible='diesel', transmision_id=transmision.pk,
            cilindrada_desde='1800', cilindrada_hasta='2500', volante_derecha='si',
        )
        self.assertEqual(aviso, '')
        self.assertEqual(
            {item['id'] for item in resultados}, {disponible.pk, encontrado.pk}
        )
        self.assertNotIn(descartado.pk, [item['id'] for item in resultados])
        self.assertEqual(
            {item['origen'] for item in resultados if item['id'] == encontrado.pk},
            {'encontrado'},
        )
        self.assertIn('Diésel', resultados[0]['resumen'])

        vacios, aviso_vacio = recomendar_vehiculos_por_especificaciones()
        self.assertEqual(vacios, [])
        self.assertIn('al menos una característica', aviso_vacio)
        self.assertEqual(
            resumen_desde_filtros({'combustible': 'diesel', 'volante_derecha': 'si'}),
            'Combustible Diésel; Volante a la derecha',
        )

    def test_endpoint_recomendar_valida_parametros_y_exige_login(self):
        url = reverse('recomendar_vehiculos_api')
        response = self.client.get(url, {'anio_desde': 'no-es-numero'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['results'], [])

        self.client.logout()
        response = self.client.get(url, {'combustible': 'diesel'})
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response['Location'])

    def test_encargado_arma_lista_y_cliente_la_acepta(self):
        pedido, producto = self._crear_pedido(
            estado='buscando', tipo_producto='vehiculo', descripcion='SUV buscado',
        )
        url_gestion = reverse('gestionar_candidatos', args=[pedido.pk, producto.pk])
        response = self.client.get(url_gestion)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Características indicadas por el cliente')

        self.client.post(url_gestion, {
            'accion': 'agregar', 'vehiculo': str(self.vehiculo.pk),
            'precio_unitario': '12000.00', 'observaciones': 'Coincide con el año',
        })
        self.assertEqual(producto.candidatos.count(), 1)
        # El mismo vehículo no se duplica en la lista.
        self.client.post(url_gestion, {
            'accion': 'agregar', 'vehiculo': str(self.vehiculo.pk),
            'precio_unitario': '12500.00',
        })
        self.assertEqual(producto.candidatos.count(), 1)

        self.client.post(url_gestion, {'accion': 'enviar_lista'})
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, 'lista_propuesta_cliente')
        self.assertEqual(
            list(producto.candidatos.values_list('estado', flat=True)), ['propuesto']
        )

        url_resumen = reverse('resumen_lista_vehiculos', args=[pedido.pk])
        response = self.client.get(url_resumen)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.vehiculo.nombre)
        self.assertContains(response, 'Aceptar lista')

        self.client.post(url_resumen, {'accion': 'aceptar'})
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, 'seleccion_pendiente')
        self.assertEqual(
            list(producto.candidatos.values_list('estado', flat=True)), ['aceptado']
        )

    def test_cliente_rechaza_lista_con_motivo_y_vuelve_a_buscando(self):
        pedido, producto = self._crear_pedido(
            estado='lista_propuesta_cliente', tipo_producto='vehiculo',
            descripcion='SUV buscado',
        )
        candidato = CandidatoVehiculoBuscado.objects.create(
            producto_buscado=producto, vehiculo=self.vehiculo,
            precio_unitario=Decimal('12000.00'), estado='propuesto',
        )
        url_resumen = reverse('resumen_lista_vehiculos', args=[pedido.pk])
        response = self.client.post(url_resumen, {
            'accion': 'rechazar', 'motivo': 'Ninguno es 4x4',
        })
        self.assertEqual(response.status_code, 302)
        pedido.refresh_from_db()
        candidato.refresh_from_db()
        self.assertEqual(pedido.estado, 'buscando')
        self.assertEqual(pedido.motivo_cancelacion, 'Ninguno es 4x4')
        self.assertEqual(candidato.estado, 'rechazado')

        # Sin motivo no se acepta el rechazo.
        CandidatoVehiculoBuscado.objects.filter(pk=candidato.pk).update(estado='propuesto')
        pedido.enviar_lista_cliente()
        response = self.client.post(url_resumen, {'accion': 'rechazar', 'motivo': '  '})
        self.assertEqual(response.status_code, 302)
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, 'lista_propuesta_cliente')

    def test_detalle_y_pdf_muestran_lista_propuesta(self):
        pedido, producto = self._crear_pedido(
            estado='lista_propuesta_cliente', tipo_producto='vehiculo',
            descripcion='SUV buscado',
        )
        CandidatoVehiculoBuscado.objects.create(
            producto_buscado=producto, vehiculo=self.vehiculo,
            precio_unitario=Decimal('12000.00'), estado='propuesto',
            resumen_especificaciones='Marca Kia; Año 2023',
        )
        detalle = self.client.get(reverse('detalle_pedido', args=[pedido.pk]))
        self.assertContains(detalle, 'Lista de vehículos propuesta')
        self.assertContains(detalle, 'Ver lista y aceptar/rechazar')
        self.assertContains(detalle, 'Marca Kia')

        pdf = self.client.get(reverse('exportar_pedido_pdf', args=[pedido.pk]))
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF'))

    def _datos_alta_busqueda(self, observaciones, enlace=None, descripcion='SUV buscado'):
        datos = {
            'cliente': str(self.cliente.pk),
            'moneda': str(self.moneda.pk),
            'observaciones': observaciones,
            'monto_total': '0',
            'iva': '0',
            'productos-TOTAL_FORMS': '1',
            'productos-INITIAL_FORMS': '0',
            'productos-0-tipo_producto': 'vehiculo',
            'productos-0-cantidad': '1',
        }
        if descripcion is not None:
            datos['productos-0-descripcion'] = descripcion
        if enlace is not None:
            datos['productos-0-enlace'] = enlace
        return datos

    def test_alta_guarda_enlace_valido(self):
        enlace = 'https://www.ejemplo-corea.co.kr/vehiculos/sorento-2021'
        response = self.client.post(
            reverse('realizar_pedido_busqueda', kwargs={'cliente_id': self.cliente.pk}),
            self._datos_alta_busqueda('Pedido con enlace válido', enlace=enlace),
        )
        self.assertEqual(response.status_code, 302)
        producto = ProductoBuscado.objects.get(pedido__observaciones='Pedido con enlace válido')
        self.assertEqual(producto.enlace, enlace)
        self.assertEqual(producto.descripcion, 'SUV buscado')

    def test_enlaces_con_esquema_no_web_se_rechazan(self):
        url = reverse('realizar_pedido_busqueda', kwargs={'cliente_id': self.cliente.pk})
        for enlace in ('javascript:alert(1)', 'ftp://ejemplo.com/repuesto'):
            with self.subTest(enlace=enlace):
                response = self.client.post(
                    url,
                    self._datos_alta_busqueda(
                        f'Pedido enlace inválido {enlace.split(":")[0]}',
                        enlace=enlace,
                    ),
                )
                self.assertEqual(response.status_code, 200)
        self.assertFalse(Pedido.objects.filter(
            observaciones__startswith='Pedido enlace inválido'
        ).exists())

    def test_fila_solo_con_enlace_crea_descripcion_automatica(self):
        enlace = 'https://ejemplo.com/anuncio-solo-link'
        response = self.client.post(
            reverse('realizar_pedido_busqueda', kwargs={'cliente_id': self.cliente.pk}),
            self._datos_alta_busqueda('Pedido solo enlace', enlace=enlace, descripcion=None),
        )
        self.assertEqual(response.status_code, 302)
        producto = ProductoBuscado.objects.get(pedido__observaciones='Pedido solo enlace')
        self.assertEqual(producto.enlace, enlace)
        self.assertTrue(producto.descripcion.startswith('Vehículo según enlace:'))
        self.assertIn(enlace, producto.descripcion)

    def test_fila_sin_descripcion_y_sin_enlace_no_crea_pedido(self):
        response = self.client.post(
            reverse('realizar_pedido_busqueda', kwargs={'cliente_id': self.cliente.pk}),
            self._datos_alta_busqueda('Pedido sin datos', descripcion=None),
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Pedido.objects.filter(observaciones='Pedido sin datos').exists())

    def test_enlace_se_muestra_en_pantallas_y_documentos(self):
        enlace = 'https://ejemplo.com/a'
        pedido, producto = self._crear_pedido(
            estado='lista_propuesta_cliente', tipo_producto='vehiculo',
            descripcion='SUV buscado',
        )
        producto.enlace = enlace
        producto.save(update_fields=['enlace'])

        detalle = self.client.get(reverse('detalle_pedido', args=[pedido.pk]))
        self.assertContains(detalle, f'href="{enlace}"')

        confirmar = self.client.get(reverse(
            'confirmar_producto_buscado', args=[pedido.pk, producto.pk]
        ))
        self.assertContains(confirmar, f'href="{enlace}"')

        gestionar = self.client.get(reverse(
            'gestionar_candidatos', args=[pedido.pk, producto.pk]
        ))
        self.assertContains(gestionar, f'href="{enlace}"')

        resumen = self.client.get(reverse('resumen_lista_vehiculos', args=[pedido.pk]))
        self.assertContains(resumen, f'href="{enlace}"')

        impresion = self.client.get(reverse(
            'imprimir_producto_buscado', args=[pedido.pk, producto.pk]
        ))
        self.assertContains(impresion, f'href="{enlace}"')

        html_pdf = render_to_string('clientes_pedidos/pedido_pdf.html', {
            'pedido': pedido,
            'selecciones': [],
        })
        self.assertIn(f'href="{enlace}"', html_pdf)

        pdf = self.client.get(reverse('exportar_pedido_pdf', args=[pedido.pk]))
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b'%PDF'))
