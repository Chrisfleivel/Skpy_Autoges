"""Catálogos del Manual Técnico SIFEN v150 (códigos oficiales)."""

from django.db import models


class TipoDocumento(models.TextChoices):
    """Tipos de DTE soportados en esta fase."""

    FACTURA = "FE", "Factura electrónica"
    AUTOFACTURA = "AFE", "Autofactura electrónica"
    NOTA_CREDITO = "NCE", "Nota de crédito electrónica"
    NOTA_DEBITO = "NDE", "Nota de débito electrónica"
    NOTA_REMISION = "NRE", "Nota de remisión electrónica"


# Mapeo al código SIFEN iTiDE (C002)
TIPO_DOCUMENTO_SIFEN = {
    TipoDocumento.FACTURA: "01",
    TipoDocumento.AUTOFACTURA: "04",
    TipoDocumento.NOTA_CREDITO: "05",
    TipoDocumento.NOTA_DEBITO: "06",
    TipoDocumento.NOTA_REMISION: "07",
}


class EstadoDocumento(models.TextChoices):
    BORRADOR = "BORRADOR", "Borrador"
    GENERADO = "GENERADO", "XML generado"
    FIRMADO = "FIRMADO", "Firmado"
    ENVIADO = "ENVIADO", "Enviado a SIFEN"
    APROBADO = "APROBADO", "Aprobado"
    APROBADO_OBS = "APROBADO_OBS", "Aprobado con observación"
    RECHAZADO = "RECHAZADO", "Rechazado"
    CANCELADO = "CANCELADO", "Cancelado"
    INUTILIZADO = "INUTILIZADO", "Numeración inutilizada"


ESTADOS_APROBADOS = {EstadoDocumento.APROBADO, EstadoDocumento.APROBADO_OBS}
ESTADOS_FINALES = {EstadoDocumento.CANCELADO, EstadoDocumento.INUTILIZADO}
# Estados con número ya consumido y no enviados a SIFEN: se inutilizan.
ESTADOS_NO_ENVIADOS_CON_NUMERO = {
    EstadoDocumento.BORRADOR,
    EstadoDocumento.GENERADO,
    EstadoDocumento.FIRMADO,
}


class TipoEmision(models.IntegerChoices):
    NORMAL = 1, "Normal"
    CONTINGENCIA = 2, "Contingencia"


class TipoTransaccion(models.IntegerChoices):
    VENTA = 1, "Venta de mercadería"
    IMPORTACION = 12, "Importación"


class NaturalezaReceptor(models.IntegerChoices):
    CONTRIBUYENTE = 1, "Contribuyente"
    NO_CONTRIBUYENTE = 2, "No contribuyente"


class NaturalezaVendedor(models.IntegerChoices):
    # SIFEN v150 tiNatVen
    NO_CONTRIBUYENTE = 1, "No contribuyente"
    EXTRANJERO = 2, "Extranjero"


class TipoContribuyente(models.IntegerChoices):
    PERSONA_FISICA = 1, "Persona física"
    PERSONA_JURIDICA = 2, "Persona jurídica"


class MonedaSifen(models.TextChoices):
    PYG = "PYG", "Guaraní"
    USD = "USD", "Dólar americano"


class CondicionOperacion(models.IntegerChoices):
    CONTADO = 1, "Contado"
    CREDITO = 2, "Crédito"


class TipoDocumentoIdentidad(models.IntegerChoices):
    CEDULA = 1, "Cédula paraguaya"
    PASAPORTE = 2, "Pasaporte"
    CEDULA_EXTRANJERA = 3, "Cédula extranjera"
    CARNET_RESIDENCIA = 4, "Carnet de residencia"
    INNOMINADO = 5, "Innominado"
    TARJETA_DIPLOMATICA = 6, "Tarjeta diplomática"
    OTRO = 9, "Otro"


class MotivoNotaCredito(models.IntegerChoices):
    # Códigos SIFEN v150 (iMotEmi / dDesMotEmi) - compartidos por NC y ND
    DEVOLUCION_AJUSTE_PRECIOS = 1, "Devolución y Ajuste de precios"
    DEVOLUCION = 2, "Devolución"
    DESCUENTO = 3, "Descuento"
    BONIFICACION = 4, "Bonificación"
    CREDITO_INCOBRABLE = 5, "Crédito incobrable"
    RECUPERO_COSTO = 6, "Recupero de costo"
    RECUPERO_GASTO = 7, "Recupero de gasto"
    AJUSTE_PRECIO = 8, "Ajuste de precio"


MOTIVO_NOTA_DESC_SIFEN = {
    1: "Devolución y Ajuste de precios",
    2: "Devolución",
    3: "Descuento",
    4: "Bonificación",
    5: "Crédito incobrable",
    6: "Recupero de costo",
    7: "Recupero de gasto",
    8: "Ajuste de precio",
}

