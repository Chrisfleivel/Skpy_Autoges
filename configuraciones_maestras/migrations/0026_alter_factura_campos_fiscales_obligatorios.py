"""
Los campos fiscales de la factura pasan a ser obligatorios.

La tabla `configuraciones_maestras_factura` estaba vacía, así que no hace
falta migración de datos: basta con reconstruir la tabla con las columnas
NOT NULL.
"""
import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('configuraciones_maestras', '0025_alter_factura_options_factura_establecimiento_and_more'),
    ]

    operations = [
        migrations.AlterField(
            model_name='factura',
            name='establecimiento',
            field=models.CharField(max_length=3, validators=[django.core.validators.RegexValidator(code='codigo_3_digitos', message='Debe tener exactamente 3 dígitos (ej. 001).', regex='^\\d{3}$')], verbose_name='Establecimiento'),
        ),
        migrations.AlterField(
            model_name='factura',
            name='punto',
            field=models.CharField(max_length=3, validators=[django.core.validators.RegexValidator(code='codigo_3_digitos', message='Debe tener exactamente 3 dígitos (ej. 001).', regex='^\\d{3}$')], verbose_name='Punto de Expedición'),
        ),
        migrations.AlterField(
            model_name='factura',
            name='punto_expedicion',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='facturas', to='configuraciones_maestras.puntoexpedicion', verbose_name='Punto de Expedición'),
        ),
        migrations.AlterField(
            model_name='factura',
            name='secuencia',
            field=models.PositiveIntegerField(verbose_name='Secuencial'),
        ),
        migrations.AlterField(
            model_name='factura',
            name='timbrado',
            field=models.CharField(max_length=3, validators=[django.core.validators.RegexValidator(code='codigo_3_digitos', message='Debe tener exactamente 3 dígitos (ej. 001).', regex='^\\d{3}$')], verbose_name='Timbrado'),
        ),
    ]
