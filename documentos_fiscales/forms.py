from django import forms

from documentos_fiscales import choices as c
from documentos_fiscales.models import InutilizacionNumeracion


class InutilizacionForm(forms.ModelForm):
    class Meta:
        model = InutilizacionNumeracion
        fields = ['punto_expedicion', 'tipo_documento', 'numero_desde', 'numero_hasta', 'motivo', 'fecha_consumo']
        widgets = {
            'motivo': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
            'fecha_consumo': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'punto_expedicion': forms.Select(attrs={'class': 'form-select'}),
            'tipo_documento': forms.Select(attrs={'class': 'form-select'}),
            'numero_desde': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'numero_hasta': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
        }