# Alias de compatibilidad
MOTIVO_NC_DESC_SIFEN = MOTIVO_NOTA_DESC_SIFEN


class MotivoNotaDebito(models.IntegerChoices):
    # SIFEN v150 usa el mismo catálogo iMotEmi (1-8) para NC y ND.
    DEVOLUCION_AJUSTE_PRECIOS = 1, "Devolución y Ajuste de precios"
    DEVOLUCION = 2, "Devolución"
    DESCUENTO = 3, "Descuento"
    BONIFICACION = 4, "Bonificación"
    CREDITO_INCOBRABLE = 5, "Crédito incobrable"
    RECUPERO_COSTO = 6, "Recupero de costo"
    RECUPERO_GASTO = 7, "Recupero de gasto"
    AJUSTE_PRECIO = 8, "Ajuste de precio"


class MotivoRemision(models.IntegerChoices):
    # Catálogo SIFEN v150 tiMotivTras / tdDMotivTras
    TRASLADO_VENTA = 1, "Traslado por ventas"
    TRASLADO_CONSIGNACION = 2, "Traslado por consignación"
    EXPORTACION = 3, "Exportación"
    TRASLADO_COMPRA = 4, "Traslado por compra"
    IMPORTACION = 5, "Importación"
    TRASLADO_DEVOLUCION = 6, "Traslado por devolución"
    TRASLADO_SUCURSALES = 7, "Traslado entre locales de la empresa"
    TRASLADO_TRANSFORMACION = 8, "Traslado de bienes por transformación"
    TRASLADO_REPARACION = 9, "Traslado de bienes para reparación"
    EMISOR_MOVIL = 10, "Traslado por emisor móvil"
    EXHIBICION = 11, "Exhibición o Demostración"
    FERIAS = 12, "Participación en ferias"
    ENCOMIENDA = 13, "Traslado de encomienda"
    DECOMISO = 14, "Decomiso"
    OTRO = 99, "Otro"


MOTIVO_REMISION_DESC_SIFEN = {
    1: "Traslado por ventas",
    2: "Traslado por consignación",
    3: "Exportación",
    4: "Traslado por compra",
    5: "Importación",
    6: "Traslado por devolución",
    7: "Traslado entre locales de la empresa",
    8: "Traslado de bienes por transformación",
    9: "Traslado de bienes para reparación",
    10: "Traslado por emisor móvil",
    11: "Exhibición o Demostración",
    12: "Participación en ferias",
    13: "Traslado de encomienda",
    14: "Decomiso",
    99: "Otro",
}


class ResponsableRemision(models.IntegerChoices):
    # Catálogo SIFEN v150 tiRespEmiNR / tdDesRespEmiNR
    EMISOR = 1, "Emisor de la factura"
    POSEEDOR = 2, "Poseedor de la factura y bienes"
    TRANSPORTISTA = 3, "Empresa transportista"
    DESPACHANTE = 4, "Despachante de Aduanas"
    AGENTE_TRANSPORTE = 5, "Agente de transporte o intermediario"


RESPONSABLE_REMISION_DESC_SIFEN = {
    1: "Emisor de la factura",
    2: "Poseedor de la factura y bienes",
    3: "Empresa transportista",
    4: "Despachante de Aduanas",
    5: "Agente de transporte o intermediario",
}


class TipoVehiculoTransporte(models.IntegerChoices):
    CAMION = 1, "Camión"
    CAMIONETA = 2, "Camioneta"
    GRUA = 3, "Grúa / portavehículos"
    OTRO = 9, "Otro"


class CondicionTipoCambio(models.IntegerChoices):
    GLOBAL = 1, "Global"
    POR_ITEM = 2, "Por ítem"


class TipoEvento(models.TextChoices):
    CANCELACION = "CANCELACION", "Cancelación"
    INUTILIZACION = "INUTILIZACION", "Inutilización"
    CONFORMIDAD = "CONFORMIDAD", "Conformidad del receptor"
    DISCONFORMIDAD = "DISCONFORMIDAD", "Disconformidad del receptor"
    DESCONOCIMIENTO = "DESCONOCIMIENTO", "Desconocimiento del receptor"


class EstadoEvento(models.TextChoices):
    PENDIENTE = "PENDIENTE", "Pendiente de envío"
    ACEPTADO = "ACEPTADO", "Aceptado por SIFEN"
    RECHAZADO = "RECHAZADO", "Rechazado por SIFEN"


class AmbienteSifen(models.TextChoices):
    TEST = "TEST", "Pruebas"
    PROD = "PROD", "Producción"


class OrigenRespuestaSifen(models.TextChoices):
    SIMULADO = "SIMULADO", "Simulado"
    SIFEN = "SIFEN", "SIFEN real"
