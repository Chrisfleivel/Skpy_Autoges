"""
Recalcula el IVA de las facturas de venta ya emitidas.

Hasta la corrección de ``Pedido.calcular_iva()`` el IVA se calculaba
multiplicando el total por 0,10. Eso **sumaba** IVA en lugar de **extraerlo**
(los precios paraguayos ya lo incluyen): sobrestimaba el IVA, subestimaba el
neto y dejaba una factura que no cierra contra su propio total.

El comando **no cambia el total** de la factura ni el saldo pendiente: solo
vuelve a separar ese total en ``subtotal`` (neto) e ``iva`` con la mezcla de
tasas de los ítems del pedido. El total es el importe efectivamente cobrado y
no se toca. Es idempotente: la segunda corrida no modifica nada.

Uso::

    manage.py recalcular_iva_facturas --dry-run            # ver qué cambiaría
    manage.py recalcular_iva_facturas                      # aplicar
    manage.py recalcular_iva_facturas --factura 001-001-001-0000002
    manage.py recalcular_iva_facturas --pdf                # reimprimir las corregidas
"""
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from clientes_pedidos.models import Pedido
from configuraciones_maestras.models import Factura


def _fmt(valor):
    """Importe con dos decimales, sin notación científica."""
    return f'{Decimal(valor):,.2f}'.replace(',', '_').replace('.', ',').replace('_', '.')


