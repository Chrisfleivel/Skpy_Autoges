"""Audita la integridad chasis ↔ vehículo en las líneas de factura comercial.

Uso::

    manage.py verificar_items_factura [--strict]

Es solo lectura: no modifica la base. Sirve para detectar datos históricos
antes de aplicar la restricción ``item_chasis_con_vehiculo``.
"""
import sys

from django.core.management.base import BaseCommand

from compras.models import FacturaItem
from inventario.models import normalizar_vin


class Command(BaseCommand):
    help = 'Detecta líneas de factura con chasis huérfano o distinto del vehículo.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--strict',
            action='store_true',
            help='Termina con código 1 si hay errores.',
        )

    def handle(self, *args, **options):
        # La consola de Windows usa cp1252; forzamos utf-8 para los acentos.
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')

        items = FacturaItem.objects.select_related(
            'factura', 'vehiculo', 'repuesto'
        ).order_by('factura__fecha', 'id')

        errores = []
        avisos = []

        for item in items:
            chasis = normalizar_vin(item.chasis)
            etiqueta = f'Ítem #{item.id} · {item.factura.numero} · {item.descripcion}'

            if chasis and item.vehiculo_id is None:
                errores.append(f'{etiqueta}: declara chasis {chasis} sin vehículo vinculado.')
                continue

            if item.vehiculo_id and not chasis:
                errores.append(
                    f'{etiqueta}: tiene vehículo {item.vehiculo} sin chasis en la línea.'
                )
                continue

            if item.vehiculo_id and chasis != normalizar_vin(item.vehiculo.codigo_chasis):
                errores.append(
                    f'{etiqueta}: chasis {chasis} ≠ VIN del vehículo '
                    f'{normalizar_vin(item.vehiculo.codigo_chasis)}.'
                )
                continue

            if item.repuesto_id and chasis:
                errores.append(f'{etiqueta}: línea de repuesto con chasis {chasis}.')
                continue

            if item.vehiculo_id is None and item.repuesto_id is None:
                avisos.append(f'{etiqueta}: sin producto vinculado (chasis vacío).')

        self.stdout.write(
            self.style.SUCCESS(
                f'Revisadas {items.count()} líneas de factura comercial.'
            )
        )
        for aviso in avisos:
            self.stdout.write(self.style.WARNING(f'  Aviso: {aviso}'))
        for error in errores:
            self.stdout.write(self.style.ERROR(f'  Error: {error}'))

        if errores:
            self.stdout.write(
                self.style.ERROR(f'Integridad incorrecta: {len(errores)} error(es).')
            )
            if options['strict']:
                raise SystemExit(1)
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f'Integridad correcta: 0 error(es), {len(avisos)} aviso(s).'
                )
            )
