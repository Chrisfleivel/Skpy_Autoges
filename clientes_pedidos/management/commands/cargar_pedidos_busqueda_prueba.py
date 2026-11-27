"""Carga pedidos de búsqueda de prueba con sus estimados de importación.

Idempotente: la clave lógica es el valor de ``observaciones`` (prefijo
``[PRUEBA-BUSQUEDA]``). No modifica tasas de cambio: sólo las lee.
"""

from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from clientes_pedidos.models import (
    Cliente, Cotizacion, Pedido, ProductoBuscado, SeleccionProductoBuscado,
)
from clientes_pedidos.services import calcular_estimado_importacion, guardar_estimado
from configuraciones_maestras.models import Moneda
from inventario.models import Repuesto, Vehiculo


CLAVE = '[PRUEBA-BUSQUEDA]'


class Command(BaseCommand):
    help = 'Crea/actualiza pedidos de búsqueda de prueba (vehículo, repuesto, mixto y cancelado) con estimado.'

    def handle(self, *args, **options):
        cliente = Cliente.objects.filter(pk=26).first() or Cliente.objects.first()
        if cliente is None:
            self.stderr.write(self.style.ERROR('No hay clientes en la base de datos.'))
            return

        moneda = Moneda.objects.filter(codigo='USD').first()
        vehiculo = Vehiculo.objects.filter(estado='elegible_importacion').first()
        repuesto = Repuesto.objects.filter(estado='elegible_importacion').first()
        if vehiculo is None or repuesto is None:
            self.stderr.write(self.style.ERROR(
                'Se necesita al menos un vehículo y un repuesto elegibles para importación.'
            ))
            return

        casos = [
            {
                'sufijo': 'VEHICULO',
                'items': [('vehiculo', 'Kia Sportage 2026 tipo deportivo', 1, vehiculo, Decimal('18000.00'))],
                'estado': 'buqueda_concluida_aprobada',
            },
            {
                'sufijo': 'REPUESTO',
                'items': [('repuesto', 'Radiador de aluminio para importación', 4, repuesto, Decimal('120.00'))],
                'estado': 'buqueda_concluida_aprobada',
            },
            {
                'sufijo': 'MIXTO',
                'items': [
                    ('vehiculo', 'SUV 4x4 2023', 1, vehiculo, Decimal('16000.00')),
                    ('repuesto', 'Juego de repuestos de motor', 2, repuesto, Decimal('250.00')),
                ],
                'estado': 'seleccion_pendiente',
            },
            {
                'sufijo': 'CANCELADO',
                'items': [('repuesto', 'Repuesto cancelado por el cliente', 1, repuesto, Decimal('90.00'))],
                'estado': 'cancelado',
                'motivo': 'El cliente desistió de la búsqueda',
            },
            {
                'sufijo': 'RECHAZADO',
                'items': [('vehiculo', 'Vehículo rechazado por no cumplir especificaciones', 1, vehiculo, Decimal('14000.00'))],
                'estado': 'rechazado',
                'motivo': 'No cumple las especificaciones solicitadas',
            },
        ]

        for caso in casos:
            observaciones = f'{CLAVE} {caso["sufijo"]}'
            pedido, created = Pedido.objects.get_or_create(
                cliente=cliente,
                observaciones=observaciones,
                defaults={
                    'tipo': 'busqueda',
                    'estado': caso['estado'],
                    'moneda': moneda,
                    'monto_total': Decimal('0'),
                    'iva': Decimal('0'),
                    'motivo_cancelacion': caso.get('motivo', ''),
                    'fecha_pedido': timezone.now(),
                },
            )
            # Pedido.save() fuerza 'espera_de_busqueda' al crear; se corrige
            # explícitamente para que el caso de prueba quede en su estado.
            if pedido.estado != caso['estado']:
                pedido.estado = caso['estado']
                pedido.save(update_fields=['estado'])

            for tipo, descripcion, cantidad, producto, precio in caso['items']:
                buscado, _ = ProductoBuscado.objects.get_or_create(
                    pedido=pedido,
                    descripcion=descripcion,
                    defaults={
                        'tipo_producto': tipo,
                        'cantidad': cantidad,
                        'vehiculo': producto if tipo == 'vehiculo' else None,
                        'repuesto': producto if tipo == 'repuesto' else None,
                    },
                )
                seleccion, _ = SeleccionProductoBuscado.objects.get_or_create(
                    producto_buscado=buscado,
                    defaults={
                        'estado': 'encontrado' if caso['estado'] not in {'cancelado', 'rechazado'} else 'pendiente',
                        'vehiculo': producto if tipo == 'vehiculo' else None,
                        'repuesto': producto if tipo == 'repuesto' else None,
                        'precio_unitario': precio,
                        'precio_total': precio * cantidad,
                    },
                )
                if seleccion.precio_unitario != precio:
                    seleccion.precio_unitario = precio
                    seleccion.precio_total = precio * cantidad
                    seleccion.save(update_fields=['precio_unitario', 'precio_total'])

            estimado = calcular_estimado_importacion(
                pedido,
                flete_usd=Decimal('850.00'),
                seguro_usd=Decimal('120.00'),
                comision_bancaria_usd=Decimal('45.00'),
                otros_usd=Decimal('80.00'),
                arancel_porcentaje=Decimal('10.00'),
                iva_porcentaje=Decimal('10.00'),
            )
            guardar_estimado(pedido, estimado, descripcion_solicitud=observaciones)
            estado = 'creado' if created else 'actualizado'
            self.stdout.write(self.style.SUCCESS(
                f'Pedido #{pedido.pk} ({caso["sufijo"]}) {estado} con estimado USD {estimado.total_usd}.'
            ))

        total = Pedido.objects.filter(observaciones__startswith=CLAVE).count()
        self.stdout.write(self.style.SUCCESS(f'Pedidos de prueba de búsqueda: {total}.'))
