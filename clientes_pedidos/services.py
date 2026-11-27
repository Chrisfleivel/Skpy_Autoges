"""Servicios del flujo de búsqueda y selección de productos.

El estimado de importación es orientativo: se calcula con los datos disponibles
antes del embarque y no reemplaza el cierre real de
``importaciones.cierre.ejecutar_cierre()``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal, ROUND_HALF_UP

from configuraciones_maestras.models import TasaCambio
from django.db.models import Q


@dataclass(frozen=True)
class EstimadoImportacion:
    """Desglose estimado de costos de importación para el comprador."""

    fob_usd: Decimal = Decimal('0')
    flete_usd: Decimal = Decimal('0')
    seguro_usd: Decimal = Decimal('0')
    comision_bancaria_usd: Decimal = Decimal('0')
    otros_usd: Decimal = Decimal('0')
    arancel_porcentaje: Decimal = Decimal('0')
    iva_porcentaje: Decimal = Decimal('0')
    tasa_cambio: Decimal | None = None
    fecha_tasa: object = None
    avisos: tuple = ()

    @property
    def subtotal_usd(self):
        return sum((
            self.fob_usd, self.flete_usd, self.seguro_usd,
            self.comision_bancaria_usd, self.otros_usd,
        ), Decimal('0'))

    @property
    def arancel_usd(self):
        return (self.subtotal_usd * self.arancel_porcentaje / Decimal('100')).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )

    @property
    def iva_usd(self):
        base = self.subtotal_usd + self.arancel_usd
        return (base * self.iva_porcentaje / Decimal('100')).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )

    @property
    def total_usd(self):
        return (self.subtotal_usd + self.arancel_usd + self.iva_usd).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )

    @property
    def total_pyg(self):
        if not self.tasa_cambio:
            return None
        return (self.total_usd * self.tasa_cambio).quantize(Decimal('1'), rounding=ROUND_HALF_UP)

    def como_dict(self):
        return asdict(self)


def _decimal(value, default=Decimal('0')):
    """Convierte valores de formulario a Decimal sin propagar errores de texto."""
    if value in (None, ''):
        return default
    try:
        return Decimal(str(value))
    except (TypeError, ValueError):
        return default


def _entero(value):
    """Convierte un filtro numérico a entero positivo; None si no es válido."""
    if value in (None, ''):
        return None
    try:
        numero = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return numero if numero > 0 else None


def resumen_desde_filtros(filtros):
    """Arma un resumen legible de las características indicadas por el cliente."""
    from .models import ProductoBuscado

    partes = []
    if filtros.get('marca_nombre'):
        partes.append(f"Marca {filtros['marca_nombre']}")
    anio_desde = filtros.get('anio_desde')
    anio_hasta = filtros.get('anio_hasta')
    if anio_desde or anio_hasta:
        if anio_desde and anio_hasta and anio_desde != anio_hasta:
            partes.append(f'Año {anio_desde}-{anio_hasta}')
        else:
            partes.append(f'Año {anio_desde or anio_hasta}')
    if filtros.get('combustible'):
        combustibles = dict(ProductoBuscado.COMBUSTIBLE_CHOICES)
        partes.append(f"Combustible {combustibles.get(filtros['combustible'], filtros['combustible'])}")
    if filtros.get('transmision_nombre'):
        partes.append(f"Transmisión {filtros['transmision_nombre']}")
    cil_desde = filtros.get('cilindrada_desde')
    cil_hasta = filtros.get('cilindrada_hasta')
    if cil_desde or cil_hasta:
        desde = cil_desde or cil_hasta
        hasta = cil_hasta or cil_desde
        partes.append(f'Cilindrada {desde}-{hasta} cc' if desde != hasta else f'Cilindrada {desde} cc')
    if filtros.get('volante_derecha') == 'si':
        partes.append('Volante a la derecha')
    elif filtros.get('volante_derecha') == 'no':
        partes.append('Volante a la izquierda')
    if filtros.get('observaciones'):
        partes.append(filtros['observaciones'])
    return '; '.join(partes)


def recomendar_vehiculos_por_especificaciones(*, pedido_tipo='busqueda', marca_id=None,
                                               anio_desde=None, anio_hasta=None,
                                               combustible=None, transmision_id=None,
                                               cilindrada_desde=None, cilindrada_hasta=None,
                                               volante_derecha='', limite=20):
    """Recomienda vehículos disponibles o ya encontrados por características.

    Es una consulta de solo lectura: no guarda registros ni modifica tasas o
    estados. Los vehículos encontrados en otras búsquedas se suman a los
    elegibles/disponibles del inventario y se deduplican.
    """
    from inventario.models import Vehiculo
    from .models import SeleccionProductoBuscado

    filtros = {
        'marca_id': _entero(marca_id),
        'anio_desde': _entero(anio_desde),
        'anio_hasta': _entero(anio_hasta),
        'combustible': (combustible or '').strip(),
        'transmision_id': _entero(transmision_id),
        'cilindrada_desde': _entero(cilindrada_desde),
        'cilindrada_hasta': _entero(cilindrada_hasta),
        'volante_derecha': (volante_derecha or '').strip(),
    }
    if not any(filtros.values()):
        return [], 'Ingrese al menos una característica del vehículo para ver recomendaciones.'

    condiciones = Q()
    if filtros['marca_id']:
        condiciones &= Q(marca_id=filtros['marca_id'])
    if filtros['anio_desde']:
        condiciones &= Q(año__gte=filtros['anio_desde'])
    if filtros['anio_hasta']:
        condiciones &= Q(año__lte=filtros['anio_hasta'])
    if filtros['combustible']:
        condiciones &= Q(combustible=filtros['combustible'])
    if filtros['transmision_id']:
        condiciones &= Q(transmision_id=filtros['transmision_id'])
    if filtros['cilindrada_desde']:
        condiciones &= Q(cilindrada_cc__gte=filtros['cilindrada_desde'])
    if filtros['cilindrada_hasta']:
        condiciones &= Q(cilindrada_cc__lte=filtros['cilindrada_hasta'])
    if filtros['volante_derecha'] in {'si', 'no'}:
        condiciones &= Q(volante_a_la_derecha=(filtros['volante_derecha'] == 'si'))

    estado = 'elegible_importacion' if pedido_tipo in {'busqueda', 'abastecimiento'} else 'disponible'
    encontrados = set(SeleccionProductoBuscado.objects.filter(
        estado='encontrado', vehiculo__isnull=False,
    ).values_list('vehiculo_id', flat=True))

    vehiculos = Vehiculo.objects.filter(
        condiciones & (Q(estado=estado) | Q(id__in=encontrados))
    ).select_related('marca', 'modelo', 'transmision').distinct().order_by('nombre')

    resultados = []
    for vehiculo in vehiculos[:limite]:
        resultados.append({
            'id': vehiculo.pk,
            'nombre': vehiculo.nombre,
            'codigo': vehiculo.codigo_chasis,
            'descripcion': vehiculo.descripcion or '',
            'marca': getattr(vehiculo.marca, 'nombre', '') or '',
            'modelo': getattr(vehiculo.modelo, 'nombre', '') or '',
            'anio': vehiculo.año,
            'origen': 'encontrado' if vehiculo.pk in encontrados else 'inventario',
            'resumen': resumen_desde_filtros(filtros),
        })
    aviso = '' if resultados else 'No hay vehículos que coincidan con esas características.'
    return resultados, aviso


def calcular_estimado_importacion(pedido, *, flete_usd=0, seguro_usd=0,
                                  comision_bancaria_usd=0, otros_usd=0,
                                  arancel_porcentaje=0, iva_porcentaje=0,
                                  tasa=None, fecha=None):
    """Calcula el estimado de importación de un pedido de búsqueda.

    El FOB se toma del total de las selecciones encontradas (precio acordado
    con el proveedor). Los porcentajes son parametrizables porque la alícuota
    real depende del producto y se confirma en la aduana. La tasa se **lee** de
    ``TasaCambio``; nunca se crea ni se modifica una tasa histórica.
    """
    avisos = []

    # Preferimos el total de las selecciones; si todavía no hay selección,
    # usamos los ítems del pedido (por ejemplo en un pedido de abastecimiento).
    selecciones = pedido.productos_buscados.filter(
        seleccion__estado='encontrado'
    ).select_related('seleccion')
    fob = sum((s.seleccion.precio_total or Decimal('0') for s in selecciones), Decimal('0'))
    if fob == 0:
        fob = sum((item.subtotal or Decimal('0') for item in pedido.items.all()), Decimal('0'))
    if fob == 0:
        avisos.append('Todavía no hay un precio de selección; el FOB del estimado es 0.')

    if fecha is None and getattr(pedido, 'fecha_pedido', None):
        fecha = pedido.fecha_pedido.date()
    if tasa is None and fecha is not None:
        tasa = TasaCambio.objects.filter(
            moneda_origen='USD', moneda_destino='PYG', fecha__lte=fecha
        ).order_by('-fecha').first()
    if tasa is None:
        avisos.append('No hay tasa de cambio vigente para la fecha del pedido; el total en guaraníes no está disponible.')

    return EstimadoImportacion(
        fob_usd=fob,
        flete_usd=_decimal(flete_usd),
        seguro_usd=_decimal(seguro_usd),
        comision_bancaria_usd=_decimal(comision_bancaria_usd),
        otros_usd=_decimal(otros_usd),
        arancel_porcentaje=_decimal(arancel_porcentaje),
        iva_porcentaje=_decimal(iva_porcentaje),
        tasa_cambio=getattr(tasa, 'valor', None),
        fecha_tasa=getattr(tasa, 'fecha', None),
        avisos=tuple(avisos),
    )


def guardar_estimado(pedido, estimado, *, descripcion_solicitud='', estado='solicitada', fecha_validez=None):
    """Guarda el estimado en el modelo ``Cotizacion`` existente (una por pedido)."""
    from .models import Cotizacion

    datos = estimado.como_dict()
    datos.pop('avisos')
    cotizacion, _ = Cotizacion.objects.update_or_create(
        pedido=pedido,
        defaults={
            **datos,
            'monto_estimado': estimado.total_usd,
            'descripcion_solicitud': descripcion_solicitud or _descripcion_pedido(pedido),
            'estado': estado,
            'fecha_validez': fecha_validez,
            'es_oficial': False,
        },
    )
    return cotizacion


def _descripcion_pedido(pedido):
    return ' | '.join(
        p.descripcion for p in pedido.productos_buscados.all()
    ) or (pedido.observaciones or f'Pedido #{pedido.pk}')
