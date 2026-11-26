from datetime import timedelta
import sys

from django.core.management.base import BaseCommand
from django.utils import timezone

from configuraciones_maestras.models import Despachante
from importaciones.models import Importacion


class Command(BaseCommand):
    help = 'Crea despachantes de prueba para las importaciones y los asigna a las importaciones sin despachante.'

    def handle(self, *args, **options):
        # La consola de Windows usa cp1252, que no soporta '✓'/'ℹ'.
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        hoy = timezone.now().date()

        despachante_py, created_py = Despachante.objects.get_or_create(
            nombre_razon_social='Despachante Test Paraguay',
            defaults={
                'pais_codigo': 'PY',
                'ruc_o_brn': '8001234567-1',
                'tipo_representacion': 'CUSTOMS_BROKER',
                'sistema_gestion': 'VUI_SOFIA',
                'fecha_vencimiento_mandato': hoy + timedelta(days=365),
                'contacto_email': 'despachante.py@test.local',
                'es_activo': True,
            },
        )

        if created_py:
            self.stdout.write(self.style.SUCCESS(f'✓ Despachante creado (Paraguay): {despachante_py.nombre_razon_social}'))
        else:
            self.stdout.write(self.style.WARNING(f'ℹ Despachante ya existe (Paraguay): {despachante_py.nombre_razon_social}'))

        despachante_kr, created_kr = Despachante.objects.get_or_create(
            nombre_razon_social='Despachante Test Corea',
            defaults={
                'pais_codigo': 'KR',
                'ruc_o_brn': 'KR-123456789',
                'tipo_representacion': 'IOR',
                'sistema_gestion': 'UNI_PASS',
                'fecha_vencimiento_mandato': hoy + timedelta(days=180),
                'contacto_email': 'despachante.kr@test.local',
                'es_activo': True,
            },
        )

        if created_kr:
            self.stdout.write(self.style.SUCCESS(f'✓ Despachante creado (Corea): {despachante_kr.nombre_razon_social}'))
        else:
            self.stdout.write(self.style.WARNING(f'ℹ Despachante ya existe (Corea): {despachante_kr.nombre_razon_social}'))

        # Despachantes adicionales de prueba (idempotente).
        despachantes_extra = [
            {
                'nombre': 'Aduanas del Sur S.R.L.',
                'pais_codigo': 'PY',
                'ruc_o_brn': '80098765-4',
                'tipo_representacion': 'CUSTOMS_BROKER',
                'sistema_gestion': 'VUI_SOFIA',
                'fecha_vencimiento_mandato': hoy + timedelta(days=200),
                'contacto_email': 'aduanas.sur@test.local',
                'es_activo': True,
            },
            {
                'nombre': 'Servicios Aduaneros Este',
                'pais_codigo': 'PY',
                'ruc_o_brn': '80111222-3',
                'tipo_representacion': 'CUSTOMS_BROKER',
                'sistema_gestion': 'VUI_SOFIA',
                'fecha_vencimiento_mandato': hoy - timedelta(days=30),
                'contacto_email': 'aduanas.este@test.local',
                'es_activo': False,
            },
            {
                'nombre': 'Global Logistics Ltd.',
                'pais_codigo': 'OT',
                'ruc_o_brn': 'GL-2024-001',
                'tipo_representacion': 'IOR',
                'sistema_gestion': 'OTRO',
                'fecha_vencimiento_mandato': hoy + timedelta(days=90),
                'contacto_email': 'contacto@globallogistics.test.local',
                'es_activo': False,
            },
        ]
        for datos in despachantes_extra:
            defaults = {clave: valor for clave, valor in datos.items() if clave != 'nombre'}
            despachante, creado = Despachante.objects.get_or_create(
                nombre_razon_social=datos['nombre'],
                defaults=defaults,
            )
            if creado:
                self.stdout.write(self.style.SUCCESS(f'✓ Despachante creado ({datos["pais_codigo"]}): {despachante.nombre_razon_social}'))
            else:
                self.stdout.write(self.style.WARNING(f'ℹ Despachante ya existe ({datos["pais_codigo"]}): {despachante.nombre_razon_social}'))

        importaciones = Importacion.objects.filter(despachante__isnull=True)
        actualizadas = 0

        for importacion in importaciones:
            importacion.despachante = despachante_py
            importacion.save(update_fields=['despachante'])
            actualizadas += 1

        if actualizadas > 0:
            self.stdout.write(self.style.SUCCESS(f'✓ Importaciones actualizadas con despachante: {actualizadas}'))
        else:
            self.stdout.write(self.style.WARNING('ℹ No hay importaciones sin despachante para actualizar'))

        self.stdout.write(self.style.SUCCESS('\n' + '=' * 60))
        self.stdout.write(self.style.SUCCESS('Despachantes disponibles:'))
        for despachante in Despachante.objects.all():
            self.stdout.write(f'  • {despachante.nombre_razon_social} ({despachante.get_pais_codigo_display()})')
        self.stdout.write(self.style.SUCCESS('=' * 60))
