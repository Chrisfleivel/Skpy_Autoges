# configuraciones_maestras/forms.py

from django import forms
from django.core.exceptions import ValidationError
import re

from core.models import Moneda as MonedaFacade, TasaCambio as TasaCambioFacade
from .models import Proveedor, ContactoProveedor, AgenteTransporte, DespachanteAduana, Despachante, TasaCambio, Departamento, Cargo, Moneda, Empresa, Banco, OrdenPagoExterior, PuntoExpedicion, Sucursal
from cobranzas.models import Caja as CajaOperativa, AperturaCaja as AperturaCajaOperativa, CierreCaja as CierreCajaOperativa


class CajaForm(forms.ModelForm):
    """Formulario del maestro de cajas operativas de una sucursal.

    La sucursal no se edita acá: se fija desde la URL al guardar.
    El estado, saldos y empleados los maneja la operación de cobranzas.
    """

    class Meta:
        model = CajaOperativa
        fields = ['nombre', 'tipo', 'observaciones']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. Caja 1'}),
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'observaciones': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Observaciones de la caja'}),
        }

    def __init__(self, *args, sucursal=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.sucursal = sucursal

    def clean_nombre(self):
        nombre = self.cleaned_data.get('nombre', '').strip()
        if self.sucursal:
            qs = CajaOperativa.objects.filter(sucursal=self.sucursal, nombre__iexact=nombre)
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise ValidationError('Ya existe una caja con ese nombre en la sucursal.')
        return nombre


class AperturaCajaOperativaForm(forms.ModelForm):
    """Apertura de una caja operativa de una sucursal desde el maestro de Cajas."""

    class Meta:
        model = AperturaCajaOperativa
        fields = ['monto_inicial', 'observaciones']
        widgets = {
            'monto_inicial': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0', 'placeholder': 'Ej. 500000'}),
            'observaciones': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Observaciones de la apertura'}),
        }


class CierreCajaOperativaForm(forms.ModelForm):
    """Cierre con arqueo de una caja operativa desde el maestro de Cajas."""

    class Meta:
        model = CierreCajaOperativa
        fields = ['monto_real', 'observaciones']
        widgets = {
            'monto_real': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0', 'placeholder': 'Monto contado en caja'}),
            'observaciones': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Observaciones del cierre'}),
        }


class SucursalForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        empresa_activa = Empresa.get_empresa_activa()
        if empresa_activa is None:
            self.fields['empresa'].queryset = Empresa.objects.none()
            self.fields['empresa'].widget = forms.HiddenInput()
        else:
            self.fields['empresa'].queryset = Empresa.objects.filter(pk=empresa_activa.pk)
            self.fields['empresa'].initial = empresa_activa.pk
            self.fields['empresa'].widget = forms.HiddenInput()

    class Meta:
        model = Sucursal
        fields = ['empresa', 'nombre', 'direccion', 'telefono', 'email', 'activa']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nombre de la sucursal'}),
            'direccion': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Dirección de la sucursal'}),
            'telefono': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Teléfono de la sucursal'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Correo electrónico'}),
            'activa': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class PuntoExpedicionForm(forms.ModelForm):
    """Formulario del punto de expedición (timbrado, establecimiento y punto).

    La empresa no se pide: siempre es la empresa activa, y la fija la vista.
    """

    class Meta:
        model = PuntoExpedicion
        fields = [
            'sucursal', 'nombre',
            'timbrado', 'inicio_vigencia', 'establecimiento', 'punto_expedicion',
            'secuencia_inicial', 'longitud_secuencial', 'activo',
        ]
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej: Punto Matriz'}),
            'timbrado': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '001 o 16012519', 'maxlength': 8}),
            'inicio_vigencia': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'establecimiento': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '001', 'maxlength': 3}),
            'punto_expedicion': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '001', 'maxlength': 3}),
            'secuencia_inicial': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'longitud_secuencial': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 20}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        empresa_activa = Empresa.get_empresa_activa()
        if empresa_activa is None:
            self.fields['sucursal'].queryset = Sucursal.objects.none()
        else:
            self.fields['sucursal'].queryset = Sucursal.objects.filter(
                empresa=empresa_activa, activa=True
            ).order_by('nombre')
        self.fields['sucursal'].required = False


