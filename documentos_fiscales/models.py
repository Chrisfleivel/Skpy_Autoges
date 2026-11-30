import secrets
from decimal import Decimal

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from documentos_fiscales import choices as c
from documentos_fiscales.services.cdc import generar_cdc, generar_codigo_seguridad


class SecuenciaDocumentoTipo(models.Model):
    """Secuencia independiente por (punto, tipo de documento).

    Las facturas siguen usando ``PuntoExpedicion.secuencia_actual``. Los demás
    tipos de DTE (AFE, NC, ND, NRE) usan esta tabla, con reserva atómica
    ``UPDATE ... SET ultimo_numero = ultimo_numero + 1``.
    """

    punto = models.ForeignKey(
        'configuraciones_maestras.PuntoExpedicion',
        on_delete=models.PROTECT,
        related_name='secuencias_por_tipo',
    )
    tipo_documento = models.CharField(max_length=3, choices=c.TipoDocumento.choices)
    rango_desde = models.PositiveIntegerField(default=1)
    rango_hasta = models.PositiveIntegerField(default=9_999_999)
    ultimo_numero = models.PositiveIntegerField(default=0)
    activo = models.BooleanField(default=True)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Secuencia por tipo de documento'
        verbose_name_plural = 'Secuencias por tipo de documento'
        constraints = [
            models.UniqueConstraint(
                fields=['punto', 'tipo_documento'],
                name='uniq_secuencia_punto_tipo_documento',
            ),
        ]

    def __str__(self):
        return f'{self.punto} · {self.get_tipo_documento_display()}'

    def clean(self):
        if self.rango_desde < 1 or self.rango_hasta < self.rango_desde:
            raise ValidationError('El rango de numeración es inválido.')
        if self.rango_hasta > 9_999_999:
            raise ValidationError('El rango no puede superar 9.999.999 (CDC/XML usa 7 dígitos).')
        if self.ultimo_numero and self.ultimo_numero < self.rango_desde - 1:
            raise ValidationError('El último número no puede estar antes del rango configurado.')


