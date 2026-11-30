from django.contrib import admin

from . import models


class ItemInline(admin.TabularInline):
    model = models.ItemDocumento
    extra = 0


class EventoInline(admin.TabularInline):
    model = models.EventoDocumento
    extra = 0
    readonly_fields = ('tipo', 'estado', 'motivo', 'creado', 'protocolo', 'codigo_respuesta')
    can_delete = False


@admin.register(models.DocumentoElectronico)
class DocumentoElectronicoAdmin(admin.ModelAdmin):
    list_display = ('id', 'tipo_documento', 'numero_formateado', 'estado', 'ambiente', 'receptor_nombre', 'total_general', 'fecha_emision')
    list_filter = ('tipo_documento', 'estado', 'ambiente')
    search_fields = ('cdc', 'numero_formateado', 'receptor_nombre', 'receptor_ruc', 'receptor_documento')
    readonly_fields = ('cdc', 'numero', 'numero_formateado', 'estado', 'fecha_aprobacion', 'lote_sifen', 'codigo_respuesta', 'mensaje_respuesta', 'protocolo', 'fecha_respuesta', 'origen_respuesta')
    inlines = [ItemInline, EventoInline]


@admin.register(models.SecuenciaDocumentoTipo)
class SecuenciaDocumentoTipoAdmin(admin.ModelAdmin):
    list_display = ('punto', 'tipo_documento', 'rango_desde', 'rango_hasta', 'ultimo_numero', 'activo')
    list_filter = ('tipo_documento', 'activo')


@admin.register(models.InutilizacionNumeracion)
class InutilizacionNumeracionAdmin(admin.ModelAdmin):
    list_display = ('punto_expedicion', 'tipo_documento', 'numero_desde', 'numero_hasta', 'estado', 'fecha_consumo', 'fecha_limite')
    list_filter = ('tipo_documento', 'estado')


admin.site.register(models.DetalleVehiculo)
admin.site.register(models.DatosNotaCreditoDebito)
admin.site.register(models.DatosAutofactura)
admin.site.register(models.DatosRemision)
admin.site.register(models.VinculoAduanero)
