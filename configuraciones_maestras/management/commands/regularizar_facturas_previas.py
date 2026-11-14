"""
Registra en el libro de facturas las ventas facturadas antes de que
existiera la numeración fiscal (los PDF quedaron con el número del pedido).

El correlativo se asigna en orden cronológico de ``fecha_pedido`` para que
quede corrido, sin huecos: un número faltante en la secuencia es un
problema en una auditoría de la DNIT.

Uso::

    manage.py regularizar_facturas_previas [--dry-run] [--sin-pdf]
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from clientes_pedidos.models import Pedido
from cobranzas.facturacion import generar_pdf_factura, registrar_factura_previa


class Command(BaseCommand):
    help = 'Registra en el libro de facturas las ventas facturadas antes de la numeración fiscal.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Solo muestra lo que se haría, sin escribir nada.',
        )
        parser.add_argument(
            '--sin-pdf',
            action='store_true',
            help='No regenera el PDF de las facturas regularizadas.',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        sin_pdf = options['sin_pdf']

        pendientes = (
            Pedido.objects.filter(factura_pdf__isnull=False)
            .exclude(facturas_emitidas__isnull=False)
            .select_related('cliente', 'vendedor', 'sucursal')
            .order_by('fecha_pedido', 'id')
        )

        if not pendientes:
            self.stdout.write(self.style.SUCCESS('No hay facturas previas por regularizar.'))
            return

        self.stdout.write(self.style.MIGRATE_HEADING(
            f'Regularizando {pendientes.count()} factura(s) previa(s)'
        ))
        if dry_run:
            self.stdout.write(self.style.WARNING('  Modo simulación: no se escribe nada.'))

        registradas = 0
        for pedido in pendientes:
            if dry_run:
                self.stdout.write(
                    f'  Pedido #{pedido.pk} | {pedido.fecha_pedido:%d/%m/%Y %H:%M} '
                    f'| {pedido.cliente} | total {pedido.monto_total}'
                )
                continue

            try:
                with transaction.atomic():
                    factura = registrar_factura_previa(pedido)
            except Exception as exc:
                self.stdout.write(
                    self.style.ERROR(f'  Pedido #{pedido.pk}: no se pudo registrar ({exc})')
                )
                continue

            if factura is None:
                continue

            if not sin_pdf:
                generar_pdf_factura(factura)

            registradas += 1
            self.stdout.write(
                f'  {self.style.SUCCESS("OK")} Pedido #{pedido.pk} → '
                f'{self.style.MIGRATE_LABEL(factura.numero_factura)}'
            )

        if dry_run:
            self.stdout.write('')
            self.stdout.write('  Ejecutá sin --dry-run para aplicar los cambios.')
        else:
            self.stdout.write('')
            self.stdout.write(self.style.SUCCESS(f'{registradas} factura(s) regularizada(s).'))
