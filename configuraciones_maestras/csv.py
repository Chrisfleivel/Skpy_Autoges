"""
Utilidades para exportar reportes a CSV compatible con Excel configurado en español.

El estándar del proyecto es: BOM UTF-8, separador ``;`` y finales de línea CRLF.
Todas las exportaciones llevan una cabecera con empresa, fecha y documento.
"""

import csv

from django.http import HttpResponse
from django.utils import timezone

FORMATO_FECHA_CSV = '%d/%m/%Y'


def _nombre_empresa_activa():
    """Devuelve el nombre de la empresa activa o un respaldo para pruebas."""
    from .models import Empresa

    empresa = Empresa.get_empresa_activa()
    return empresa.nombre if empresa and empresa.nombre else 'No configurada'


def preparar_csv(nombre_archivo, titulo):
    """
    Crea una respuesta CSV compatible con Excel y devuelve ``(response, writer)``.

    Escribe el BOM, una cabecera de tres filas (empresa, fecha y documento) y
    una fila vacía antes de los datos. El writer usa ``;`` porque Excel en
    español separa columnas por punto y coma.
    """
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';', lineterminator='\r\n')
    writer.writerow(['Empresa', _nombre_empresa_activa()])
    writer.writerow(['Fecha', timezone.localdate().strftime(FORMATO_FECHA_CSV)])
    writer.writerow(['Documento', titulo])
    writer.writerow([])
    return response, writer