class DocumentoElectronico(models.Model):
    """Expediente del Documento Tributario Electrónico (DTE).

    Para facturas, convive con ``configuraciones_maestras.Factura`` (fuente de
    verdad contable/fiscal actual) mediante ``factura`` OneToOne.
    """

    tipo_documento = models.CharField(max_length=3, choices=c.TipoDocumento.choices)
    estado = models.CharField(
        max_length=20, choices=c.EstadoDocumento.choices, default=c.EstadoDocumento.BORRADOR,
    )
    ambiente = models.CharField(
        max_length=4, choices=c.AmbienteSifen.choices,
        default=c.AmbienteSifen.TEST,
    )

    punto_expedicion = models.ForeignKey(
        'configuraciones_maestras.PuntoExpedicion',
        on_delete=models.PROTECT,
        related_name='documentos_electronicos',
    )
    secuencia_tipo = models.ForeignKey(
        SecuenciaDocumentoTipo,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='documentos',
        help_text='Secuencia usada para tipos distintos de factura.',
    )

    factura = models.OneToOneField(
        'configuraciones_maestras.Factura',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='documento_electronico',
    )

    numero = models.PositiveIntegerField(null=True, blank=True)
    numero_formateado = models.CharField(max_length=30, blank=True, default='')
    fecha_emision = models.DateTimeField(default=timezone.now)
    fecha_aprobacion = models.DateTimeField(null=True, blank=True)

    tipo_emision = models.PositiveSmallIntegerField(
        choices=c.TipoEmision.choices, default=c.TipoEmision.NORMAL,
    )
    tipo_transaccion = models.PositiveSmallIntegerField(
        choices=c.TipoTransaccion.choices, default=c.TipoTransaccion.VENTA,
    )
    condicion_operacion = models.PositiveSmallIntegerField(
        choices=c.CondicionOperacion.choices, default=c.CondicionOperacion.CONTADO,
    )
    moneda = models.CharField(max_length=3, default='PYG')
    tipo_cambio = models.DecimalField(max_digits=14, decimal_places=4, default=Decimal('1'))

    # Snapshot del receptor
    receptor_naturaleza = models.PositiveSmallIntegerField(
        choices=c.NaturalezaReceptor.choices, default=c.NaturalezaReceptor.CONTRIBUYENTE,
    )
    receptor_tipo_contribuyente = models.PositiveSmallIntegerField(
        choices=c.TipoContribuyente.choices, default=c.TipoContribuyente.PERSONA_FISICA,
        null=True, blank=True,
    )
    receptor_nombre = models.CharField(max_length=255)
    receptor_ruc = models.CharField(max_length=20, blank=True, default='')
    receptor_dv = models.CharField(max_length=2, blank=True, default='')
    receptor_tipo_documento = models.PositiveSmallIntegerField(
        choices=c.TipoDocumentoIdentidad.choices, null=True, blank=True,
    )
    receptor_documento = models.CharField(max_length=20, blank=True, default='')
    receptor_email = models.EmailField(blank=True, default='')
    receptor_direccion = models.CharField(max_length=255, blank=True, default='')

    # CDC / seguridad
    cod_seguridad = models.CharField(max_length=9, blank=True, default='')
    cdc = models.CharField(max_length=44, blank=True, default='', db_index=True)

    # Totales (snapshot)
    total_gravada_10 = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    total_gravada_5 = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    total_exenta = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    total_iva_10 = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    total_iva_5 = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    total_iva = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    total_general = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))

    # SIFEN / archivos
    lote_sifen = models.CharField(max_length=50, blank=True, default='')
    codigo_respuesta = models.CharField(max_length=10, blank=True, default='')
    mensaje_respuesta = models.TextField(blank=True, default='')
    protocolo = models.CharField(max_length=50, blank=True, default='')
    fecha_respuesta = models.DateTimeField(null=True, blank=True)
    origen_respuesta = models.CharField(
        max_length=10, choices=c.OrigenRespuestaSifen.choices, blank=True, default='',
    )
    xml_generado = models.TextField(blank=True, default='')
    xml_firmado = models.TextField(blank=True, default='')
    qr_url = models.URLField(blank=True, default='')

    # Origen interno
    origen_content_type = models.ForeignKey(
        ContentType, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    origen_object_id = models.PositiveBigIntegerField(null=True, blank=True)
    origen = GenericForeignKey('origen_content_type', 'origen_object_id')

    observacion = models.TextField(blank=True, default='')
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='dtes_creados',
    )
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Documento electrónico'
        verbose_name_plural = 'Documentos electrónicos'
        ordering = ['-fecha_emision', '-id']
        indexes = [
            models.Index(fields=['tipo_documento', 'estado']),
            models.Index(fields=['fecha_emision']),
            models.Index(fields=['punto_expedicion', 'tipo_documento', 'numero']),
        ]

    def __str__(self):
        numero = self.numero_formateado or self.cdc or f'#{self.pk}'
        return f'{self.get_tipo_documento_display()} {numero}'

    @property
    def esta_aprobado(self):
        return self.estado in c.ESTADOS_APROBADOS

    @property
    def es_no_enviado_con_numero(self):
        return bool(self.numero) and self.estado in c.ESTADOS_NO_ENVIADOS_CON_NUMERO

    def asegurar_cod_seguridad(self):
        if not self.cod_seguridad:
            self.cod_seguridad = generar_codigo_seguridad()
        return self.cod_seguridad

    def generar_cdc(self):
        self.asegurar_cod_seguridad()
        punto = self.punto_expedicion
        ruc_raw = (punto.empresa.ruc or '').strip()
        if '-' in ruc_raw:
            ruc, dv = ruc_raw.replace('.', '').split('-', 1)
        else:
            limpio = ruc_raw.replace('.', '').replace('-', '')
            ruc, dv = (limpio[:-1], limpio[-1:]) if limpio else ('0', '0')
        tipo_doc = c.TIPO_DOCUMENTO_SIFEN[self.tipo_documento]
        fecha = self.fecha_emision or timezone.now()
        if timezone.is_aware(fecha):
            fecha = timezone.localtime(fecha)
        self.cdc = generar_cdc(
            tipo_documento=tipo_doc,
            ruc=ruc,
            dv_ruc=dv,
            establecimiento=punto.establecimiento,
            punto=punto.punto_expedicion,
            numero=self.numero or 0,
            tipo_contribuyente=int(self.receptor_tipo_contribuyente or c.TipoContribuyente.PERSONA_JURIDICA),
            fecha=fecha,
            tipo_emision=int(self.tipo_emision),
            codigo_seguridad=self.cod_seguridad,
        )
        return self.cdc

    def clean(self):
        if self.tipo_documento == c.TipoDocumento.FACTURA and not self.factura_id and self.estado != c.EstadoDocumento.BORRADOR:
            # Las facturas normales deben estar enlazadas; se permite borrador técnico.
            pass
        if self.numero and self.numero > 9_999_999:
            raise ValidationError('El número del DTE no puede superar 9.999.999.')
        if self.fecha_emision and self.punto_expedicion_id:
            punto = self.punto_expedicion
            fecha = self.fecha_emision.date() if hasattr(self.fecha_emision, 'date') else self.fecha_emision
            if punto.inicio_vigencia and fecha < punto.inicio_vigencia:
                raise ValidationError('La fecha de emisión no puede ser anterior al inicio de vigencia del timbrado.')
            fin = getattr(punto, 'fin_vigencia', None)
            if fin and fecha > fin:
                raise ValidationError('La fecha de emisión no puede ser posterior al fin de vigencia del timbrado.')