class EmpresaForm(forms.ModelForm):
    """Datos de empresa + correo saliente. La contraseña SMTP se cifra al guardar."""

    email_smtp_password = forms.CharField(
        label='Contraseña de aplicación / contraseña SMTP',
        required=False,
        strip=True,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'autocomplete': 'new-password'}, render_value=False),
        help_text='Déjalo vacío para conservar la contraseña guardada. No se muestra ni se guarda en claro.',
    )

    class Meta:
        model = Empresa
        fields = [
            'nombre', 'direccion', 'telefono', 'email', 'ruc', 'logo', 'sucursales', 'actividades_economicas',
            'email_smtp_activo', 'email_smtp_host', 'email_smtp_port', 'email_smtp_use_tls', 'email_smtp_use_ssl',
            'email_smtp_user', 'email_redirect_to',
        ]
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nombre de la empresa'}),
            'direccion': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Dirección fiscal o principal'}),
            'telefono': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Teléfono principal'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Correo electrónico'}),
            'ruc': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. 80012345-6'}),
            'logo': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'sucursales': forms.SelectMultiple(attrs={'class': 'form-control', 'size': 6}),
            'actividades_economicas': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Una actividad económica por línea, como figura en el RUC.',
            }),
            'email_smtp_host': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'smtp.gmail.com'}),
            'email_smtp_port': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 65535}),
            'email_smtp_user': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Usuario SMTP; si vacío usa EMAIL_HOST_USER'}),
            'email_redirect_to': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Opcional para pruebas'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Correo saliente opcional: no romper formularios de empresa existentes.
        self.fields['email_smtp_port'].required = False
        self.fields['email_smtp_port'].empty_value = None
        self.fields['email_smtp_host'].required = False
        self.fields['email_smtp_user'].required = False
        self.fields['email_redirect_to'].required = False

    def clean(self):
        cleaned = super().clean()
        use_tls = cleaned.get('email_smtp_use_tls')
        use_ssl = cleaned.get('email_smtp_use_ssl')
        if use_tls and use_ssl:
            raise forms.ValidationError('TLS y SSL son mutuamente excluyentes; elegí solo uno.')
        return cleaned

    def save(self, commit=True):
        empresa = super().save(commit=False)

        if empresa.email_smtp_port in (None, ''):
            empresa.email_smtp_port = 587

        app_password = (self.cleaned_data.get('email_smtp_password') or '').strip()
        if app_password:
            empresa.set_email_smtp_password(app_password)

        if commit:
            empresa.save()
            self.save_m2m()
        return empresa


class ProveedorForm(forms.ModelForm):
    class Meta:
        model = Proveedor
        fields = [
            'tipo_persona',
            'razon_social',
            'nombre',
            'apellidos',
            'documento_identidad',
            'ruc',
            'pais',
            'tax_id',
            'direccion',
            'telefono',
            'email',
            'contacto',
            'banco',
            'cuenta_bancaria',
            'swift',
            'estado',
            'activo',
        ]
        widgets = {
            'tipo_persona': forms.Select(attrs={'class': 'form-select'}),
            'razon_social': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. Hyundai Motor Company'}),
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. Juan'}),
            'apellidos': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. Pérez'}),
            'documento_identidad': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Cédula o pasaporte'}),
            'ruc': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. 80012345-6'}),
            'pais': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. Corea del Sur'}),
            'tax_id': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'ID fiscal del exterior'}),
            'direccion': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Dirección en Corea del Sur o Paraguay'}),
            'telefono': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. +595981234567'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Ej. contacto@proveedor.com'}),
            'contacto': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Contacto principal'}),
            'banco': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. Banco Nacional'}),
            'cuenta_bancaria': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nº de cuenta / IBAN'}),
            'swift': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. ABCDUS33'}),
            'estado': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        tipo_persona = cleaned_data.get('tipo_persona')
        nombre = cleaned_data.get('nombre')
        razon_social = cleaned_data.get('razon_social')
        documento_identidad = cleaned_data.get('documento_identidad')
        ruc = cleaned_data.get('ruc')

        if tipo_persona == 'FISICA':
            if not nombre:
                self.add_error('nombre', 'El nombre es obligatorio para persona física.')
            if not documento_identidad:
                self.add_error('documento_identidad', 'El documento de identidad es obligatorio para persona física.')
            cleaned_data['razon_social'] = None
        elif tipo_persona == 'JURIDICA':
            if not razon_social:
                self.add_error('razon_social', 'La razón social es obligatoria para persona jurídica.')
            if not ruc:
                self.add_error('ruc', 'El RUC es obligatorio para persona jurídica.')
            cleaned_data['nombre'] = None
            cleaned_data['apellidos'] = None

        if ruc:
            digits = re.sub(r'\D', '', ruc)
            if len(digits) not in (10, 11, 13):
                self.add_error('ruc', 'El RUC debe contener entre 10 y 13 dígitos numéricos.')
            cleaned_data['ruc'] = digits

        banco = (cleaned_data.get('banco') or '').strip()
        if (cleaned_data.get('cuenta_bancaria') or cleaned_data.get('swift')) and not banco:
            self.add_error('banco', 'Indique el banco si carga cuenta bancaria o SWIFT.')

        return cleaned_data

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name not in self.Meta.widgets:
                if isinstance(field.widget, forms.CheckboxInput):
                    continue
                field.widget.attrs.update({'class': 'form-control'})

