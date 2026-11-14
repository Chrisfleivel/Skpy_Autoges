"""
Comandos de control de la numeración fiscal.

* ``verificar_numeracion``: reporta el estado de los puntos de expedición,
  el próximo número a emitir y los pedidos facturados que todavía no
  tienen registro de factura.
* ``regularizar_facturas_previas``: crea el registro de factura de los
  pedidos facturados antes de que existiera la numeración fiscal, asignando
  el correlativo en orden cronológico para que no queden huecos.
"""
from django.core.management.base import BaseCommand

from clientes_pedidos.models import Pedido
from configuraciones_maestras.models import Factura, PuntoExpedicion


class Command(BaseCommand):
    help = 'Verifica la configuración de los puntos de expedición y el estado de la numeración fiscal.'

    def handle(self, *args, **options):
        puntos = PuntoExpedicion.objects.select_related('empresa', 'sucursal').order_by(
            'empresa__nombre', 'nombre'
        )

        self.stdout.write('')
        self.stdout.write(self.style.MIGRATE_HEADING('Puntos de expedición'))
        if not puntos:
            self.stdout.write(
                self.style.WARNING(
                    '  No hay puntos de expedición configurados. '
                    'Sin uno activo no se pueden emitir facturas.'
                )
            )
        for punto in puntos:
            estado = self.style.SUCCESS('activo') if punto.activo else self.style.ERROR('inactivo')
            self.stdout.write(
                f'  {punto.nombre} '
                f'({self.style.MIGRATE_LABEL(punto.prefijo)}) '
                f'| empresa: {punto.empresa.nombre} '
                f'| sucursal: {punto.sucursal.nombre if punto.sucursal else "—"} '
                f'| {estado} '
                f'| último: {punto.numero_secuencial_actual} '
                f'| próximo: {self.style.MIGRATE_LABEL(punto.proximo_numero)}'
            )

        facturas = Factura.objects.count()
        anuladas = Factura.objects.filter(estado='ANULADA').count()
        self.stdout.write('')
        self.stdout.write(self.style.MIGRATE_HEADING('Facturas emitidas'))
        self.stdout.write(f'  Total registradas: {facturas} (anuladas: {anuladas})')

        pendientes = (
            Pedido.objects.filter(factura_pdf__isnull=False)
            .exclude(facturas_emitidas__isnull=False)
            .order_by('fecha_pedido')
        )
        self.stdout.write('')
        self.stdout.write(self.style.MIGRATE_HEADING('Pedidos facturados sin registro de factura'))
        if not pendientes:
            self.stdout.write(self.style.SUCCESS('  Ninguno.'))
        else:
            self.stdout.write(
                self.style.WARNING(
                    f'  {pendientes.count()} pedido(s) tienen PDF pero no están registrados en el libro '
                    'de facturas.'
                )
            )
            for pedido in pendientes:
                self.stdout.write(
                    f'  Pedido #{pedido.pk} | {pedido.fecha_pedido:%d/%m/%Y %H:%M} '
                    f'| {pedido.cliente} | total {pedido.monto_total}'
                )
            self.stdout.write('')
            self.stdout.write(
                '  Para registrarlos: manage.py regularizar_facturas_previas'
            )
        self.stdout.write('')