class DetalleVehiculo(models.Model):
    """Snapshot legal del vehículo en un ítem de DTE (sector automotores)."""

    TIPO_COMBUSTIBLE = [
        (1, 'Nafta'), (2, 'Diésel'), (3, 'Etanol'), (4, 'GNV'), (5, 'Flex'), (9, 'Otro'),
    ]

    item = models.OneToOneField('ItemDocumento', on_delete=models.CASCADE, related_name='vehiculo')
    tipo_operacion = models.PositiveSmallIntegerField(default=1)
    chasis = models.CharField(max_length=17)
    color = models.CharField(max_length=40, blank=True, default='')
    potencia = models.PositiveIntegerField(null=True, blank=True)
    capacidad_motor = models.PositiveIntegerField(null=True, blank=True)
    capacidad_pasajeros = models.PositiveIntegerField(null=True, blank=True)
    peso_neto = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    peso_bruto = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    fabricante = models.CharField(max_length=80, blank=True, default='')
    tipo_combustible = models.PositiveSmallIntegerField(choices=TIPO_COMBUSTIBLE, default=1)
    numero_motor = models.CharField(max_length=40, blank=True, default='')
    numero_serie = models.CharField(max_length=40, blank=True, default='')
    anho_fabricacion = models.PositiveIntegerField(null=True, blank=True)
    modelo = models.CharField(max_length=80, blank=True, default='')
    cilindraje = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        verbose_name = 'Detalle de vehículo'
        verbose_name_plural = 'Detalles de vehículos'

    def clean(self):
        from inventario.models import normalizar_vin, es_vin_valido
        self.chasis = normalizar_vin(self.chasis)
        if not es_vin_valido(self.chasis):
            raise ValidationError({'chasis': 'El chasis/VIN debe tener 17 caracteres y no contener I, O ni Q.'})


class ItemDocumento(models.Model):
    documento = models.ForeignKey(DocumentoElectronico, on_delete=models.CASCADE, related_name='items')
    orden = models.PositiveIntegerField(default=1)
    codigo = models.CharField(max_length=60, blank=True, default='')
    descripcion = models.CharField(max_length=255)
    unidad_medida = models.CharField(max_length=10, default='77')
    cantidad = models.DecimalField(max_digits=14, decimal_places=4, default=Decimal('1'))
    precio_unitario = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    descuento = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    afectacion_iva = models.PositiveSmallIntegerField(default=10)  # 10,5,0
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))

    class Meta:
        verbose_name = 'Ítem de documento'
        verbose_name_plural = 'Ítems de documento'
        ordering = ['orden', 'id']

    def __str__(self):
        return f'{self.orden}. {self.descripcion}'


class DatosNotaCreditoDebito(models.Model):
    documento = models.OneToOneField(DocumentoElectronico, on_delete=models.CASCADE, related_name='datos_nota')
    documento_asociado = models.ForeignKey(
        DocumentoElectronico, on_delete=models.PROTECT, related_name='notas_asociadas',
        null=True, blank=True,
    )
    cdc_asociado = models.CharField(max_length=44, blank=True, default='')
    timbrado_asociado = models.CharField(max_length=8, blank=True, default='')
    establecimiento_asociado = models.CharField(max_length=3, blank=True, default='')
    punto_asociado = models.CharField(max_length=3, blank=True, default='')
    numero_asociado = models.CharField(max_length=20, blank=True, default='')
    fecha_asociado = models.DateField(null=True, blank=True)
    motivo_nc = models.PositiveSmallIntegerField(choices=c.MotivoNotaCredito.choices, null=True, blank=True)
    motivo_nd = models.PositiveSmallIntegerField(choices=c.MotivoNotaDebito.choices, null=True, blank=True)
    descripcion_motivo = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        verbose_name = 'Datos de nota de crédito/débito'
        verbose_name_plural = 'Datos de notas de crédito/débito'


