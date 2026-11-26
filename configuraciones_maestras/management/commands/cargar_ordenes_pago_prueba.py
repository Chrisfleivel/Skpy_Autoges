from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand

from configuraciones_maestras.models import Banco, Moneda, OrdenPagoExterior
from importaciones.models import Embarque


BANCOS_DE_PRUEBA = [
    {
        'codigo': 'ITAU-PY',
        'nombre': 'Banco Itaú Paraguay S.A.',
        'pais_codigo': 'PY',
        'direccion': 'Asunción, Paraguay',
        'swift': 'ITAUPYPX',
    },
    {
        'codigo': 'GNB-PY',
        'nombre': 'Banco GNB Paraguay S.A.',
        'pais_codigo': 'PY',
        'direccion': 'Asunción, Paraguay',
        'swift': 'GNBPYPA1',
    },
    {
        'codigo': 'KB-KR',
        'nombre': 'KB Kookmin Bank',
        'pais_codigo': 'KR',
        'direccion': 'Seúl, Corea del Sur',
        'swift': 'CZNBKRSE',
    },
]


class Command(BaseCommand):
    help = 'Carga órdenes de pago exterior de prueba sin duplicar registros existentes.'

    def handle(self, *args, **options):
        bancos = {}
        for datos in BANCOS_DE_PRUEBA:
            banco, _ = Banco.objects.get_or_create(
                codigo=datos['codigo'],
                defaults={
                    'nombre': datos['nombre'],
                    'pais_codigo': datos['pais_codigo'],
                    'direccion': datos['direccion'],
                    'swift': datos['swift'],
                    'activo': True,
                },
            )
            bancos[datos['codigo']] = banco

        usd, _ = Moneda.objects.get_or_create(
            codigo='USD', defaults={'nombre': 'Dólar Estadounidense'},
        )
        pyg, _ = Moneda.objects.get_or_create(
            codigo='PYG', defaults={'nombre': 'Guaraní Paraguayo'},
        )

        embarque = (
            Embarque.objects.exclude(estado=Embarque.Estado.CANCELADO)
            .order_by('pk')
            .first()
        )

        casos = [
            {
                'referencia_op': 'OP-PRUEBA-001',
                'fecha_operacion': date(2026, 11, 10),
                'hora_operacion': '10:30',
                'estado': OrdenPagoExterior.Estado.PENDIENTE,
                'moneda': usd,
                'beneficiario': 'Korean Auto Parts Co., Ltd.',
                'ordenante': 'SKPY AutoGest S.A.',
                'remitente_nombre': 'SKPY AutoGest S.A.',
                'tipo_documento_remitente': 'RUC',
                'numero_documento_remitente': '80012345-6',
                'remitente_direccion': 'Asunción, Paraguay',
                'remitente_telefono': '021-555-0101',
                'forma_pago': 'TRANSFERENCIA',
                'numero_cuenta': '001-123456-789',
                'banco_corresponsal': bancos['ITAU-PY'],
                'banco_beneficiario': bancos['KB-KR'],
                'pais_beneficiario': 'KR',
                'cuenta_beneficiaria': '1234567890123456',
                'motivo_transferencia': 'INVOICE 2026-001',
                'concepto': 'FONDOS PROPIOS',
                'referencia_op_banco': 'OP-BANCO-001',
                'numero_lote': 'LOTE-001',
                'usuario_banco': 'NVILLAMA',
                'firmante': 'NERY VILLAMAYOR',
                'importe_orden': Decimal('12500.00'),
                'comision_orden': Decimal('75.00'),
                'cotizacion': Decimal('7300.0000'),
                'embarque': embarque,
                'factura': None,
            },
            {
                'referencia_op': 'OP-PRUEBA-002',
                'fecha_operacion': date(2026, 11, 18),
                'estado': OrdenPagoExterior.Estado.APROBADA,
                'moneda': usd,
                'beneficiario': 'Hyundai Motor Company',
                'ordenante': 'SKPY AutoGest S.A.',
                'remitente_nombre': 'SKPY AutoGest S.A.',
                'tipo_documento_remitente': 'RUC',
                'numero_documento_remitente': '80012345-6',
                'forma_pago': 'TRANSFERENCIA',
                'numero_cuenta': '001-123456-789',
                'banco_corresponsal': bancos['GNB-PY'],
                'banco_beneficiario': bancos['KB-KR'],
                'pais_beneficiario': 'KR',
                'cuenta_beneficiaria': '9876543210987654',
                'motivo_transferencia': 'INVOICE 2026-014',
                'concepto': 'PAGO DE UNIDADES',
                'numero_lote': 'LOTE-002',
                'importe_orden': Decimal('9800.00'),
                'comision_orden': Decimal('60.00'),
                'cotizacion': Decimal('7300.0000'),
                'factura': None,
            },
            {
                'referencia_op': 'OP-PRUEBA-003',
                'fecha_operacion': date(2026, 11, 24),
                'estado': OrdenPagoExterior.Estado.BORRADOR,
                'moneda': pyg,
                'beneficiario': 'Proveedor Local S.A.',
                'ordenante': 'SKPY AutoGest S.A.',
                'remitente_nombre': 'SKPY AutoGest S.A.',
                'tipo_documento_remitente': 'RUC',
                'numero_documento_remitente': '80012345-6',
                'forma_pago': 'DBCUENTA',
                'numero_cuenta': '001-123456-789',
                'banco_corresponsal': bancos['ITAU-PY'],
                'banco_beneficiario': bancos['GNB-PY'],
                'pais_beneficiario': 'PY',
                'cuenta_beneficiaria': '001-987654-321',
                'motivo_transferencia': 'GASTOS OPERATIVOS',
                'concepto': 'FONDOS PROPIOS',
                'importe_orden': Decimal('8500000.00'),
                'comision_orden': Decimal('45000.00'),
                'cotizacion': Decimal('1.0000'),
                'factura': None,
            },
        ]

        creadas = 0
        actualizadas = 0
        for caso in casos:
            referencia = caso.pop('referencia_op')
            caso.pop('referencia_op_banco', None)
            orden, creada = OrdenPagoExterior.objects.get_or_create(
                referencia_op=referencia,
                defaults=caso,
            )
            if creada:
                creadas += 1
                self.stdout.write(self.style.SUCCESS(
                    f'Orden creada: {referencia} · {orden.beneficiario}'
                ))
            else:
                for campo, valor in caso.items():
                    setattr(orden, campo, valor)
                orden.save()
                actualizadas += 1
                self.stdout.write(f'Orden actualizada: {referencia} · {orden.beneficiario}')

        self.stdout.write(self.style.SUCCESS(
            f'Carga completada: {creadas} órdenes creadas y {actualizadas} actualizadas.'
        ))
