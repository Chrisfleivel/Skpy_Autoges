"""Carga facturas comerciales de prueba para embarques existentes.

Crea una `compras.FacturaComercial` por `Embarque`, con un único `FacturaItem`
genérico y total declarado igual a la suma de sus líneas. Es idempotente por
`(proveedor, numero)`. No modifica `Embarque`, no crea contenedores, no asigna
`EmbarqueItem`, no registra pagos ni cierra embarques a inventario.
"""

from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from compras.models import FacturaComercial, FacturaItem
from compras.services import confirmar_factura
from configuraciones_maestras.models import Proveedor
from core.models import Moneda
from importaciones.models import Embarque


class Command(BaseCommand):
    help = (
        'Crea facturas comerciales de prueba (BORRADOR por defecto) para '
        'embarques ya cargados. Idempotente por proveedor + número.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--proveedor-id',
            type=int,
            default=None,
            help='Proveedor a usar. Por defecto: primer proveedor activo.',
        )
        parser.add_argument(
            '--embarque-id',
            type=int,
            default=None,
            help='Crear solo para el embarque indicado. Por defecto: todos.',
        )
        parser.add_argument(
            '--precio',
            type=Decimal,
            default=Decimal('100.00'),
            help='Precio unitario USD del ítem de prueba. Default: 100.00.',
        )
        parser.add_argument(
            '--confirmar',
            action='store_true',
            help='Confirmar la factura después de crearla (valida total = suma de ítems).',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Mostrar qué se haría sin escribir en la base de datos.',
        )

    def handle(self, *args, **options):
        proveedor = self._obtener_proveedor(options['proveedor_id'])
        precio = options['precio']
        if precio < 0:
            raise CommandError('El precio no puede ser negativo.')

        embarques = Embarque.objects.order_by('pk')
        if options['embarque_id'] is not None:
            embarques = embarques.filter(pk=options['embarque_id'])
        embarques = list(embarques)
        if not embarques:
            self.stdout.write(self.style.WARNING('No hay embarques para procesar.'))
            return

        creadas = 0
        existentes = 0
        hoy = timezone.localdate()

        for embarque in embarques:
            numero = f'PRUEBA-E{embarque.pk}-01'
            existente = FacturaComercial.objects.filter(
                proveedor=proveedor, numero=numero,
            ).first()

            if options['dry_run']:
                accion = 'actualizar/confirmar' if existente else 'crear'
                self.stdout.write(
                    f'[dry-run] Embarque #{embarque.pk}: {accion} factura '
                    f'{proveedor} · {numero}, total={precio}, moneda={Moneda.USD}'
                )
                continue

            if existente is not None:
                existentes += 1
                self.stdout.write(
                    f'Embarque #{embarque.pk}: factura {numero} ya existe '
                    f'(estado={existente.estado}).'
                )
                if options['confirmar'] and existente.estado == FacturaComercial.Estado.BORRADOR:
                    confirmar_factura(existente)
                    self.stdout.write(f'  -> confirmada {existente.numero}')
                continue

            with transaction.atomic():
                factura = self._crear_factura(
                    embarque=embarque,
                    proveedor=proveedor,
                    numero=numero,
                    precio=precio,
                    fecha=embarque.fecha_embarque or hoy,
                )
                if options['confirmar']:
                    confirmar_factura(factura)
                    estado_final = factura.estado
                else:
                    estado_final = factura.estado

            creadas += 1
            self.stdout.write(
                self.style.SUCCESS(
                    f'Embarque #{embarque.pk}: creada factura {factura.numero} '
                    f'id={factura.pk}, total={factura.total_declarado}, '
                    f'moneda={factura.moneda}, estado={estado_final}'
                )
            )

        if not options['dry_run']:
            self.stdout.write(
                self.style.SUCCESS(
                    f'Listo. Creadas={creadas}, ya_existentes={existentes}, '
                    f'proveedor={proveedor.pk} ({proveedor}).'
                )
            )

    def _obtener_proveedor(self, proveedor_id):
        if proveedor_id is not None:
            proveedor = Proveedor.objects.filter(pk=proveedor_id).first()
            if proveedor is None:
                raise CommandError(f'No existe Proveedor id={proveedor_id}.')
            return proveedor

        proveedor = Proveedor.objects.filter(activo=True).order_by('pk').first()
        if proveedor is None:
            proveedor = Proveedor.objects.order_by('pk').first()
        if proveedor is None:
            raise CommandError(
                'No hay proveedores. Creá uno o pasá --proveedor-id.'
            )
        return proveedor

    def _crear_factura(self, *, embarque, proveedor, numero, precio, fecha):
        """Crea factura + ítem genérico; no infiere producto ni chasis."""
        observaciones = (
            f'Factura de prueba para embarque #{embarque.pk} '
            f'(ref={embarque.referencia_interna or "-"}, B/L={embarque.bl_numero or "-"}). '
            'No usar en producción.'
        )
        factura = FacturaComercial.objects.create(
            proveedor=proveedor,
            numero=numero,
            fecha=fecha if isinstance(fecha, date) else timezone.localdate(),
            moneda=Moneda.USD,
            incoterm=FacturaComercial.Incoterm.FOB,
            condicion_pago='CASH BASE',
            notify_party='TO ORDER',
            puerto_carga='',
            lc_numero='',
            total_declarado=precio,
            observaciones=observaciones,
            estado=FacturaComercial.Estado.BORRADOR,
        )
        FacturaItem.objects.create(
            factura=factura,
            vehiculo=None,
            repuesto=None,
            descripcion=f'Factura de prueba embarque #{embarque.pk}',
            cantidad=1,
            precio_unitario=precio,
            anio=None,
            chasis='',
            motor='',
            peso_kg=None,
            cbm=None,
        )
        # Reasegurar total declarado = suma de ítems para `validar_confirmada`.
        factura.total_declarado = factura.total_items
        factura.save(update_fields=['total_declarado'])
        return factura