class ContactoProveedorForm(forms.ModelForm):
    class Meta:
        model = ContactoProveedor
        fields = ['tipo_persona', 'nombre', 'apellidos', 'cargo', 'telefono', 'email']
        widgets = {
            'tipo_persona': forms.Select(attrs={'class': 'form-select'}),
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nombre del contacto'}),
            'apellidos': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Apellidos del contacto'}),
            'cargo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Cargo'}),
            'telefono': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Teléfono'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Email'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if not isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': field.widget.attrs.get('class', '') + ' form-control'})

class AgenteTransporteForm(forms.ModelForm):
    class Meta:
        model = AgenteTransporte
        fields = [
            'tipo_persona',
            'razon_social',
            'nombre',
            'apellidos',
            'documento_identidad',
            'ruc',
            'contacto',
            'telefono',
            'email',
            'direccion',
            'pais_operacion',
            'registro_autoridad',
            'tipo_servicio',
            'lugar_operacion',
            'tipo_carga_especialidad',
            'contacto_emergencia',
            'numero_poliza_seguro',
            'placa_vehiculo',
            'cedula_verde',
            'nombre_chofer',
            'cedula_chofer',
            'estado',
        ]
        widgets = {
            'tipo_persona': forms.Select(attrs={'class': 'form-select'}),
            'razon_social': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. Busan Freight Co.'}),
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. Juan'}),
            'apellidos': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. Pérez'}),
            'documento_identidad': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Pasaporte o documento'}),
            'ruc': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'BRN en Corea o RUC en Paraguay'}),
            'contacto': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Persona de Contacto'}),
            'telefono': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. +595981234567'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Ej. contacto@agencia.com'}),
            'direccion': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Dirección de operación'}),
            'pais_operacion': forms.Select(attrs={'class': 'form-control'}),
            'registro_autoridad': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. FIATA12345 o DINATRAN56789'}),
            'tipo_servicio': forms.Select(attrs={'class': 'form-control'}),
            'lugar_operacion': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. Busan (BSN) / Incheon (ICN)'}),
            'tipo_carga_especialidad': forms.Select(attrs={'class': 'form-control'}),
            'contacto_emergencia': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Contacto de Emergencia'}),
            'numero_poliza_seguro': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Número de Póliza de Seguro'}),
            'placa_vehiculo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Chapa del camión / cigüeña'}),
            'cedula_verde': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Cédula verde del vehículo'}),
            'nombre_chofer': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nombre del chofer'}),
            'cedula_chofer': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Cédula de Identidad del chofer'}),
            'estado': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

class DespachanteAduanaForm(forms.ModelForm):
    class Meta:
        model = DespachanteAduana
        fields = ['nombre', 'apellidos', 'razon_social', 'contacto', 'telefono', 'email', 'registro']

