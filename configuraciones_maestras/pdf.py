"""
Utilidades para exportar reportes a PDF: renderiza una plantilla a HTML
y la convierte a PDF con ``pisa`` (el mismo patrón de
``reporte_comparativo_pdf`` y ``reporte_empleados_pdf``).
"""

from io import BytesIO

from django.http import HttpResponse
from django.template.loader import render_to_string
from xhtml2pdf import pisa


def generar_pdf_desde_html(html, nombre_archivo):
    """
    Genera el PDF a partir del string ``html`` y lo devuelve como
    ``HttpResponse`` con ``Content-Disposition: attachment``.
    Devuelve ``None`` si pisa reporta error.
    """
    pdf_buffer = BytesIO()
    pdf_status = pisa.CreatePDF(BytesIO(html.encode('UTF-8')), pdf_buffer)
    if pdf_status.err:
        return None
    response = HttpResponse(pdf_buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'
    return response


def exportar_reporte_a_pdf(request, plantilla_pdf, context, nombre_archivo):
    """Renderiza ``plantilla_pdf`` con ``context`` y devuelve el PDF."""
    html = render_to_string(plantilla_pdf, context)
    return generar_pdf_desde_html(html, nombre_archivo)