class DatosAutofactura(models.Model):
    documento = models.OneToOneField(DocumentoElectronico, on_delete=models.CASCADE, related_name='datos_autofactura')
    compra = models.ForeignKey(
        'compras.FacturaComercial', on_delete=models.PROTECT, null=True, blank=True,
        related_name='autofacturas_dte',
    )
    vehiculo = models.ForeignKey(
        'inventario.Vehiculo', on_delete=models.PROTECT, null=True, blank=True,
        related_name='autofacturas_dte',
    )
    descripcion = models.CharField(max_length=255, blank=True, default='')

    # Vendedor (SIFEN gCamAE)
    naturaleza_vendedor = models.PositiveSmallIntegerField(
        choices=c.NaturalezaVendedor.choices, default=c.NaturalezaVendedor.NO_CONTRIBUYENTE,
    )
    tipo_documento_vendedor = models.PositiveSmallIntegerField(
        choices=c.TipoDocumentoIdentidad.choices, default=c.TipoDocumentoIdentidad.CEDULA,
    )
    numero_documento_vendedor = models.CharField(max_length=20, blank=True, default='')
    nombre_vendedor = models.CharField(max_length=60, blank=True, default='')
    direccion_vendedor = models.CharField(max_length=255, blank=True, default='')
    numero_casa_vendedor = models.CharField(max_length=10, blank=True, default='0')
    departamento_vendedor = models.CharField(max_length=2, blank=True, default='1')
    departamento_vendedor_desc = models.CharField(max_length=30, blank=True, default='CAPITAL')
    distrito_vendedor = models.CharField(max_length=4, blank=True, default='')
    distrito_vendedor_desc = models.CharField(max_length=30, blank=True, default='')
    ciudad_vendedor = models.CharField(max_length=5, blank=True, default='1')
    ciudad_vendedor_desc = models.CharField(max_length=30, blank=True, default='ASUNCION (DISTRITO)')
    # Lugar de la transacción (proveedor/comprador en AFE)
    direccion_proveedor = models.CharField(max_length=255, blank=True, default='')
    departamento_proveedor = models.CharField(max_length=2, blank=True, default='1')
    departamento_proveedor_desc = models.CharField(max_length=30, blank=True, default='CAPITAL')
    distrito_proveedor = models.CharField(max_length=4, blank=True, default='')
    distrito_proveedor_desc = models.CharField(max_length=30, blank=True, default='')
    ciudad_proveedor = models.CharField(max_length=5, blank=True, default='1')
    ciudad_proveedor_desc = models.CharField(max_length=30, blank=True, default='ASUNCION (DISTRITO)')

    class Meta:
        verbose_name = 'Datos de autofactura'
        verbose_name_plural = 'Datos de autofacturas'


class DatosRemision(models.Model):
    documento = models.OneToOneField(DocumentoElectronico, on_delete=models.CASCADE, related_name='datos_remision')
    motivo = models.PositiveSmallIntegerField(choices=c.MotivoRemision.choices)
    motivo_descripcion = models.CharField(max_length=60, blank=True, default='')
    responsable = models.PositiveSmallIntegerField(choices=c.ResponsableRemision.choices)
    kilometros = models.PositiveIntegerField(default=1)
    fecha_inicio_traslado = models.DateTimeField(null=True, blank=True)
    fecha_fin_traslado = models.DateTimeField(null=True, blank=True)
    direccion_entrega = models.CharField(max_length=255, blank=True, default='')
    ciudad_entrega = models.CharField(max_length=120, blank=True, default='')

    # Transporte / responsable
    transportista_nombre = models.CharField(max_length=255, blank=True, default='')
    transportista_ruc = models.CharField(max_length=20, blank=True, default='')
    chofer_nombre = models.CharField(max_length=255, blank=True, default='')
    chofer_documento = models.CharField(max_length=20, blank=True, default='')
    vehiculo_tipo = models.PositiveSmallIntegerField(
        choices=c.TipoVehiculoTransporte.choices, null=True, blank=True,
    )
    vehiculo_marca = models.CharField(max_length=60, blank=True, default='')
    vehiculo_chapa = models.CharField(max_length=20, blank=True, default='')

    # Vínculos internos
    despacho = models.ForeignKey(
        'importaciones.DespachoAduana', on_delete=models.PROTECT, null=True, blank=True,
        related_name='remisiones_dte',
    )
    factura_asociada = models.ForeignKey(
        'configuraciones_maestras.Factura', on_delete=models.PROTECT, null=True, blank=True,
        related_name='remisiones_dte',
    )
    fecha_futura_factura = models.DateField(null=True, blank=True)

    class Meta:
        verbose_name = 'Datos de nota de remisión'
        verbose_name_plural = 'Datos de notas de remisión'


