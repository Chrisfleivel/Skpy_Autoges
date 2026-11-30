"""
Numeración fiscal de documentos (formato DNIT/SIFEN).

El número de un documento fiscal se compone con cuatro partes:

    AAA-BBB-CCC-DDDDDDDDDD
    |   |   |   └─ Secuencial (10 dígitos, con ceros a la izquierda)
    |   |   └───── Punto de Expedición (3 dígitos)
    |   └───────── Establecimiento (3 dígitos)
    └───────────── Timbrado (3 dígitos)

La parte correlativa (el secuencial) la lleva el `PuntoExpedicion`, que es
la unidad que emite. Este módulo expone la reserva **atómica** de ese
correlativo.

Por qué no se usa ``select_for_update()``
-----------------------------------------
En SQLite (el motor de este proyecto) ``select_for_update()`` es un *no-op
silencioso*: Django lo ignora y la fila no queda bloqueada. El patrón
clásico "bloquear la fila, leer, escribir" sería entonces una carrera
silenciosa entre dos cajeros que facturan a la vez.

La reserva usa en cambio una única sentencia ``UPDATE ... SET n = n + 1``:

* **SQLite**: el write lock (RESERVED) se toma en el UPDATE, así que otro
  escritor no puede intercalarse entre el incremento y la lectura.
* **PostgreSQL**: el row lock bloquea al siguiente transaccionista hasta
  el commit, de modo que cada transacción lee siempre su propio valor.

No hay read-modify-write, entonces no hay ventana de carrera.
"""
from __future__ import annotations

import random
import time

from django.core.exceptions import ValidationError
from django.db import OperationalError, transaction
from django.db.models import F

from .models import PuntoExpedicion

#: Intentos ante un bloqueo transitorio de SQLite ("database is locked").
INTENTOS_BLOQUEO = 8
#: Espera base entre reintentos, en segundos (crece con el intento).
ESPERA_BLOQUEO = 0.3


def componer_numero(timbrado, establecimiento, punto, secuencia, longitud=10):
    """Compone el número fiscal a partir de sus cuatro partes.

    Ejemplo: ``componer_numero('001', '001', '001', 42)`` → ``'001-001-001-0000000042'``.
    """
    return f"{timbrado}-{establecimiento}-{punto}-{str(secuencia).zfill(longitud)}"


def numero_completo(punto_expedicion, secuencia):
    """Compone el número fiscal usando la configuración del punto de expedición."""
    return f"{punto_expedicion.prefijo}-{punto_expedicion.formatear_secuencia(secuencia)}"


def _reintentar_bloqueo(operacion, intentos=INTENTOS_BLOQUEO, espera=ESPERA_BLOQUEO):
    """Repite la operación si SQLite devuelve un bloqueo transitorio.

    El reintento vive **fuera** de la transacción: una transacción que falló
    con "database is locked" ya está abortada y no se puede reintentar
    dentro de ella.

    Cubre los dos errores de bloqueo de SQLite:

    * ``database is locked`` (SQLITE_BUSY): lo maneja el busy handler del
      driver según el ``timeout`` de la conexión.
    * ``database table is locked`` (SQLITE_LOCKED): solo aparece con
      *shared cache*, que es como Django crea la base de datos en memoria de
      los tests. El busy handler no lo cubre, así que el reintento lo hace
      el servicio.
    """
    for intento in range(1, intentos + 1):
        try:
            return operacion()
        except OperationalError as exc:
            bloqueado = 'lock' in str(exc).lower()
            if not bloqueado or intento == intentos:
                raise
            # Espera creciente con un pequeño margen aleatorio para que las
            # transacciones en espera no se vuelvan a chocar de a una.
            time.sleep(espera * intento + random.uniform(0, espera))
    return None  # pragma: no cover - inalcanzable


LIMITE_SECUENCIAL_CDC = 9_999_999


@transaction.atomic
def _reservar_secuencia(punto_id):
    """Incrementa el correlativo y devuelve el número reservado."""
    punto = PuntoExpedicion.objects.get(pk=punto_id)
    if not punto.activo:
        raise ValidationError(
            f'El punto de expedición "{punto.nombre}" está inactivo y no puede emitir documentos.'
        )
    # UPDATE ... SET secuencia_actual = secuencia_actual + 1
    punto.secuencia_actual = F('secuencia_actual') + 1
    punto.save(update_fields=['secuencia_actual'])
    # Dentro de la misma transacción se lee el valor propio.
    punto.refresh_from_db(fields=['secuencia_actual'])
    if punto.secuencia_actual > LIMITE_SECUENCIAL_CDC:
        raise ValidationError(
            f'El secuencial {punto.secuencia_actual} supera {LIMITE_SECUENCIAL_CDC:,} '
            'y el CDC/XML truncaría a 7 dígitos. Configurá un nuevo punto o rango.'
        )
    return punto.secuencia_actual


def reservar_numero(punto_expedicion):
    """Reserva el siguiente correlativo del punto de expedición.

    Devuelve el número de secuencia reservado (1, 2, 3, ...). La reserva
    es atómica: dos llamadas concurrentes sobre el mismo punto nunca
    devuelven el mismo número.

    El correlativo **no se libera** aunque la factura se anule: un número
    emitido nunca se reutiliza (requisito de auditoría de la DNIT).
    """
    punto_id = getattr(punto_expedicion, 'pk', punto_expedicion)
    return _reintentar_bloqueo(lambda: _reservar_secuencia(punto_id))


def _sucursal_de(objeto):
    """Normaliza un objeto que puede ser una Sucursal o un id."""
    if objeto is None:
        return None
    return getattr(objeto, 'pk', objeto)


def resolver_punto_expedicion(*, sucursal=None, empleado=None):
    """Determina el punto de expedición que corresponde a una operación.

    Orden de resolución:

    1. El punto asociado a la ``sucursal`` indicada.
    2. El punto asociado a la sucursal del ``empleado`` (vendedor/cajero).
    3. El único punto de expedición activo del sistema.

    Si ninguna regla aplica se lanza ``ValidationError`` con el detalle de
    lo que hay que configurar.
    """
    puntos = PuntoExpedicion.objects.filter(activo=True).select_related('sucursal', 'empresa')

    sucursal_id = _sucursal_de(sucursal)
    if sucursal_id:
        punto = puntos.filter(sucursal_id=sucursal_id).first()
        if punto is not None:
            return punto

    if empleado is not None:
        sucursal_empleado = _sucursal_de(getattr(empleado, 'sucursal', None))
        if sucursal_empleado:
            punto = puntos.filter(sucursal_id=sucursal_empleado).first()
            if punto is not None:
                return punto

    unicos = list(puntos)
    if len(unicos) == 1:
        return unicos[0]

    if not unicos:
        raise ValidationError(
            'No hay ningún punto de expedición activo. '
            'Configurá uno en Configuración → Puntos de Expedición antes de facturar.'
        )

    nombres = ', '.join(f'{p.nombre} ({p.prefijo})' for p in unicos)
    raise ValidationError(
        'No se pudo determinar el punto de expedición de la factura. '
        f'Hay {len(unicos)} puntos activos ({nombres}); '
        'indicá la sucursal del pedido o dejá un único punto activo.'
    )
