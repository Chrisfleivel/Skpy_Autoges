from django.db import migrations, models


def limpiar_contrasenas_temporales(apps, schema_editor):
    """Borra contraseñas temporales guardadas en texto plano."""
    UsuarioPerfil = apps.get_model('seguridad_usuarios', 'UsuarioPerfil')
    UsuarioPerfil.objects.filter(Contrasena_temporal__isnull=False).update(
        Contrasena_temporal=None,
        debe_cambiar_contrasena=True,
        ultimo_cambio_contrasena=None,
    )


class Migration(migrations.Migration):

    dependencies = [
        ('seguridad_usuarios', '0012_roles_operativos_iniciales'),
    ]

    operations = [
        migrations.AddField(
            model_name='usuarioperfil',
            name='ultimo_cambio_contrasena',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Último cambio de contraseña'),
        ),
        migrations.RunPython(limpiar_contrasenas_temporales, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name='usuarioperfil',
            name='Contrasena_temporal',
        ),
    ]
