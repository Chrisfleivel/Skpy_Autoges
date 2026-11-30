"""Inicializa la configuración fiscal mínima para SIFEN.

Idempotente: crea o actualiza timbrado/puntos/secuencias por tipo.
No depende de datos de desarrollo; puede ejecutarse en una instalación limpia
después de crear la Empresa y Sucursal.
"""
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from configuraciones_maestras.models import Empresa, Sucursal, PuntoExpedicion
from documentos_fiscales import choices as c
from documentos_fiscales.models import SecuenciaDocumentoTipo


TIPOS_CON_SECUENCIA_PROPIA = [
    c.TipoDocumento.AUTOFACTURA,
    c.TipoDocumento.NOTA_CREDITO,
    c.TipoDocumento.NOTA_DEBITO,
    c.TipoDocumento.NOTA_REMISION,
]


class Command(BaseCommand):
    help = 'Inicializa timbrado/puntos/secuencias fiscales (idempotente).'

    def add_arguments(self, parser):
        parser.add_argument('--timbrado', default='12345678', help='Timbrado (3 u 8 dígitos).')
        parser.add_argument('--establecimiento', default='001')
        parser.add_argument('--punto', default='001', help='Punto de expedición (3 dígitos).')
        parser.add_argument('--inicio-vigencia', default=None, help='YYYY-MM-DD. Por defecto hoy.')
        parser.add_argument('--fin-vigencia', default=None, help='YYYY-MM-DD. Vacío = sin fin.')
        parser.add_argument('--numero-inicial', type=int, default=1, help='Número inicial/secuencial inicial.')
        parser.add_argument('--sucursal', default=None, help='Nombre o ID de sucursal. Por defecto primera de empresa activa.')

    @transaction.atomic
    def handle(self, *args, **options):
        empresa = Empresa.get_empresa_activa()
        if not empresa:
            raise CommandError('No hay Empresa activa. Creá la empresa primero.')

        sucursal = self._resolver_sucursal(empresa, options['sucursal'])
        timbrado = str(options['timbrado']).strip()
        establecimiento = str(options['establecimiento']).strip().zfill(3)[-3:]
        punto_exp = str(options['punto']).strip().zfill(3)[-3:]
        inicio_vigencia = self._parse_fecha(options['inicio_vigencia']) or date.today()
        fin_vigencia = self._parse_fecha(options['fin_vigencia']) if options['fin_vigencia'] else None
        numero_inicial = int(options['numero_inicial'])
        if numero_inicial < 1:
            raise CommandError('El número inicial debe ser >= 1.')

        punto, creado = PuntoExpedicion.objects.get_or_create(
            empresa=empresa,
            timbrado=timbrado,
            establecimiento=establecimiento,
            punto_expedicion=punto_exp,
            defaults={
                'sucursal': sucursal,
                'nombre': f'Punto {establecimiento}-{punto_exp}',
                'inicio_vigencia': inicio_vigencia,
                'fin_vigencia': fin_vigencia,
                'secuencia_actual': max(0, numero_inicial - 1),
                'activo': True,
            },
        )
        if not creado:
            cambios = []
            if punto.sucursal_id != sucursal.id:
                punto.sucursal = sucursal; cambios.append('sucursal')
            if punto.inicio_vigencia != inicio_vigencia:
                punto.inicio_vigencia = inicio_vigencia; cambios.append('inicio_vigencia')
            if punto.fin_vigencia != fin_vigencia:
                punto.fin_vigencia = fin_vigencia; cambios.append('fin_vigencia')
            if punto.secuencia_actual < numero_inicial - 1:
                punto.secuencia_actual = numero_inicial - 1; cambios.append('secuencia_actual')
            if not punto.activo:
                punto.activo = True; cambios.append('activo')
            if cambios:
                punto.save(update_fields=cambios)
                self.stdout.write(self.style.WARNING(f'Punto actualizado: {punto} ({", ".join(cambios)})'))
            else:
                self.stdout.write(f'Punto ya configurado: {punto}')
        else:
            self.stdout.write(self.style.SUCCESS(f'Punto creado: {punto}'))

        for tipo in TIPOS_CON_SECUENCIA_PROPIA:
            seq, seq_creada = SecuenciaDocumentoTipo.objects.get_or_create(
                punto=punto,
                tipo_documento=tipo,
                defaults={
                    'rango_desde': 1,
                    'rango_hasta': 9_999_999,
                    'ultimo_numero': max(0, numero_inicial - 1),
                    'activo': True,
                },
            )
            if seq_creada:
                self.stdout.write(self.style.SUCCESS(f'  Secuencia creada: {seq.get_tipo_documento_display()}'))
            else:
                # No retroceder; solo asegurar activo y rango mínimo
                cambios = []
                if not seq.activo:
                    seq.activo = True; cambios.append('activo')
                if seq.rango_hasta > 9_999_999:
                    seq.rango_hasta = 9_999_999; cambios.append('rango_hasta')
                if seq.ultimo_numero < numero_inicial - 1:
                    seq.ultimo_numero = numero_inicial - 1; cambios.append('ultimo_numero')
                if cambios:
                    seq.save(update_fields=cambios)
                    self.stdout.write(self.style.WARNING(f'  Secuencia actualizada: {seq.get_tipo_documento_display()} ({", ".join(cambios)})'))
                else:
                    self.stdout.write(f'  Secuencia OK: {seq.get_tipo_documento_display()}')

        self.stdout.write(self.style.SUCCESS('Configuración fiscal inicializada.'))

    def _resolver_sucursal(self, empresa, valor):
        qs = Sucursal.objects.filter(empresa=empresa)
        if valor:
            if str(valor).isdigit():
                obj = qs.filter(pk=int(valor)).first()
            else:
                obj = qs.filter(nombre__iexact=valor).first()
            if not obj:
                raise CommandError(f'No se encontró sucursal "{valor}" para la empresa activa.')
            return obj
        obj = qs.order_by('id').first()
        if not obj:
            raise CommandError('La empresa activa no tiene sucursales. Creá una sucursal primero.')
        return obj

    def _parse_fecha(self, valor):
        if not valor:
            return None
        try:
            return date.fromisoformat(valor)
        except ValueError as exc:
            raise CommandError(f'Fecha inválida "{valor}": usar YYYY-MM-DD.') from exc
