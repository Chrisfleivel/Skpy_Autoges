from django.core.management.base import BaseCommand

from configuraciones_maestras.models import Banco


BANCOS_DE_PRUEBA = [
    {
        'codigo': 'ITAU-PY',
        'nombre': 'Banco Itaú Paraguay S.A.',
        'pais_codigo': 'PY',
        'direccion': 'Asunción, Paraguay',
        'swift': 'ITAUPYPX',
    },
    {
        'codigo': 'BSUD-PY',
        'nombre': 'Banco Sudameris S.A.',
        'pais_codigo': 'PY',
        'direccion': 'Asunción, Paraguay',
        'swift': 'BESYPYPX',
    },
    {
        'codigo': 'GNB-PY',
        'nombre': 'Banco GNB Paraguay S.A.',
        'pais_codigo': 'PY',
        'direccion': 'Asunción, Paraguay',
        'swift': 'GNBPYPA1',
    },
    {
        'codigo': 'ATLAS-PY',
        'nombre': 'Banco Atlas S.A.',
        'pais_codigo': 'PY',
        'direccion': 'Asunción, Paraguay',
        'swift': 'ATLASPY1',
    },
    {
        'codigo': 'CONT-PY',
        'nombre': 'Banco Continental S.A.E.C.A.',
        'pais_codigo': 'PY',
        'direccion': 'Asunción, Paraguay',
        'swift': 'BNITPYPA',
    },
]


class Command(BaseCommand):
    help = 'Carga bancos paraguayos de prueba sin duplicar registros existentes.'

    def handle(self, *args, **options):
        creados = 0
        actualizados = 0

        for datos in BANCOS_DE_PRUEBA:
            banco, creado = Banco.objects.update_or_create(
                codigo=datos['codigo'],
                defaults={
                    'nombre': datos['nombre'],
                    'pais_codigo': datos['pais_codigo'],
                    'direccion': datos['direccion'],
                    'swift': datos['swift'],
                    'activo': True,
                },
            )
            if creado:
                creados += 1
                self.stdout.write(self.style.SUCCESS(f'Banco creado: {banco.nombre}'))
            else:
                actualizados += 1
                self.stdout.write(f'Banco actualizado: {banco.nombre}')

        self.stdout.write(self.style.SUCCESS(
            f'Carga completada: {creados} bancos creados y {actualizados} actualizados.'
        ))