class VinculoAduanero(models.Model):
    """Vincula un DTE o ítem con documentación aduanera y chasis."""

    documento = models.ForeignKey(DocumentoElectronico, on_delete=models.CASCADE, related_name='vinculos_aduaneros')
    item = models.ForeignKey(ItemDocumento, on_delete=models.CASCADE, null=True, blank=True, related_name='vinculos_aduaneros')
    documento_adjunto = models.ForeignKey(
        'importaciones.DocumentoAdjunto', on_delete=models.PROTECT, null=True, blank=True,
        related_name='vinculos_dte',
    )
    despacho = models.ForeignKey(
        'importaciones.DespachoAduana', on_delete=models.PROTECT, null=True, blank=True,
        related_name='vinculos_dte',
    )
    vehiculo = models.ForeignKey(
        'inventario.Vehiculo', on_delete=models.PROTECT, null=True, blank=True,
        related_name='vinculos_dte',
    )
    chasis = models.CharField(max_length=17, blank=True, default='')

    class Meta:
        verbose_name = 'Vínculo aduanero'
        verbose_name_plural = 'Vínculos aduaneros'


class EventoDocumento(models.Model):
    documento = models.ForeignKey(
        DocumentoElectronico, on_delete=models.CASCADE, related_name='eventos',
        null=True, blank=True,
    )
    tipo = models.CharField(max_length=20, choices=c.TipoEvento.choices)
    estado = models.CharField(max_length=20, choices=c.EstadoEvento.choices, default=c.EstadoEvento.PENDIENTE)
    motivo = models.TextField(blank=True, default='')
    fecha_evento = models.DateTimeField(default=timezone.now)
    protocolo = models.CharField(max_length=50, blank=True, default='')
    codigo_respuesta = models.CharField(max_length=10, blank=True, default='')
    mensaje_respuesta = models.TextField(blank=True, default='')
    fecha_respuesta = models.DateTimeField(null=True, blank=True)
    origen_respuesta = models.CharField(
        max_length=10, choices=c.OrigenRespuestaSifen.choices, blank=True, default='',
    )
    xml = models.TextField(blank=True, default='')
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='eventos_dte_creados',
    )
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Evento de documento'
        verbose_name_plural = 'Eventos de documentos'
        ordering = ['-creado']


class InutilizacionNumeracion(models.Model):
    punto_expedicion = models.ForeignKey(
        'configuraciones_maestras.PuntoExpedicion', on_delete=models.PROTECT,
        related_name='inutilizaciones',
    )
    tipo_documento = models.CharField(max_length=3, choices=c.TipoDocumento.choices)
    numero_desde = models.PositiveIntegerField()
    numero_hasta = models.PositiveIntegerField()
    motivo = models.TextField()
    fecha_consumo = models.DateField(help_text='Fecha en que se consumió el número o se detectó el salto.')
    fecha_limite = models.DateField(null=True, blank=True)
    estado = models.CharField(max_length=20, choices=c.EstadoEvento.choices, default=c.EstadoEvento.PENDIENTE)
    protocolo = models.CharField(max_length=50, blank=True, default='')
    codigo_respuesta = models.CharField(max_length=10, blank=True, default='')
    mensaje_respuesta = models.TextField(blank=True, default='')
    fecha_respuesta = models.DateTimeField(null=True, blank=True)
    origen_respuesta = models.CharField(
        max_length=10, choices=c.OrigenRespuestaSifen.choices, blank=True, default='',
    )
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='inutilizaciones_creadas',
    )
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Inutilización de numeración'
        verbose_name_plural = 'Inutilizaciones de numeración'
        ordering = ['-creado']

    def clean(self):
        if self.numero_desde < 1 or self.numero_hasta < self.numero_desde:
            raise ValidationError('El rango de inutilización es inválido.')
        if self.numero_hasta - self.numero_desde >= 1000:
            raise ValidationError('El rango de inutilización no puede superar 1000 números.')

    def save(self, *args, **kwargs):
        if not self.fecha_limite and self.fecha_consumo:
            from documentos_fiscales.services.plazos import limite_inutilizacion
            fin_vigencia = getattr(self.punto_expedicion, 'fin_vigencia', None)
            self.fecha_limite = limite_inutilizacion(self.fecha_consumo, fin_vigencia)
        super().save(*args, **kwargs)
