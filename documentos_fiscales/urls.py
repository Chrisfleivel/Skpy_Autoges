from django.urls import path

from . import views

app_name = 'documentos_fiscales'

urlpatterns = [
    path('', views.lista_dte, name='lista_dte'),
    path('pendientes/', views.lista_dte_pendientes, name='lista_dte_pendientes'),
    path('rechazados/', views.lista_dte_rechazados, name='lista_dte_rechazados'),
    path('eventos/', views.lista_eventos, name='lista_eventos'),
    path('inutilizaciones/', views.lista_inutilizaciones, name='lista_inutilizaciones'),
    path('inutilizaciones/nueva/', views.crear_inutilizacion, name='crear_inutilizacion'),
    path('<int:pk>/', views.detalle_dte, name='detalle_dte'),
    path('<int:pk>/xml/', views.descargar_xml_dte, name='descargar_xml_dte'),
    path('<int:pk>/respuesta-manual/', views.registrar_respuesta_manual, name='registrar_respuesta_manual'),
    path('<int:pk>/cancelar/', views.solicitar_cancelacion_dte, name='solicitar_cancelacion_dte'),
    path('<int:pk>/inutilizar/', views.inutilizar_dte, name='inutilizar_dte'),
    path('<int:pk>/generar-xml/', views.generar_xml_dte_view, name='generar_xml_dte'),
    path('<int:pk>/firmar/', views.firmar_dte_view, name='firmar_dte'),
    path('<int:pk>/enviar/', views.enviar_dte_view, name='enviar_dte'),
    path('<int:pk>/consultar/', views.consultar_dte_view, name='consultar_dte'),
    path('<int:pk>/emitir-nota-credito/', views.emitir_nota_credito_view, name='emitir_nota_credito'),
    path('<int:pk>/emitir-nota-debito/', views.emitir_nota_debito_view, name='emitir_nota_debito'),
    path('emitir/autofactura/', views.emitir_autofactura_view, name='emitir_autofactura'),
    path('emitir/nota-remision/', views.emitir_nota_remision_view, name='emitir_nota_remision'),
    path('exportar/csv/', views.exportar_dte_csv, name='exportar_dte_csv'),
    path('exportar/pdf/', views.exportar_dte_pdf, name='exportar_dte_pdf'),
    path('accion-lote/', views.accion_lote_dte, name='accion_lote_dte'),
    path('eventos/<int:pk>/respuesta-manual/', views.registrar_respuesta_evento_manual, name='registrar_respuesta_evento_manual'),
    path('inutilizaciones/<int:pk>/respuesta-manual/', views.registrar_respuesta_inutilizacion_manual, name='registrar_respuesta_inutilizacion_manual'),
    path('vehiculo/<int:vehiculo_id>/expediente/', views.expediente_vehiculo, name='expediente_vehiculo'),
]
