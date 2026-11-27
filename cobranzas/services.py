import uuid
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from cobranzas.models import Caja, CierreCaja, Pago
from configuraciones_maestras.models import Sucursal


CENTAVO = Decimal('0.01')
METODOS_EFECTIVO = {'efectivo', 'cash'}


def _decimal(value):
    """Convierte un valor recibido por POST a Decimal con dos decimales."""
    return Decimal(str(value if value not in (None, '') else 0)).quantize(
        CENTAVO, rounding=ROUND_HALF_UP)


@transaction.atomic
def abrir_caja(caja: Caja, *, empleado, monto_inicial=Decimal('0.00'), observaciones='') -> Caja:
    if caja.estado == 'abierta':
        raise ValidationError('La caja ya está abierta.')

    caja.estado = 'abierta'
    caja.empleado_actual = empleado
    caja.saldo_inicial = Decimal(str(monto_inicial))
    caja.saldo_actual = Decimal(str(monto_inicial))
    caja.fecha_apertura = timezone.now()
    caja.fecha_cierre = None
    caja.observaciones = observaciones
    caja.save(update_fields=[
        'estado',
        'empleado_actual',
        'saldo_inicial',
        'saldo_actual',
        'fecha_apertura',
        'fecha_cierre',
        'observaciones',
        'updated_at',
    ])
    return caja


@transaction.atomic
def registrar_pago_en_caja(*, caja: Caja, empleado, sucursal: Sucursal, monto, metodo_pago='Efectivo', observaciones='') -> Pago:
    monto = Decimal(str(monto))
    if monto <= 0:
        raise ValidationError('El monto del pago debe ser mayor que cero.')
    if caja.estado != 'abierta':
        raise ValidationError('La caja debe estar abierta para registrar el cobro.')
    if sucursal_id := getattr(sucursal, 'id', None):
        if caja.sucursal_id != sucursal_id:
            raise ValidationError('La caja no pertenece a la sucursal indicada.')

    pago = Pago.objects.create(
        tipo_pago='pedido',
        pedido=None,
        cotizacion=None,
        sucursal=sucursal,
        caja=caja,
        empleado=empleado,
        monto=monto,
        monto_recibido=monto,
        vuelto=Decimal('0.00'),
        fecha_pago=timezone.now(),
        metodo_pago=str(metodo_pago),
        estado='confirmado',
        observaciones=observaciones,
    )

    caja.saldo_actual = Decimal(str(caja.saldo_actual)) + monto
    caja.save(update_fields=['saldo_actual'])
    return pago