class Command(BaseCommand):
    help = 'Recalcula el IVA (extraído del total) de las facturas de venta ya emitidas.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Solo muestra lo que se haría, sin escribir nada.',
        )
        parser.add_argument(
            '--factura',
            metavar='NUMERO',
            help='Procesa una sola factura, por su número fiscal '
                 '(ej. 001-001-001-0000002).',
        )
        parser.add_argument(
            '--pdf',
            action='store_true',
            help='Regenera el PDF de las facturas corregidas.',
        )
        parser.add_argument(
            '--incluir-sin-iva',
            action='store_true',
            help='También corrige las facturas registradas con IVA 0 aunque los '
                 'ítems declaren una tasa gravada. Por defecto se omiten para '
                 'revisarlas a mano: puede tratarse de una operación exenta.',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        numero = (options['factura'] or '').strip()
        regenerar_pdf = options['pdf']
        incluir_sin_iva = options['incluir_sin_iva']

        facturas = (
            Factura.objects.select_related('pedido', 'cliente', 'punto_expedicion')
            .order_by('fecha_emision', 'id')
        )
        if numero:
            facturas = facturas.filter(numero_factura=numero)
            if not facturas.exists():
                raise CommandError(f'No existe la factura "{numero}".')

        total_facturas = facturas.count()
        if not total_facturas:
            self.stdout.write(self.style.SUCCESS('No hay facturas para revisar.'))
            return

        self.stdout.write(self.style.MIGRATE_HEADING(
            f'Revisando {total_facturas} factura(s)'
        ))
        if dry_run:
            self.stdout.write(self.style.WARNING('  Modo simulación: no se escribe nada.'))
        self.stdout.write('')

        corregidas = 0
        sin_cambios = 0
        omitidas = 0
        avisos = 0

        for factura in facturas:
            pedido = factura.pedido
            etiqueta = f'{factura.numero_factura} ({factura.get_estado_display()})'

            # 1) Sin pedido no hay ítems: no se puede saber la mezcla de tasas.
            if pedido is None:
                omitidas += 1
                avisos += 1
                self.stdout.write(self.style.WARNING(
                    f'  OMITIDA  {etiqueta}: no tiene pedido asociado; '
                    'no se puede reconstruir el desglose.'
                ))
                continue

            if factura.total is None or factura.total <= 0:
                omitidas += 1
                avisos += 1
                self.stdout.write(self.style.WARNING(
                    f'  OMITIDA  {etiqueta}: el total de la factura no es positivo.'
                ))
                continue

            # Sin ítems no hay tasas: asumir 10% sería inventar un dato fiscal.
            if not pedido.items.exists():
                omitidas += 1
                avisos += 1
                self.stdout.write(self.style.WARNING(
                    f'  OMITIDA  {etiqueta}: el pedido no tiene ítems; '
                    'no se puede reconstruir el desglose.'
                ))
                continue

            subtotal_nuevo, iva_nuevo = pedido.desglose_iva(factura.total)

            # 2) Una factura registrada sin IVA puede ser una operación exenta
            #    mal clasificada: no se inventa un IVA que la DNIT no vio.
            if factura.iva == 0 and iva_nuevo > 0 and not incluir_sin_iva:
                omitidas += 1
                avisos += 1
                self.stdout.write(self.style.WARNING(
                    f'  OMITIDA  {etiqueta}: registrada con IVA 0 y los ítems '
                    f'declaran una tasa gravada (serían {_fmt(iva_nuevo)}). '
                    'Revisala; con --incluir-sin-iva se corrige igual.'
                ))
                continue

            # 3) Aviso (no bloqueante): el total impreso y la suma de los ítems
            #    no coinciden. El IVA se extrae del total de la factura, que es
            #    el importe cobrado, pero conviene revisarlo.
            suma_items = pedido.calcular_monto_total()
            if abs(suma_items - factura.total) >= Decimal('0.01'):
                avisos += 1
                self.stdout.write(self.style.WARNING(
                    f'  AVISO    {etiqueta}: la suma de los ítems es '
                    f'{_fmt(suma_items)} y el total de la factura {_fmt(factura.total)}. '
                    'El IVA se calcula sobre el total de la factura.'
                ))

            if factura.iva == iva_nuevo and factura.subtotal == subtotal_nuevo:
                sin_cambios += 1
                self.stdout.write(f'  OK       {etiqueta}: IVA {_fmt(iva_nuevo)} (sin cambios)')
                continue

            self.stdout.write(
                f'  {"CAMBIARÍA" if dry_run else self.style.SUCCESS("CORREGIDA")}  '
                f'{etiqueta}: '
                f'IVA {_fmt(factura.iva)} -> {_fmt(iva_nuevo)} | '
                f'neto {_fmt(factura.subtotal)} -> {_fmt(subtotal_nuevo)}'
            )

            if dry_run:
                corregidas += 1
                continue

            with transaction.atomic():
                factura.subtotal = subtotal_nuevo
                factura.iva = iva_nuevo
                factura.save(update_fields=['subtotal', 'iva'])

                # El pedido conserva su propio total; su IVA se extrae de ese
                # total (que normalmente coincide con el de la factura).
                total_pedido = pedido.monto_total or Decimal('0.00')
                iva_pedido = (
                    pedido.desglose_iva(total_pedido)[1]
                    if total_pedido > 0 else iva_nuevo
                )
                Pedido.objects.filter(pk=pedido.pk).update(iva=iva_pedido)

            corregidas += 1

            if regenerar_pdf:
                # Import local: el módulo de facturación importa modelos y
                # plantillas que no hacen falta para el modo simulación.
                from cobranzas.facturacion import generar_pdf_factura

                try:
                    ruta = generar_pdf_factura(factura)
                except Exception as exc:  # el IVA ya está corregido
                    avisos += 1
                    self.stdout.write(self.style.ERROR(
                        f'           No se pudo regenerar el PDF: {exc}'
                    ))
                else:
                    if ruta:
                        self.stdout.write(f'           PDF regenerado: {ruta}')
                    else:
                        avisos += 1
                        self.stdout.write(self.style.WARNING(
                            '           No se pudo regenerar el PDF.'
                        ))

        self.stdout.write('')
        if dry_run:
            self.stdout.write(f'  {corregidas} factura(s) se corregirían.')
            self.stdout.write('  Ejecutá sin --dry-run para aplicar los cambios.')
        else:
            self.stdout.write(self.style.SUCCESS(
                f'{corregidas} factura(s) corregida(s).'
            ))
        self.stdout.write(
            f'  Sin cambios: {sin_cambios} | Omitidas: {omitidas} | Avisos: {avisos}'
        )
