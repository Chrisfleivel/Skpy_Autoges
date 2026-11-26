"""
Crea agentes de transporte de prueba para las importaciones.

Idempotente: usa ``get_or_create`` por nombre, así se puede ejecutar varias
veces sin duplicar registros.
"""

import sys
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from configuraciones_maestras.models import AgenteTransporte


AGENTES_PRUEBA = [
    {
        'nombre': 'Ocean Link Korea Co.',
        'razon_social': 'Ocean Link Korea Co., Ltd.',
        'ruc': 'KR-BRN-1001',
        'contacto': 'Kim Park',
        'telefono': '+82-51-555-1001',
        'email': 'operaciones@oceanlink.kr',
        'direccion': 'Busan, Corea del Sur',
        'pais_operacion': 'KR',
        'registro_autoridad': 'IATA-KR-1001',
        'tipo_servicio': 'MARITIMO',
        'lugar_operacion': 'Puerto de Busan',
        'tipo_carga_especialidad': 'VEHICULOS',
        'contacto_emergencia': '+82-51-555-9111',
        'numero_poliza_seguro': 'POL-KR-2026-001',
        'estado': True,
    },
    {
        'nombre': 'Sky Cargo Seoul',
        'razon_social': 'Sky Cargo Seoul Co., Ltd.',
        'ruc': 'KR-BRN-2002',
        'contacto': 'Lee Min-ho',
        'telefono': '+82-2-555-2002',
        'email': 'cargo@skycargo.kr',
        'direccion': 'Seúl, Corea del Sur',
        'pais_operacion': 'KR',
        'registro_autoridad': 'IATA-KR-2002',
        'tipo_servicio': 'AEREO',
        'lugar_operacion': 'Aeropuerto Incheon',
        'tipo_carga_especialidad': 'REPUESTOS',
        'numero_poliza_seguro': 'POL-KR-2026-002',
        'estado': True,
    },
    {
        'nombre': 'Transportes del Sur S.A.',
        'razon_social': 'Transportes del Sur S.A.',
        'ruc': '80055511-0',
        'contacto': 'Carlos Duarte',
        'telefono': '0981-555-303',
        'email': 'contacto@transportsur.com.py',
        'direccion': 'Ciudad del Este, Paraguay',
        'pais_operacion': 'PY',
        'registro_autoridad': 'DINATRAN-PY-01',
        'tipo_servicio': 'TERRESTRE',
        'lugar_operacion': 'Frontera Ciudad del Este',
        'tipo_carga_especialidad': 'VEHICULOS',
        'placa_vehiculo': 'AB123CD',
        'cedula_verde': 'CV-PY-00123',
        'nombre_chofer': 'Juan Ramírez',
        'cedula_chofer': '1234567',
        'estado': True,
    },
    {
        'nombre': 'Cargo Multimodal Paraguay',
        'razon_social': 'Cargo Multimodal Paraguay S.R.L.',
        'ruc': '80077722-3',
        'contacto': 'María Torres',
        'telefono': '021-555-404',
        'email': 'operaciones@cargomultimodal.com.py',
        'direccion': 'Asunción, Paraguay',
        'pais_operacion': 'PY',
        'registro_autoridad': 'DINATRAN-PY-02',
        'tipo_servicio': 'MULTIMODAL',
        'lugar_operacion': 'Puerto de Asunción',
        'tipo_carga_especialidad': 'MIXTO',
        'estado': False,
    },
    {
        'nombre': 'Andes Global Freight',
        'razon_social': 'Andes Global Freight S.A.C.',
        'ruc': 'GL-AGF-2026',
        'contacto': 'Rosa Quispe',
        'telefono': '+51-1-555-505',
        'email': 'contacto@andesfreight.example',
        'direccion': 'Callao, Perú',
        'pais_operacion': 'OT',
        'registro_autoridad': 'FIATA-OT-005',
        'tipo_servicio': 'MARITIMO',
        'lugar_operacion': 'Puerto del Callao',
        'tipo_carga_especialidad': 'REPUESTOS',
        'estado': False,
    },
]


class Command(BaseCommand):
    help = 'Crea agentes de transporte de prueba para las importaciones.'

    def handle(self, *args, **options):
        # La consola de Windows usa cp1252, que no soporta '✓'/'ℹ'.
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')

        for datos in AGENTES_PRUEBA:
            agente, creado = AgenteTransporte.objects.get_or_create(
                nombre=datos['nombre'],
                defaults=datos,
            )
            if creado:
                self.stdout.write(self.style.SUCCESS(f'✓ Agente creado ({datos["pais_operacion"]}): {agente.nombre}'))
            else:
                self.stdout.write(self.style.WARNING(f'ℹ Agente ya existe ({datos["pais_operacion"]}): {agente.nombre}'))

        self.stdout.write(self.style.SUCCESS(f'Total de agentes: {AgenteTransporte.objects.count()}'))
