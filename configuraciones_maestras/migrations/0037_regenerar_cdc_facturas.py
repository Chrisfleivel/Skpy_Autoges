"""
Regenera el CDC de las facturas emitidas con el formato viejo.

Hasta ahora ``Factura.cdc`` guardaba 14 dígitos aleatorios. El CDC del SIFEN
tiene 44 dígitos y se compone con datos que ya están en la factura (RUC del
emisor, establecimiento, punto, secuencial, fecha, código de seguridad y un
dígito verificador módulo 11), así que las facturas existentes se pueden
migrar sin pedir nada.

La migración es idempotente: si el CDC ya tiene 44 dígitos, no lo toca.
"""

import random

from django.db import migrations

CERO = '0'
PESOS_VERIFICADOR = (2, 3, 4, 5, 6, 7)


def _dv(cadena):
    """Dígito verificador módulo 11 del SIFEN."""
    suma = sum(int(ch) * PESOS_VERIFICADOR[i % 6]
               for i, ch in enumerate(reversed(cadena)))
    resto = suma % 11
    dv = 11 - resto
    return 0 if dv >= 10 else dv


def _ruc_y_dv(factura):
    """RUC (8 dígitos) y DV del emisor de la factura."""
    punto = factura.punto_expedicion
    empresa = getattr(punto, 'empresa', None) if punto else None
    ruc = ((getattr(empresa, 'ruc', '') or '')).strip()
    base, _, dv = ruc.partition('-')
    base = ''.join(ch for ch in base if ch.isdigit())
    dv = ''.join(ch for ch in dv if ch.isdigit())
    return base.zfill(8)[-8:], (dv or CERO)[0]


def _componer_cdc(factura, cod_seguridad):
    tipos = {
        'CONTADO': '01',
        'CREDITO': '01',
        'AFE': '04',
        'NOTA_CREDITO': '05',
    }
    tipo_doc = tipos.get(factura.tipo_factura, '01')
    ruc, dv_ruc = _ruc_y_dv(factura)
    fecha = factura.fecha_emision.strftime('%Y%m%d') if factura.fecha_emision else '19700101'
    base = ''.join((
        tipo_doc,
        ruc,
        dv_ruc,
        str(factura.establecimiento or '').zfill(3)[-3:],
        str(factura.punto or '').zfill(3)[-3:],
        str(factura.secuencia or 0).zfill(7)[-7:],
        '2',  # tipo de contribuyente: persona jurídica
        fecha,
        '1',  # tipo de emisión: normal
        str(cod_seguridad).zfill(9)[-9:],
    ))
    return base + str(_dv(base))


def regenerar_cdc(apps, schema_editor):
    Factura = apps.get_model('configuraciones_maestras', 'Factura')

    for factura in Factura.objects.select_related('punto_expedicion__empresa'):
        if factura.cdc and len(factura.cdc) == 44:
            continue

        cod_seguridad = factura.cod_seguridad or ''.join(
            str(random.randint(0, 9)) for _ in range(9)
        )
        factura.cod_seguridad = cod_seguridad
        factura.cdc = _componer_cdc(factura, cod_seguridad)
        factura.save(update_fields=['cdc', 'cod_seguridad'])


class Migration(migrations.Migration):

    dependencies = [
        ('configuraciones_maestras', '0036_empresa_actividades_economicas_and_more'),
    ]

    operations = [
        migrations.RunPython(regenerar_cdc, migrations.RunPython.noop),
    ]
