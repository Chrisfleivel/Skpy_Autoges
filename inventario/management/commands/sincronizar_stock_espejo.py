"""
Reconstruye los campos espejo ``stock_actual``/``stock_reservado`` de los
repuestos a partir de los datos físicos de ``StockRepuesto``.

Los campos ``Repuesto.stock_actual``/``stock_reservado`` siguen siendo leídos
por ``clientes_pedidos`` y por los reportes, así que se mantiene como espejo de
``StockRepuesto`` (el cálculo real). Si el espejo se desincroniza por una
escritura que salteó los servicios, este comando lo reconstruye:

    manage.py sincronizar_stock_espejo [--dry-run]
"""

from django.core.management.base import BaseCommand

from inventario.models import Repuesto
from inventario.services import sincronizar_espejo, sumatoria_stock


class Command(BaseCommand):
    help = 'Reconstruye el espejo stock_actual/stock_reservado de los repuestos desde StockRepuesto.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Muestra los cambios que haría sin escribirlos.',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        modificados = 0

        for repuesto in Repuesto.objects.all().iterator():
            total, reservado = sumatoria_stock(repuesto)
            if repuesto.stock_actual != total or repuesto.stock_reservado != reservado:
                modificados += 1
                self.stdout.write(
                    f'  {repuesto.codigo_repuesto}: '
                    f'actual {repuesto.stock_actual} -> {total} | '
                    f'reservado {repuesto.stock_reservado} -> {reservado}'
                )
                if not dry_run:
                    sincronizar_espejo(repuesto)

        if dry_run and modificados:
            self.stdout.write('  Modo simulación: no se escribe nada.')

        self.stdout.write(self.style.SUCCESS(
            f'{modificados} repuesto(s) con espejo fuera de sync.'
        ))
