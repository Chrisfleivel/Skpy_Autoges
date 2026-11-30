"""Código de Control (CDC) de 44 dígitos, Manual Técnico SIFEN §10.1.

Helper compartido: lo usa tanto ``Factura.generar_cdc()`` como el DTE.
El CDC se compone localmente (no lo asigna el SIFEN); es determinista si se
reutiliza el mismo ``codigo_seguridad``.
"""

import secrets


def digito_verificador_mod11(base: str) -> int:
    """Dígito verificador módulo 11 (SIFEN, pesos 2-7)."""
    pesos = (2, 3, 4, 5, 6, 7)
    suma = sum(int(ch) * pesos[i % 6] for i, ch in enumerate(reversed(base)))
    resto = suma % 11
    dv = 11 - resto
    return 0 if dv >= 10 else dv


def generar_codigo_seguridad() -> str:
    return f"{secrets.randbelow(10**9):09d}"


def generar_cdc(
    *,
    tipo_documento: str,
    ruc: str,
    dv_ruc: str,
    establecimiento: str,
    punto: str,
    numero: int,
    tipo_contribuyente: int,
    fecha,  # date o datetime
    tipo_emision: int,
    codigo_seguridad: str,
) -> str:
    """Compone el CDC de 44 dígitos.

    ``numero`` es el secuencial interno; el CDC/XML usa los últimos 7 dígitos.
    Si el secuencial supera 9.999.999, la representación de 7 dígitos colisiona:
    la reserva del número debe impedirlo antes de llegar aquí.
    """
    if numero > 9_999_999:
        raise ValueError(
            f"El secuencial {numero} supera 9.999.999; el CDC/XML truncaría a 7 dígitos."
        )
    base = (
        f"{str(tipo_documento).zfill(2)}"
        f"{str(ruc).zfill(8)}"
        f"{str(dv_ruc)}"
        f"{str(establecimiento).zfill(3)[-3:]}"
        f"{str(punto).zfill(3)[-3:]}"
        f"{int(numero):07d}"
        f"{int(tipo_contribuyente)}"
        f"{fecha:%Y%m%d}"
        f"{int(tipo_emision)}"
        f"{str(codigo_seguridad).zfill(9)[-9:]}"
    )
    if len(base) != 43:
        raise ValueError(f"Base de CDC inválida: longitud {len(base)}")
    return base + str(digito_verificador_mod11(base))
