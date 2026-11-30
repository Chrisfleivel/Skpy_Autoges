"""
kude_factura.py — Traduce los modelos de SKPY AutoGest a un ``DocumentoKude``.

``kude_pdf.py`` no conoce Django: recibe dataclasses. Este módulo es la capa
que junta los datos reales (factura registrada, empresa, punto de expedición,
cliente e ítems del pedido) y arma el documento que se imprime.

Dos entradas:

* ``documento_desde_factura(factura)``: la factura registrada en
  ``configuraciones_maestras.Factura``, con número fiscal y CDC de 44 dígitos.
* ``documento_borrador_desde_pedido(pedido)``: los pedidos facturados antes de
  la numeración fiscal, que no tienen registro en el libro. Se imprimen como
  **borrador**: sin número ni CDC, con una leyenda que lo advierte.

El CDC se compone localmente (ver ``Factura.generar_cdc``): todavía no lo
asigna el SIFEN, así que el KuDE lo informa como pendiente de aprobación.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from .kude_pdf import DocumentoKude, Emisor, ItemKude, Receptor, Totales
from .models import Empresa
from .numeracion import resolver_punto_expedicion

#: Nombre del documento electrónico según el tipo registrado en la factura.
TIPOS_DOCUMENTO = {
    'CONTADO': 'Factura electrónica',
    'CREDITO': 'Factura electrónica',
    'AFE': 'Autofactura electrónica',
    'NOTA_CREDITO': 'Nota de crédito electrónica',
}

#: Leyenda obligatoria que acompaña a todo KuDE.
LEYENDA_PLAZO = (
    'Si su documento electrónico presenta algún error puede solicitar la '
    'modificación dentro de las 72 horas siguientes de la emisión de este '
    'comprobante.'
)

#: El CDC se arma en el sistema, no lo devuelve el SIFEN.
LEYENDA_CDC_LOCAL = (
    'CDC compuesto localmente por el emisor. Documento pendiente de '
    'aprobación del SIFEN.'
)

#: Los pedidos sin factura registrada no son documentos fiscales.
LEYENDA_BORRADOR = (
    'BORRADOR SIN VALIDEZ FISCAL: este comprobante no tiene número ni CDC '
    'asignados. No lo entregue al cliente.'
)

#: Tipo de operación que declara el documento.
TIPO_OPERACION = 'Venta de mercadería'

#: Moneda local del sistema (``settings.MONEDA_BASE`` es USD para los costos,
#: pero las facturas se emiten en guaraníes salvo que digan lo contrario).
MONEDA_LOCAL = 'PYG'


# --------------------------------------------------------------------------
# Auxiliares
# --------------------------------------------------------------------------
def _texto(valor) -> str:
    return str(valor or '').strip()


def _lineas(texto) -> list[str]:
    """Texto de varias líneas -> lista sin vacíos."""
    return [linea.strip() for linea in (texto or '').splitlines() if linea.strip()]


def _redondear(valor: Decimal, decimales: int) -> Decimal:
    return valor.quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP)


def _local(valor):
    """Fecha/hora en la zona del sistema (la base guarda UTC)."""
    if valor is None:
        return None
    if timezone.is_aware(valor):
        return timezone.localtime(valor)
    return valor


def logo_bytes(empresa=None) -> bytes | None:
    """Logo de la empresa en bytes (el KuDE no acepta rutas ``file://``).

    Si la empresa no tiene logo (o el archivo no se puede leer) se usa el
    logo del sistema. Devuelve ``None`` solo si tampoco existe ese archivo.
    """
    if empresa is not None and getattr(empresa, 'logo', None):
        try:
            with empresa.logo.open('rb') as archivo:
                return archivo.read()
        except (OSError, ValueError):
            pass

    por_defecto = Path(settings.BASE_DIR) / 'static' / 'img' / 'skpy_logo.png'
    try:
        return por_defecto.read_bytes()
    except OSError:
        return None


def _emisor(empresa, *, timbrado: str, inicio_vigencia=None) -> Emisor:
    return Emisor(
        razon_social=_texto(getattr(empresa, 'nombre', '')),
        ruc=_texto(getattr(empresa, 'ruc', '')),
        timbrado=_texto(timbrado),
        inicio_vigencia=inicio_vigencia or '',
        actividades_economicas=tuple(_lineas(
            getattr(empresa, 'actividades_economicas', '')
        )),
        direccion=_texto(getattr(empresa, 'direccion', '')),
        telefono=_texto(getattr(empresa, 'telefono', '')),
        email=_texto(getattr(empresa, 'email', '')),
        logo=logo_bytes(empresa),
    )


def _nombre_cliente(cliente) -> str:
    razon_social = _texto(getattr(cliente, 'razon_social', ''))
    if razon_social:
        return razon_social
    nombre = ' '.join(filter(None, (
        _texto(getattr(cliente, 'nombre', '')),
        _texto(getattr(cliente, 'apellidos', '')),
    )))
    return nombre


def _receptor(cliente) -> Receptor:
    direccion = getattr(cliente, 'obtener_direccion_principal', None)
    telefono = getattr(cliente, 'obtener_telefono_principal', None)
    return Receptor(
        razon_social=_nombre_cliente(cliente),
        documento=_texto(
            getattr(cliente, 'ruc', '') or getattr(cliente, 'documento_identidad', '')
        ),
        direccion=_texto(direccion() if callable(direccion) else getattr(cliente, 'direccion', '')),
        telefono=_texto(telefono() if callable(telefono) else getattr(cliente, 'telefono', '')),
    )


def _codigo_moneda(factura) -> str:
    codigo = getattr(getattr(factura, 'moneda', None), 'codigo', '')
    return _texto(codigo).upper()


def _moneda(factura) -> tuple[str, Decimal | None]:
    """``(nombre de la moneda, tipo de cambio)`` para el KuDE.

    En guaraníes no se informa tipo de cambio aunque la factura tenga una
    tasa guardada (la del día): multiplicar el total por ella lo inflaría.
    """
    codigo = _codigo_moneda(factura)
    if codigo in ('', MONEDA_LOCAL):
        return 'Guaraní', None

    tasa = getattr(factura, 'tipo_cambio', None)
    valor = getattr(tasa, 'valor', None)
    nombre = _texto(getattr(factura.moneda, 'nombre', '')) or codigo
    return nombre, valor


def _codigo_item(item) -> str:
    if item.tipo_producto == 'vehiculo' and item.vehiculo:
        return _texto(item.vehiculo.codigo_chasis) or f'VEH-{item.vehiculo.pk}'
    if item.tipo_producto == 'repuesto' and item.repuesto:
        return _texto(item.repuesto.codigo_repuesto) or f'REP-{item.repuesto.pk}'
    return f'ITEM-{item.pk}'


def _descripcion_item(item) -> str:
    if item.tipo_producto == 'vehiculo' and item.vehiculo:
        vehiculo = item.vehiculo
        partes = [
            _texto(vehiculo.nombre),
            _texto(getattr(vehiculo, 'año', '')),
            f'VIN {vehiculo.codigo_chasis}' if _texto(vehiculo.codigo_chasis) else '',
            f'Motor {vehiculo.nro_motor}' if _texto(vehiculo.nro_motor) else '',
        ]
        return ' - '.join(p for p in partes if p)
    if item.tipo_producto == 'repuesto' and item.repuesto:
        repuesto = item.repuesto
        referencia = _texto(repuesto.codigo_oem) or _texto(repuesto.codigo_repuesto)
        nombre = _texto(repuesto.nombre) or 'Repuesto'
        return f'{nombre} ({referencia})' if referencia else nombre
    return f'{item.get_tipo_producto_display()} (producto no disponible)'


def _items(pedido) -> list[ItemKude]:
    return [
        ItemKude(
            codigo=_codigo_item(item),
            descripcion=_descripcion_item(item),
            precio_unitario=item.precio_unitario,
            cantidad=item.cantidad,
            tasa_iva=item.tasa_iva,
        )
        for item in pedido.items.select_related(
            'vehiculo', 'repuesto'
        ).order_by('pk')
    ]


def _totales_desde_factura(factura, items) -> Totales | None:
    """Totales del registro de la factura, si no coinciden con los ítems.

    El KuDE calcula los totales sumando los ítems. Cuando la factura guardó un
    total distinto (ajustes de redondeo o ediciones posteriores), se imprimen
    los importes registrados: el documento fiscal debe cerrar contra el libro
    de facturas. Las bases gravadas se escalan en proporción para que la
    liquidación de IVA sea coherente con ese total.
    """
    total = Decimal(factura.total or 0)
    suma = sum((item.total for item in items), Decimal('0.00'))
    if suma <= 0 or abs(suma - total) < Decimal('0.01'):
        return None

    codigo = _codigo_moneda(factura)
    decimales = 0 if codigo in ('', MONEDA_LOCAL) else 2
    factor = total / suma
    exentas = sum((i.total for i in items if i.tasa_iva == 0), Decimal('0.00')) * factor
    gravadas5 = sum((i.total for i in items if i.tasa_iva == 5), Decimal('0.00')) * factor
    gravadas10 = sum((i.total for i in items if i.tasa_iva == 10), Decimal('0.00')) * factor
    iva5 = _redondear(gravadas5 / Decimal('21'), decimales)
    iva10 = _redondear(gravadas10 / Decimal('11'), decimales)
    iva_total = iva5 + iva10

    return Totales(
        exentas=_redondear(exentas, decimales),
        gravadas5=_redondear(gravadas5, decimales),
        gravadas10=_redondear(gravadas10, decimales),
        total_operacion=_redondear(total, decimales),
        total_local=_redondear(total, 0),
        iva5=iva5,
        iva10=iva10,
        total_iva=iva_total,
    )


def _empresa_del_punto(punto):
    empresa = getattr(punto, 'empresa', None) if punto else None
    return empresa or Empresa.get_empresa_activa()


def _es_simulado() -> bool:
    return str(getattr(settings, 'SIFEN_BACKEND', 'SIMULADO')).upper() == 'SIMULADO'


# --------------------------------------------------------------------------
# API
# --------------------------------------------------------------------------
def documento_desde_factura(factura) -> DocumentoKude:
    """Arma el KuDE de una factura registrada (con número fiscal y CDC)."""
    pedido = factura.pedido
    if pedido is None:
        raise ValidationError(
            f'La factura {factura.numero_factura} no tiene pedido asociado: '
            'no se pueden obtener los ítems para el KuDE.'
        )

    punto = factura.punto_expedicion
    empresa = _empresa_del_punto(punto)
    items = _items(pedido)
    moneda, tipo_cambio = _moneda(factura)

    simulado = _es_simulado()
    leyendas = [LEYENDA_PLAZO, LEYENDA_CDC_LOCAL]
    if simulado:
        leyendas.append('Documento generado en ambiente de pruebas/simulado. SIN VALIDEZ FISCAL.')

    return DocumentoKude(
        tipo=TIPOS_DOCUMENTO.get(factura.tipo_factura, TIPOS_DOCUMENTO['CONTADO']),
        # El número registrado es el que se entregó al cliente/a: el
        # recálculo de ``numero_completo`` puede diferir en filas legacy.
        numero=factura.numero_factura or factura.numero_completo,
        fecha_emision=_local(factura.fecha_emision),
        emisor=_emisor(
            empresa,
            timbrado=factura.timbrado,
            inicio_vigencia=getattr(punto, 'inicio_vigencia', None),
        ),
        receptor=_receptor(factura.cliente),
        items=items,
        cdc=_texto(factura.cdc),
        moneda=moneda,
        tipo_cambio=tipo_cambio,
        tipo_operacion=TIPO_OPERACION,
        leyendas=tuple(leyendas),
        totales_override=_totales_desde_factura(factura, items),
        simulado=simulado,
    )


def documento_borrador_desde_pedido(pedido, *, numero: str | None = None) -> DocumentoKude:
    """Arma el KuDE **borrador** de un pedido sin factura registrada.

    Se usa para los pedidos facturados antes de la numeración fiscal. No hay
    CDC ni número asignado: el documento lleva la leyenda de borrador para que
    nadie lo confunda con un comprobante válido.
    """
    try:
        punto = resolver_punto_expedicion(
            sucursal=pedido.sucursal, empleado=pedido.vendedor)
    except ValidationError:
        punto = None

    empresa = _empresa_del_punto(punto)
    items = _items(pedido)
    moneda_codigo = _texto(getattr(getattr(pedido, 'moneda', None), 'codigo', '')).upper()
    moneda = 'Guaraní'
    if moneda_codigo and moneda_codigo != MONEDA_LOCAL:
        moneda = _texto(getattr(pedido.moneda, 'nombre', '')) or moneda_codigo

    return DocumentoKude(
        tipo=TIPOS_DOCUMENTO['CONTADO'],
        numero=numero or f'BORRADOR - Pedido #{pedido.pk}',
        fecha_emision=_local(pedido.fecha_pedido),
        emisor=_emisor(
            empresa,
            timbrado=getattr(punto, 'timbrado', '') if punto else '',
            inicio_vigencia=getattr(punto, 'inicio_vigencia', None) if punto else None,
        ),
        receptor=_receptor(pedido.cliente),
        items=items,
        cdc='',
        moneda=moneda,
        tipo_operacion=TIPO_OPERACION,
        leyendas=(LEYENDA_BORRADOR,),
        simulado=_es_simulado(),
    )
