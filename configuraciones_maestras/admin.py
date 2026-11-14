# configuraciones_maestras/admin.py

from django.contrib import admin
from .models import ConfiguracionApariencia, Proveedor, AgenteTransporte, DespachanteAduana, TasaCambio, Departamento, Cargo, Moneda, Empresa, Sucursal, PuntoExpedicion

admin.site.register(ConfiguracionApariencia)
admin.site.register(Proveedor)
admin.site.register(AgenteTransporte)
admin.site.register(DespachanteAduana)
admin.site.register(TasaCambio)
admin.site.register(Departamento)
admin.site.register(Cargo)
admin.site.register(Moneda)
admin.site.register(Empresa)
admin.site.register(Sucursal)


@admin.register(PuntoExpedicion)
class PuntoExpedicionAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'empresa', 'sucursal', 'prefijo', 'proximo_numero', 'activo')
    list_filter = ('activo', 'empresa', 'sucursal')
    search_fields = ('nombre', 'timbrado', 'establecimiento', 'punto_expedicion')
    list_editable = ('activo',)
    ordering = ('empresa__nombre', 'nombre')