class DespachanteForm(forms.ModelForm):
    class Meta:
        model = Despachante
        fields = [
            'nombre_razon_social',
            'pais_codigo',
            'ruc_o_brn',
            'tipo_representacion',
            'sistema_gestion',
            'fecha_vencimiento_mandato',
            'contacto_email',
            'es_activo',
        ]
        widgets = {
            'nombre_razon_social': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. Despachante XYZ S.A.'}),
            'pais_codigo': forms.Select(attrs={'class': 'form-control'}),
            'ruc_o_brn': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. 80012345-6 o BRN'}),
            'tipo_representacion': forms.Select(attrs={'class': 'form-control'}),
            'sistema_gestion': forms.Select(attrs={'class': 'form-control'}),
            'fecha_vencimiento_mandato': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'contacto_email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Ej. contacto@despachante.com'}),
            'es_activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name not in ('es_activo',):
                if not isinstance(field.widget, (forms.Select, forms.DateInput)):
                    field.widget.attrs.update({'class': field.widget.attrs.get('class', '') + ' form-control'})

class TasaCambioForm(forms.ModelForm):
    class Meta:
        model = TasaCambio
        fields = ['moneda_origen', 'moneda_destino', 'valor', 'fecha']
        widgets = {
            'moneda_origen': forms.Select(attrs={'class': 'form-control'}),
            'moneda_destino': forms.Select(attrs={'class': 'form-control'}),
            'valor': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Ej. 6850.50', 'step': '0.0001'}),
            'fecha': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        MonedaFacade.ensure_defaults()
        moneda_choices = [(codigo, nombre) for codigo, nombre in MonedaFacade.get_choices()]
        self.fields['moneda_origen'].choices = [('', 'Seleccione moneda')] + moneda_choices
        self.fields['moneda_destino'].choices = [('', 'Seleccione moneda')] + moneda_choices


class BancoForm(forms.ModelForm):
    class Meta:
        model = Banco
        fields = ['codigo', 'nombre', 'pais_codigo', 'direccion', 'swift', 'activo']
        widgets = {
            'codigo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. BCBP'}),
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nombre del banco'}),
            'pais_codigo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'PY, KR, US'}),
            'direccion': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Dirección'}),
            'swift': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'SWIFT/BIC'}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class OrdenPagoExteriorForm(forms.ModelForm):
    class Meta:
        model = OrdenPagoExterior
        fields = [
            'tipo_documento_remitente',
            'numero_documento_remitente',
            'remitente_nombre',
            'remitente_direccion',
            'remitente_telefono',
            'forma_pago',
            'numero_cuenta',
            'moneda',
            'importe_orden',
            'comision_orden',
            'referencia_op',
            'numero_lote',
            'fecha_operacion',
            'hora_operacion',
            'usuario_banco',
            'firmante',
            'banco_corresponsal',
            'ordenante',
            'banco_beneficiario',
            'pais_beneficiario',
            'cuenta_beneficiaria',
            'beneficiario',
            'motivo_transferencia',
            'concepto',
            'cotizacion',
            'factura',
            'embarque',
            'archivo',
            'estado',
            'observaciones',
        ]
        widgets = {
            'tipo_documento_remitente': forms.Select(attrs={'class': 'form-select'}),
            'numero_documento_remitente': forms.TextInput(attrs={'class': 'form-control'}),
            'remitente_nombre': forms.TextInput(attrs={'class': 'form-control'}),
            'remitente_direccion': forms.TextInput(attrs={'class': 'form-control'}),
            'remitente_telefono': forms.TextInput(attrs={'class': 'form-control'}),
            'forma_pago': forms.Select(attrs={'class': 'form-select'}),
            'numero_cuenta': forms.TextInput(attrs={'class': 'form-control'}),
            'moneda': forms.Select(attrs={'class': 'form-select'}),
            'importe_orden': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'comision_orden': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'referencia_op': forms.TextInput(attrs={'class': 'form-control'}),
            'numero_lote': forms.TextInput(attrs={'class': 'form-control'}),
            'fecha_operacion': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'hora_operacion': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
            'usuario_banco': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej.: NVILLAMA'}),
            'firmante': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej.: NERY VILLAMAYOR'}),
            'banco_corresponsal': forms.Select(attrs={'class': 'form-select'}),
            'ordenante': forms.TextInput(attrs={'class': 'form-control'}),
            'banco_beneficiario': forms.Select(attrs={'class': 'form-select'}),
            'pais_beneficiario': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'PY, KR, US'}),
            'cuenta_beneficiaria': forms.TextInput(attrs={'class': 'form-control'}),
            'beneficiario': forms.TextInput(attrs={'class': 'form-control'}),
            'motivo_transferencia': forms.TextInput(attrs={'class': 'form-control'}),
            'concepto': forms.TextInput(attrs={'class': 'form-control'}),
            'cotizacion': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.0001'}),
            'factura': forms.Select(attrs={'class': 'form-select'}),
            'embarque': forms.Select(attrs={'class': 'form-select'}),
            'archivo': forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'estado': forms.Select(attrs={'class': 'form-select'}),
            'observaciones': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        Moneda.ensure_defaults()
        # La moneda es una FK, pero el documento maneja el código (USD, PYG...).
        # `to_field_name` hace que el formulario envíe y valide el código.
        self.fields['moneda'].to_field_name = 'codigo'
        self.fields['moneda'].queryset = Moneda.objects.order_by('codigo')
        self.fields['moneda'].label_from_instance = lambda obj: f'{obj.codigo} - {obj.nombre}'
        self.fields['moneda'].empty_label = 'Seleccione moneda'
        for field in self.fields.values():
            if not isinstance(field.widget, forms.Select):
                field.widget.attrs.update({'class': 'form-control'})

        # La factura y el embarque son vínculos opcionales con la operación.
        from compras.models import FacturaComercial
        from importaciones.models import Embarque

        self.fields['factura'].queryset = (
            FacturaComercial.objects.exclude(estado=FacturaComercial.Estado.ANULADA)
            .select_related('proveedor')
            .order_by('-fecha', '-id')
        )
        self.fields['factura'].empty_label = 'Sin factura vinculada'
        self.fields['embarque'].queryset = (
            Embarque.objects.exclude(estado=Embarque.Estado.CANCELADO)
            .order_by('-pk')
        )
        self.fields['embarque'].empty_label = 'Sin embarque vinculado'

    def clean(self):
        cleaned_data = super().clean()
        importe = cleaned_data.get('importe_orden') or 0
        comision = cleaned_data.get('comision_orden') or 0
        if importe <= 0:
            self.add_error('importe_orden', 'El importe de la orden debe ser mayor que cero.')
        if comision < 0:
            self.add_error('comision_orden', 'La comisión no puede ser negativa.')

        factura = cleaned_data.get('factura')
        moneda = cleaned_data.get('moneda')
        if factura and moneda and factura.moneda != moneda.codigo:
            self.add_error(
                'moneda',
                f'La moneda de la factura ({factura.moneda}) no coincide con la de la liquidación.',
            )
        return cleaned_data


