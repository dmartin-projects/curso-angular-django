"""Lectura del ticket: texto con Tesseract (imágenes) o la capa de texto del PDF.

Todo es local y gratis. Se ejecuta en el worker de la cola "ocr" (CPU), nunca en la petición.
"""

import io
from dataclasses import dataclass

import pypdfium2 as pdfium
import pytesseract
from PIL import Image, ImageOps

MIN_CARACTERES = 40  # por debajo, el OCR no ha leído nada útil
LADO_MINIMO = 1500  # Tesseract lee mal el texto pequeño: se amplía la imagen
# Techos de lo que FABRICAMOS nosotros: MAX_IMAGE_PIXELS de Pillow mira el archivo subido, no la imagen ampliada ni
# la página renderizada. Sin ellos, un PNG de 50 × 50.000 px (unos KB, 2,5 megapíxeles: pasa todos los controles) se
# ampliaría ×30 hasta 1500 × 1.500.000 px (más de 2 GB en memoria), y un PDF con una página de 5 × 5 metros
# renderizado a 200 ppp, igual. El worker moriría por memoria y, con reject_on_worker_lost, el mensaje volvería a la cola
FACTOR_MAXIMO = 4
MAX_PIXELES = 40_000_000  # 40 megapíxeles en escala de grises: 40 MB, de sobra para un ticket a 300 ppp
MAX_LADO_PDF = 6000  # px de la página renderizada (un A4 a 200 ppp son 1654 × 2339)


@dataclass
class Lectura:
    texto: str
    imagen_png: bytes  # la imagen que se ha leído (por si hay que enviársela a la IA)

    @property
    def es_util(self) -> bool:
        return len(self.texto.strip()) >= MIN_CARACTERES


def _preparar(imagen: Image.Image) -> Image.Image:
    imagen = ImageOps.exif_transpose(imagen)  # fotos del móvil giradas
    imagen = ImageOps.grayscale(imagen)
    imagen = ImageOps.autocontrast(imagen, cutoff=1)
    if (lado := min(imagen.size)) < LADO_MINIMO:
        # Ampliar, pero con techo: como mucho ×4, y nunca más de MAX_PIXELES en total
        factor = min(LADO_MINIMO / lado, FACTOR_MAXIMO, (MAX_PIXELES / (imagen.width * imagen.height)) ** 0.5)
        if factor > 1:
            ancho, alto = round(imagen.width * factor), round(imagen.height * factor)
            imagen = imagen.resize((ancho, alto), Image.Resampling.LANCZOS)
    return imagen


def _escala(pagina) -> float:
    """200 ppp, salvo que la página sea enorme: entonces, la que deja su lado mayor en MAX_LADO_PDF."""
    ancho, alto = pagina.get_size()  # en puntos (1/72 de pulgada)
    return min(200 / 72, MAX_LADO_PDF / max(ancho, alto, 1))


def _png(imagen: Image.Image) -> bytes:
    salida = io.BytesIO()
    imagen.save(salida, format="PNG", optimize=True)
    return salida.getvalue()


def leer_imagen(contenido: bytes) -> Lectura:
    with Image.open(io.BytesIO(contenido)) as original:
        imagen = _preparar(original)
    # --psm 4: una columna de texto de tamaños variables (justo un ticket)
    texto = pytesseract.image_to_string(imagen, lang="spa", config="--psm 4", timeout=60)
    return Lectura(texto=texto, imagen_png=_png(imagen))


def leer_pdf(contenido: bytes) -> Lectura:
    pdf = pdfium.PdfDocument(contenido)
    try:
        pagina = pdf[0]
        texto = pagina.get_textpage().get_text_range()  # ticket electrónico: ya trae texto
        imagen = pagina.render(scale=_escala(pagina)).to_pil()  # 200 ppp, con techo
        if len(texto.strip()) < MIN_CARACTERES:  # PDF escaneado: no hay capa de texto → OCR
            return leer_imagen(_png(imagen))
        return Lectura(texto=texto, imagen_png=_png(imagen))
    finally:
        pdf.close()


def leer(contenido: bytes, tipo: str) -> Lectura:
    return leer_pdf(contenido) if tipo == "application/pdf" else leer_imagen(contenido)
