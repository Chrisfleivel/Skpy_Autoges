# Migración de datos: crea el taller "General" y asocia los mantenimientos históricos.

from django.db import migrations


def crear_taller_general(apps, schema_editor):
    Taller = apps.get_model('inventario', 'Taller')
    MantenimientoVehiculo = apps.get_model('inventario', 'MantenimientoVehiculo')

    general, creado = Taller.objects.get_or_create(
        sucursal=None,
        nombre='General',
        defaults={'activo': True},
    )
    MantenimientoVehiculo.objects.filter(taller__isnull=True).update(taller=general)


def deshacer(apps, schema_editor):
    Taller = apps.get_model('inventario', 'Taller')
    general = Taller.objects.filter(nombre='General', sucursal__isnull=True).first()
    if general:
        MantenimientoVehiculo = apps.get_model('inventario', 'MantenimientoVehiculo')
        MantenimientoVehiculo.objects.filter(taller=general).update(taller=None)
        general.delete()


class Migration(migrations.Migration):

    dependencies = [
        ('inventario', '0047_taller_mantenimientovehiculo_taller_and_more'),
    ]

    operations = [
        migrations.RunPython(crear_taller_general, deshacer),
    ]