@transaction.atomic
def registrar_cobro_pedido(*, pedido, caja, empleado, sucursal, lineas, observaciones=''):
    """Registra un cobro de pedido con uno o más métodos de pago.

    ``lineas`` es una lista de diccionarios con ``metodo_pago``, ``monto`` y
    ``monto_recibido``. La suma de los montos debe cubrir exactamente el total
    del pedido. El vuelto se calcula únicamente sobre la parte en efectivo y
    todas las líneas comparten el mismo ``grupo_cobro``.
    """
    lineas = [linea for linea in (lineas or []) if linea]
    if not lineas:
        raise ValidationError('Debe cargar al menos un método de pago.')

    total = _decimal(pedido.monto_total)
    if total <= 0:
        raise ValidationError('El pedido no tiene un total válido para cobrar.')

    if pedido.pago_realizado and pedido.estado in {
        'pagado', 'facturado', 'completado', 'transferencia_en_tramite',
    }:
        raise ValidationError('El pedido ya fue cobrado.')

    if caja.estado != 'abierta':
        raise ValidationError('La caja debe estar abierta para registrar el cobro.')
    sucursal = sucursal or caja.sucursal
    if sucursal and caja.sucursal_id != sucursal.pk:
        raise ValidationError('La caja no pertenece a la sucursal indicada.')

    datos = []
    suma = Decimal('0.00')
    vuelto_total = Decimal('0.00')
    for linea in lineas:
        metodo = str(linea.get('metodo_pago') or 'Efectivo').strip() or 'Efectivo'
        monto = _decimal(linea.get('monto'))
        if monto <= 0:
            raise ValidationError('Cada método de pago debe tener un monto mayor que cero.')

        es_efectivo = metodo.lower() in METODOS_EFECTIVO
        recibido = _decimal(linea.get('monto_recibido')) if es_efectivo else monto
        if es_efectivo:
            if recibido <= 0:
                raise ValidationError('Indique el monto entregado en efectivo.')
            if recibido < monto:
                raise ValidationError(
                    'El monto entregado en efectivo es insuficiente para cubrir esa línea.'
                )
            vuelto = (recibido - monto).quantize(CENTAVO)
        else:
            vuelto = Decimal('0.00')

        datos.append((metodo, monto, recibido, vuelto))
        suma += monto
        vuelto_total += vuelto

    suma = suma.quantize(CENTAVO)
    if suma != total:
        raise ValidationError(
            f'La suma de los métodos de pago ({suma}) debe ser igual al total '
            f'del pedido ({total}).'
        )

    grupo_cobro = uuid.uuid4().hex[:20]
    pagos = []
    for metodo, monto, recibido, vuelto in datos:
        observacion = f'Recibido: {recibido} | Vuelto: {vuelto}'
        if observaciones:
            observacion = f'{observacion} | {observaciones}'
        pagos.append(Pago.objects.create(
            tipo_pago='pedido',
            pedido=pedido,
            cotizacion=None,
            sucursal=sucursal,
            caja=caja,
            empleado=empleado,
            monto=monto,
            monto_recibido=recibido,
            vuelto=vuelto,
            fecha_pago=timezone.now(),
            metodo_pago=metodo,
            estado='confirmado',
            grupo_cobro=grupo_cobro,
            observaciones=observacion,
        ))

    # La señal post_save de Pago ya actualiza el saldo de la caja y confirma el
    # pedido; repetirlo aquí duplicaría el importe en el saldo.
    return {'pagos': pagos, 'grupo_cobro': grupo_cobro, 'vuelto': vuelto_total}


def obtener_ultimo_cobro(pedido):
    """Devuelve un resumen de la última operación de cobro del pedido."""
    pagos = list(pedido.pagos.select_related(
        'caja', 'sucursal', 'empleado',
    ).order_by('id'))
    if not pagos:
        return None

    grupos = [pago.grupo_cobro for pago in pagos if pago.grupo_cobro]
    if grupos:
        ultimo_grupo = grupos[-1]
        pagos = [pago for pago in pagos if pago.grupo_cobro == ultimo_grupo]
    else:
        # Cobros registrados antes de agrupar líneas.
        pagos = [pago for pago in pagos if not pago.grupo_cobro]
    if not pagos:
        return None

    return {
        'pagos': pagos,
        'grupo_cobro': pagos[0].grupo_cobro,
        'fecha': pagos[0].fecha_pago,
        'caja': pagos[0].caja,
        'sucursal': pagos[0].sucursal,
        'empleado': pagos[0].empleado,
        'total': sum((pago.monto for pago in pagos), Decimal('0.00')),
        'recibido': sum((pago.monto_recibido for pago in pagos), Decimal('0.00')),
        'vuelto': sum((pago.vuelto for pago in pagos), Decimal('0.00')),
    }


@transaction.atomic
def cerrar_caja(*, caja: Caja, empleado, monto_real, observaciones='') -> CierreCaja:
    if caja.estado != 'abierta':
        raise ValidationError('La caja ya está cerrada.')

    monto_esperado = Decimal(str(caja.saldo_actual))
    monto_real = Decimal(str(monto_real))
    diferencia = monto_real - monto_esperado

    caja.estado = 'cerrada'
    caja.empleado_actual = empleado
    caja.fecha_cierre = timezone.now()
    caja.saldo_actual = monto_real
    caja.observaciones = observaciones
    caja.save(update_fields=['estado', 'empleado_actual', 'fecha_cierre', 'saldo_actual', 'observaciones', 'updated_at'])

    cierre = CierreCaja.objects.create(
        caja=caja,
        empleado=empleado,
        monto_esperado=monto_esperado,
        monto_real=monto_real,
        diferencia=diferencia,
        observaciones=observaciones,
    )
    return cierre
