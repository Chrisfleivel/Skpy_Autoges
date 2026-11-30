"""
kude_pdf.py — Generador de KuDE (representación gráfica de documentos
electrónicos SIFEN/SET Paraguay) en PDF, con reportlab.

Sirve para: Factura electrónica, Nota de crédito electrónica, Nota de débito
electrónica, Autofactura, etc. Solo cambia `DocumentoKude.tipo`.

No depende de modelos Django: se alimenta con dataclasses, de modo que se
puede reutilizar desde vistas, tareas Celery, comandos de management, etc.
Los precios unitarios se consideran CON IVA incluido (norma paraguaya):
IVA 10% = total / 11  —  IVA 5% = total / 21.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Sequence

import qrcode
from qrcode.constants import ERROR_CORRECT_M
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

Numero = int | float | str | Decimal


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------
def _dec(valor: Numero) -> Decimal:
    return valor if isinstance(valor, Decimal) else Decimal(str(valor))


def _redondear(valor: Decimal, decimales: int) -> Decimal:
    return valor.quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP)


def formato_numero(valor: Numero, decimales: int = 0) -> str:
    """726000 -> '726.000'  |  1234.5 (2 dec.) -> '1.234,50'"""
    texto = f"{_redondear(_dec(valor), decimales):,.{decimales}f}"
    return texto.translate(str.maketrans(",.", ".,"))


def _fecha(valor: date | datetime | str, con_hora: bool) -> str:
    if isinstance(valor, datetime):
        return valor.strftime("%d/%m/%Y %H:%M:%S" if con_hora else "%d/%m/%Y")
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y 00:00:00" if con_hora else "%d/%m/%Y")
    return str(valor)


def _cantidad(valor: Decimal) -> str:
    if valor == valor.to_integral_value():
        return str(int(valor))
    return formato_numero(valor, 2).rstrip("0").rstrip(",")


# --------------------------------------------------------------------------
# Datos de entrada
# --------------------------------------------------------------------------
@dataclass
class Emisor:
    razon_social: str
    ruc: str
    timbrado: str
    inicio_vigencia: date | datetime | str
    actividades_economicas: Sequence[str] = ()
    direccion: str = ""
    telefono: str = ""
    email: str = ""
    logo: str | Path | bytes | None = None  # ruta o bytes (png/jpg/webp)


@dataclass
class Receptor:
    razon_social: str
    documento: str  # RUC / CI / pasaporte
    direccion: str = ""
    telefono: str = ""


@dataclass
class ItemKude:
    codigo: str
    descripcion: str
    precio_unitario: Numero  # IVA incluido
    cantidad: Numero = 1
    tasa_iva: int = 10  # 0 = exenta, 5, 10

    def __post_init__(self) -> None:
        if self.tasa_iva not in (0, 5, 10):
            raise ValueError("tasa_iva debe ser 0, 5 o 10")
        self.precio_unitario = _dec(self.precio_unitario)
        self.cantidad = _dec(self.cantidad)

    @property
    def total(self) -> Decimal:
        return self.precio_unitario * self.cantidad


@dataclass
class Totales:
    exentas: Decimal
    gravadas5: Decimal
    gravadas10: Decimal
    total_operacion: Decimal
    total_local: Decimal
    iva5: Decimal
    iva10: Decimal
    total_iva: Decimal


@dataclass
class DocumentoKude:
    tipo: str  # "Nota de crédito electrónica", "Factura electrónica", ...
    numero: str  # "001-002-0034015"
    fecha_emision: date | datetime | str
    emisor: Emisor
    receptor: Receptor
    items: Sequence[ItemKude]
    cdc: str  # 44 dígitos
    moneda: str = "Guaraní"
    tipo_cambio: Numero | None = None
    tipo_operacion: str = "Mixto (Venta de mercadería y servicios)"
    # CDC de los documentos asociados (p. ej. la factura que anula la NC)
    documentos_asociados: Sequence[str] = ()
    etiqueta_asociado: str = "Factura electrónica relacionada"
    url_consulta: str = "https://ekuatia.set.gov.py/consultas"
    qr_url: str | None = None  # usar el dCarQR del XML firmado
    leyendas: Sequence[str] = (
        "Si su documento electrónico presenta algún error puede solicitar la "
        "modificación dentro de las 72 horas siguientes de la emisión de este "
        "comprobante.",
    )
    decimales: int | None = None  # None = 0 para Guaraní, 2 para otras monedas
    #: Totales ya calculados por el emisor (p. ej. el registro de la factura).
    #: Si se indica, ``totales()`` lo devuelve tal cual: el documento impreso
    #: respeta el importe registrado aunque la suma de los ítems difiera en
    #: centavos por redondeos.
    totales_override: Totales | None = None
    #: Marca de ambiente de pruebas/simulación en la representación gráfica.
    simulado: bool = False

    def __post_init__(self) -> None:
        if self.decimales is None:
            es_gs = self.moneda.lower() in {"guaraní", "guarani", "pyg", "gs"}
            self.decimales = 0 if es_gs else 2
        if self.tipo_cambio not in (None, ""):
            self.tipo_cambio = _dec(self.tipo_cambio)

    def totales(self) -> Totales:
        if self.totales_override is not None:
            return self.totales_override
        d = self.decimales
        exentas = sum((i.total for i in self.items if i.tasa_iva == 0), Decimal(0))
        g5 = sum((i.total for i in self.items if i.tasa_iva == 5), Decimal(0))
        g10 = sum((i.total for i in self.items if i.tasa_iva == 10), Decimal(0))
        total = exentas + g5 + g10
        iva5 = _redondear(g5 / Decimal(21), d)
        iva10 = _redondear(g10 / Decimal(11), d)
        local = total * self.tipo_cambio if self.tipo_cambio else total
        return Totales(
            exentas=exentas, gravadas5=g5, gravadas10=g10,
            total_operacion=total, total_local=_redondear(local, 0),
            iva5=iva5, iva10=iva10, total_iva=iva5 + iva10,
        )


# --------------------------------------------------------------------------
# Renderizado
# --------------------------------------------------------------------------
PAGE_W, PAGE_H = A4
REG, BOLD = "Helvetica", "Helvetica-Bold"


class KudePDF:
    # Columna de código más ancha: el VIN de los vehículos tiene 17 caracteres.
    COL_W = (78, 215, 65, 55, 55, 55, 60)
    COL_TITULOS = ("Código", "Descripción", "Precio unitario", "Cantidad",
                   "Exentas", "5%", "10%")
    FS, LH = 7, 8.6

    # (top, alto) en puntos, medidos desde el borde superior de la hoja
    HEADER = (18, 159)
    INFO = (183, 84)
    ITEMS_TOP, ITEMS_HDR = 273, 17
    TOTALES = (632, 52)
    PIE = (688, 126)

    def __init__(
        self,
        documento: DocumentoKude,
        *,
        modo_borrador: bool = False,
        simulado: bool = False,
    ) -> None:
        self.doc = documento
        # Modo borrador: sin CDC ni QR. Se usa para pedidos que ya se
        # facturaron antes de la numeración fiscal: no hay registro en el
        # libro, así que el documento no es un comprobante válido.
        self.modo_borrador = modo_borrador
        # Cuando el backend SIFEN es simulado/pruebas, el KuDE debe advertir
        # claramente que no tiene validez fiscal.
        self.simulado = simulado or bool(getattr(documento, "simulado", False))
        self.W = sum(self.COL_W)
        self.M = (PAGE_W - self.W) / 2
        self.col_x = [self.M]
        for w in self.COL_W:
            self.col_x.append(self.col_x[-1] + w)
        self.body_h = self.TOTALES[0] - 6 - self.ITEMS_TOP - self.ITEMS_HDR

    # ---- API pública ------------------------------------------------------
    def render(self) -> bytes:
        buf = io.BytesIO()
        c = Canvas(buf, pagesize=A4)
        c.setTitle(f"{self.doc.tipo} {self.doc.numero}")
        c.setAuthor(self.doc.emisor.razon_social)
        paginas = self._paginar()
        for n, filas in enumerate(paginas, 1):
            self._encabezado(c)
            self._info(c)
            self._items(c, filas)
            if n == len(paginas):
                self._totales(c)
            self._pie(c)
            if self.simulado:
                self._marca_agua(c)
            c.setFont(REG, 8)
            c.drawRightString(self.M + self.W, 16, f"{n}/{len(paginas)}")
            c.showPage()
        c.save()
        return buf.getvalue()

    def save(self, ruta: str | Path) -> Path:
        ruta = Path(ruta)
        ruta.write_bytes(self.render())
        return ruta

    def to_response(self, filename: str = "documento.pdf", inline: bool = True):
        """HttpResponse de Django (import diferido: la clase no exige Django)."""
        from django.http import HttpResponse

        resp = HttpResponse(self.render(), content_type="application/pdf")
        disp = "inline" if inline else "attachment"
        resp["Content-Disposition"] = f'{disp}; filename="{filename}"'
        return resp

    # ---- helpers de dibujo --------------------------------------------------
    @staticmethod
    def _y(top: float) -> float:
        return PAGE_H - top

    def _caja(self, c: Canvas, top: float, alto: float) -> None:
        c.setLineWidth(0.8)
        c.roundRect(self.M, self._y(top) - alto, self.W, alto, 3)

    def _kv(self, c: Canvas, x: float, y: float, etiqueta: str, valor: str,
            size: float = 7.5, max_w: float | None = None) -> None:
        c.setFont(BOLD, size)
        c.drawString(x, y, etiqueta)
        ancho = stringWidth(etiqueta + " ", BOLD, size)
        valor = str(valor)
        if max_w:
            limite = max_w - ancho
            while valor and stringWidth(valor + "...", REG, size) > limite:
                valor = valor[:-1]
            if valor:
                valor += "..."
        c.setFont(REG, size)
        c.drawString(x + ancho, y, valor)

    @staticmethod
    def _imagen(c: Canvas, origen, x, y, w, h) -> None:
        src = io.BytesIO(origen) if isinstance(origen, (bytes, bytearray)) else str(origen)
        c.drawImage(ImageReader(src), x, y, w, h, preserveAspectRatio=True,
                    anchor="c", mask="auto")

    # ---- bloques ----------------------------------------------------------
    def _encabezado(self, c: Canvas) -> None:
        e, top = self.doc.emisor, self.HEADER[0]
        self._caja(c, top, self.HEADER[1])
        x = self.M + 8
        if e.logo:
            self._imagen(c, e.logo, self.M + 6, self._y(top) - 70, 62, 62)
            x = self.M + 76
        x_der = self.M + self.W - 170

        y = self._y(top) - 14
        c.setFont(BOLD, 8.5)
        c.drawString(x, y, f"KuDE de {self.doc.tipo}")
        y -= 14
        c.setFont(REG, 8.5)
        c.drawString(x, y, e.razon_social)
        y -= 10
        c.setFont(REG, 6)
        lineas = [ln for a in e.actividades_economicas
                  for ln in simpleSplit(a, REG, 6, x_der - x - 8)]
        for ln in lineas[:13]:
            c.drawString(x, y, ln)
            y -= 7
        y -= 4
        c.setFont(REG, 8.5)
        for txt in (e.direccion,
                    f"Teléfono: {e.telefono}" if e.telefono else "",
                    f"Correo: {e.email}" if e.email else ""):
            if txt:
                c.drawString(x, y, txt)
                y -= 12.5

        yy = self._y(top) - 14
        for etq, val in (("RUC:", e.ruc), ("Timbrado N°:", e.timbrado),
                         ("Inicio de vigencia:", _fecha(e.inicio_vigencia, False))):
            self._kv(c, x_der, yy, etq, val, 8.5)
            yy -= 12.5
        c.setFont(BOLD, 8.5)
        c.drawString(x_der, yy, self.doc.tipo)
        yy -= 12.5
        self._kv(c, x_der, yy, "N°:", self.doc.numero, 8.5)

    def _info(self, c: Canvas) -> None:
        d, r = self.doc, self.doc.receptor
        top, alto = self.INFO
        self._caja(c, top, alto)
        x1, x2 = self.M + 8, self.M + self.W * 0.5
        mw1, mw2 = x2 - x1 - 8, self.M + self.W - x2 - 8
        y = self._y(top) - 13
        izq = (("Fecha y hora de emisión:", _fecha(d.fecha_emision, True)),
               ("RUC/documento de identidad:", r.documento),
               ("Dirección:", r.direccion),
               ("Teléfono:", r.telefono))
        der = (("Moneda:", d.moneda),
               ("Nombre o razón social:", r.razon_social),
               ("Tipo de cambio:",
                formato_numero(d.tipo_cambio, 2) if d.tipo_cambio else ""),
               ("Tipo de operación:", d.tipo_operacion))
        for i, ((e1, v1), (e2, v2)) in enumerate(zip(izq, der)):
            yy = y - i * 12.5
            self._kv(c, x1, yy, e1, v1, max_w=mw1)
            self._kv(c, x2, yy, e2, v2, max_w=mw2)
        if d.documentos_asociados:
            yy = y - 4 * 12.5
            c.setFont(BOLD, 7.5)
            c.drawString(x1, yy, f"{d.etiqueta_asociado}:")
            c.setFont(REG, 7)
            for cdc in d.documentos_asociados[:2]:
                yy -= 11.5
                c.drawString(x1 + 4, yy, cdc)

    def _paginar(self) -> list[list[tuple[ItemKude, list[str], float]]]:
        ancho = self.COL_W[1] - 8
        paginas: list[list] = [[]]
        usado = 0.0
        for it in self.doc.items:
            lineas = simpleSplit(it.descripcion, REG, self.FS, ancho) or [""]
            alto = len(lineas) * self.LH + 4
            if usado + alto > self.body_h - 4 and paginas[-1]:
                paginas.append([])
                usado = 0.0
            paginas[-1].append((it, lineas, alto))
            usado += alto
        return paginas

    def _items(self, c: Canvas, filas) -> None:
        top, hdr = self.ITEMS_TOP, self.ITEMS_HDR
        y_top = self._y(top)
        alto_total = hdr + self.body_h
        cx, d = self.col_x, self.doc.decimales
        c.setFillGray(0.92)
        c.rect(self.M, y_top - hdr, self.W, hdr, fill=1, stroke=0)
        c.setFillGray(0)
        c.setLineWidth(0.8)
        c.roundRect(self.M, y_top - alto_total, self.W, alto_total, 3)
        c.line(self.M, y_top - hdr, self.M + self.W, y_top - hdr)
        for x in cx[1:-1]:
            c.line(x, y_top, x, y_top - alto_total)

        c.setFont(BOLD, 6.5)
        for i, titulo in enumerate(self.COL_TITULOS):
            c.drawString(cx[i] + 4, y_top - 11.5, titulo)

        y = y_top - hdr - 3
        for it, lineas, alto in filas:
            base = y - self.FS - 1
            c.setFont(REG, self.FS)
            # El código admite el VIN (17 caracteres) en la columna ancha.
            codigo = str(it.codigo)
            c.drawString(cx[0] + 4, base, codigo[:self.COL_W[0] - 4])
            for k, ln in enumerate(lineas):
                c.drawString(cx[1] + 4, base - k * self.LH, ln)
            c.drawRightString(cx[3] - 4, base, formato_numero(it.precio_unitario, d))
            c.drawRightString(cx[4] - 4, base, _cantidad(it.cantidad))
            cols = {0: 5, 5: 6, 10: 7}  # tasa -> columna (borde derecho)
            for tasa, col in cols.items():
                val = it.total if it.tasa_iva == tasa else Decimal(0)
                c.drawRightString(cx[col] - 4, base,
                                  formato_numero(val, d) if val else "0")
            y -= alto

    def _totales(self, c: Canvas) -> None:
        top, alto = self.TOTALES
        self._caja(c, top, alto)
        t, d, cx, M, W = self.doc.totales(), self.doc.decimales, self.col_x, self.M, self.W
        f = lambda v: formato_numero(v, d)  # noqa: E731
        y = self._y(top) - 11
        c.setFont(BOLD, 7.5)
        c.drawString(M + 8, y, "SUBTOTAL")
        c.setFont(REG, 7.5)
        for col, val in ((5, t.exentas), (6, t.gravadas5), (7, t.gravadas10)):
            c.drawRightString(cx[col] - 4, y, f(val))
        y -= 11.5
        c.setFont(BOLD, 7.5)
        c.drawString(M + 8, y, "TOTAL DE LA OPERACIÓN")
        c.setFont(REG, 7.5)
        c.drawRightString(cx[7] - 4, y, f(t.total_operacion))
        y -= 11.5
        c.setFont(BOLD, 7.5)
        c.drawString(M + 8, y, "TOTAL EN GUARANÍES")
        c.setFont(REG, 7.5)
        c.drawRightString(cx[7] - 4, y, formato_numero(t.total_local, 0))
        y -= 11.5
        c.setFont(BOLD, 7.5)
        c.drawString(M + 8, y, "LIQUIDACIÓN IVA")
        c.drawString(M + W * 0.24, y, "5%")
        c.drawString(M + W * 0.50, y, "10%")
        c.drawString(M + W * 0.70, y, "TOTAL IVA")
        c.setFont(REG, 7.5)
        c.drawRightString(M + W * 0.46, y, f(t.iva5))
        c.drawRightString(M + W * 0.66, y, f(t.iva10))
        c.drawRightString(cx[7] - 4, y, f(t.total_iva))

    def _qr(self) -> ImageReader:
        d = self.doc
        url = d.qr_url or f"{d.url_consulta}?nVersion=150&Id={d.cdc}"
        qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=6, border=0)
        qr.add_data(url)
        qr.make(fit=True)
        buf = io.BytesIO()
        qr.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
        buf.seek(0)
        return ImageReader(buf)

    def _pie(self, c: Canvas) -> None:
        d = self.doc
        top, alto = self.PIE
        self._caja(c, top, alto)
        x = self.M + 130
        if not self.modo_borrador and d.cdc:
            c.drawImage(self._qr(), self.M + 14, self._y(top) - 10 - 90, 90, 90)
            y = self._y(top) - 24
            c.setFont(REG, 9.5)
            c.drawString(x, y, f"Consulte la validez de esta {d.tipo} con el número "
                               "de CDC impreso abajo en:")
            c.drawString(x, y - 14, d.url_consulta)
            cdc = " ".join(d.cdc[i:i + 4] for i in range(0, len(d.cdc), 4))
            c.setFont(REG, 12.5)
            c.drawString(x, y - 38, cdc)
        else:
            # Borrador (pedido sin numeración fiscal): sin QR ni CDC.
            cdc = " ".join(d.cdc[i:i + 4] for i in range(0, len(d.cdc), 4))
            if not cdc:
                cdc = "N° de CDC: sin asignar" + (
                    " (borrador)" if self.modo_borrador else "")
            c.setFont(REG, 12.5)
            c.drawString(x, self._y(top) - 38, cdc)
        c.setFont(REG, 6.5)
        c.drawString(x, self._y(top) - 52, "ESTE DOCUMENTO ES UNA REPRESENTACIÓN GRÁFICA "
                                           "DE UN DOCUMENTO ELECTRÓNICO (XML)")
        c.setFont(REG, 6)
        # Las leyendas se dividen en varias líneas: el recuadro es fijo y
        # la descarga debe leerse bien aunque lleve texto largo.
        ancho_max = self.W - 16
        leyendas = list(d.leyendas)
        if self.simulado:
            leyendas.insert(0, "AMBIENTE DE PRUEBAS - DOCUMENTO SIN VALIDEZ FISCAL.")
        partes = []
        for ley in leyendas:
            partes += simpleSplit(ley, REG, 6, ancho_max) or [ley]
        yy = self._y(top) - alto + 8 + 8 * (len(partes) - 1)
        for ln in partes:
            c.drawString(self.M + 8, yy, ln)
            yy -= 8

    def _marca_agua(self, c: Canvas) -> None:
        """Marca de agua diagonal para documentos de prueba/simulación."""
        c.saveState()
        try:
            c.setFillColorRGB(0.85, 0.1, 0.1, alpha=0.18)
        except TypeError:
            # Compatibilidad con reportlab sin alpha en setFillColorRGB.
            c.setFillGray(0.75)
        c.translate(PAGE_W / 2, PAGE_H / 2)
        c.rotate(45)
        c.setFont(BOLD, 46)
        c.drawCentredString(0, 20, "SIN VALIDEZ FISCAL")
        c.setFont(BOLD, 24)
        c.drawCentredString(0, -20, "AMBIENTE DE PRUEBAS")
        c.restoreState()
        # Banner superior visible
        c.saveState()
        c.setFillColorRGB(0.85, 0.1, 0.1)
        c.rect(0, PAGE_H - 18, PAGE_W, 18, fill=1, stroke=0)
        c.setFillColorRGB(1, 1, 1)
        c.setFont(BOLD, 9)
        c.drawCentredString(PAGE_W / 2, PAGE_H - 13, "AMBIENTE DE PRUEBAS - SIN VALIDEZ FISCAL")
        c.restoreState()


# --------------------------------------------------------------------------
# Prueba rápida: python kude_pdf.py  ->  ejemplo_kude.pdf
# --------------------------------------------------------------------------
if __name__ == "__main__":
    doc = DocumentoKude(
        tipo="Nota de crédito electrónica",
        numero="001-002-0034015",
        fecha_emision=datetime(2023, 8, 16),
        emisor=Emisor(
            razon_social="TUPI RAMOS GENERALES S.A.",
            ruc="80031970-2",
            timbrado="16012519",
            inicio_vigencia=date(2022, 11, 10),
            actividades_economicas=[
                "COMERCIO AL POR MENOR DE OTROS PRODUCTOS EN COMERCIOS NO ESPECIALIZADOS",
                "COMERCIO AL POR MENOR DE EQUIPOS DE TELECOMUNICACIONES",
                "COMERCIO AL POR MENOR DE BICICLETAS",
            ],
            direccion="AVDA. BOGGIANI 7385 Y MUSICOS DEL CHACO",
            telefono="021515941",
            email="tupi.sa@tupisa.com.py",
        ),
        receptor=Receptor("RAMIREZ ROLON, RAQUEL", "3743952-9",
                          "Alejandro sardi707 caso coNcordioa", "0972155184"),
        items=[ItemKude("43043", 'BICI MOTO CALOI ARO 12" AZUL', 726000, 1, 10)],
        cdc="05800319702001002003401522023081611449215129",
        documentos_asociados=["01800319702001010003581322023081218230686314"],
    )
    print(KudePDF(doc).save("ejemplo_kude.pdf"))