class RegistroPagoDesdeOrdenForm(forms.Form):
    """
    Confirmación del asiento financiero a partir de una liquidación.

    Los datos vienen precargados con el documento; el usuario confirma la
    factura y el embarque donde se imputa la comisión.
    """

    factura = forms.ModelChoiceField(queryset=None, label='Factura comercial')
    embarque = forms.ModelChoiceField(queryset=None, required=False, label='Embarque (imputa la comisión)')
    fecha_operacion = forms.DateField(label='Fecha de operación', widget=forms.DateInput(attrs={'type': 'date'}))
    importe = forms.DecimalField(label='Importe de la orden', min_value=0.01, decimal_places=2)
    comision = forms.DecimalField(label='Comisión bancaria', required=False, min_value=0, decimal_places=2)
    cotizacion = forms.DecimalField(
        label='Cotización a moneda base', required=False, min_value=0, decimal_places=4,
        help_text='Solo si la moneda del pago no es la moneda base (USD).',
    )
    forma_pago = forms.ChoiceField(label='Forma de pago')
    referencia_op = forms.CharField(label='Referencia OP', required=False, max_length=40)
    numero_lote = forms.CharField(label='Nro. de lote', required=False, max_length=40)

    def __init__(self, *args, orden=None, **kwargs):
        super().__init__(*args, **kwargs)
        from compras.models import FacturaComercial
        from finanzas.models import PagoExterior
        from importaciones.models import Embarque

        self.orden = orden
        self.fields['factura'].queryset = (
            FacturaComercial.objects.exclude(estado=FacturaComercial.Estado.ANULADA)
            .select_related('proveedor')
            .order_by('-fecha', '-id')
        )
        self.fields['embarque'].queryset = (
            Embarque.objects.exclude(estado=Embarque.Estado.CANCELADO).order_by('-pk')
        )
        self.fields['embarque'].empty_label = 'Sin embarque (la comisión queda solo en el pago)'
        self.fields['forma_pago'].choices = PagoExterior.FormaPago.choices

        if orden is not None:
            self.fields['forma_pago'].initial = orden.forma_pago_finanzas
            self.initial.setdefault('factura', orden.factura_id)
            self.initial.setdefault('embarque', orden.embarque_id)
            self.initial.setdefault('fecha_operacion', orden.fecha_operacion)
            self.initial.setdefault('importe', orden.importe_orden)
            self.initial.setdefault('comision', orden.comision_orden)
            self.initial.setdefault('cotizacion', orden.cotizacion)
            self.initial.setdefault('referencia_op', orden.referencia_op or '')
            self.initial.setdefault('numero_lote', orden.numero_lote or '')

    def clean(self):
        cleaned_data = super().clean()
        importe = cleaned_data.get('importe')
        comision = cleaned_data.get('comision') or 0
        factura = cleaned_data.get('factura')
        orden = self.orden

        if orden is not None and orden.moneda_id and factura and factura.moneda != orden.moneda.codigo:
            self.add_error(
                'factura',
                f'La factura está en {factura.moneda} y la liquidación en {orden.moneda.codigo}.',
            )

        if importe and factura and importe > factura.saldo_pendiente:
            self.add_error(
                'importe',
                f'El importe supera el saldo pendiente de la factura ({factura.saldo_pendiente}).',
            )

        if comision > 0 and not cleaned_data.get('embarque'):
            # No bloquea: la comisión queda solo en el pago, sin imputar a un embarque.
            self.comision_sin_embarque = True

        return cleaned_data


class DepartamentoForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        empresa_activa = Empresa.get_empresa_activa()
        if empresa_activa is None:
            self.fields['empresa'].queryset = Empresa.objects.none()
            self.fields['empresa'].widget = forms.HiddenInput()
        else:
            self.fields['empresa'].queryset = Empresa.objects.filter(pk=empresa_activa.pk)
            self.fields['empresa'].initial = empresa_activa.pk
            self.fields['empresa'].widget = forms.HiddenInput()
        for field in self.fields.values():
            if field is self.fields.get('empresa'):
                continue
            field.widget.attrs.update({'class': 'form-control'})

    class Meta:
        model = Departamento
        fields = ['empresa', 'nombre', 'descripcion']

class CargoForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'form-control'})

    class Meta:
        model = Cargo
        fields = ['nombre', 'departamento', 'descripcion', 'vacantes', 'salario', 'roles']
        widgets = {
            'departamento': forms.Select(attrs={'class': 'form-control'}),
            'roles': forms.SelectMultiple(attrs={'class': 'form-control', 'size': 6}),
        }

class MonedaForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        MonedaFacade.ensure_defaults()
        for field in self.fields.values():
            field.widget.attrs.update({'class': 'form-control'})

    def clean_codigo(self):
        codigo = self.cleaned_data.get('codigo', '')
        if codigo:
            codigo = codigo.strip().upper()
            if len(codigo) != 3:
                raise ValidationError('El código debe tener exactamente 3 caracteres.')
        return codigo

    class Meta:
        model = Moneda
        fields = ['codigo', 'nombre']
        widgets = {
            'codigo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. USD', 'maxlength': '3'}),
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ej. Dólar Estadounidense'}),
        }


