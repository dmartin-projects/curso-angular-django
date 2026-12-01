import io
import shutil

import pytest
from PIL import Image

from tickets import ocr

from .conftest import imagen_ticket

pytestmark = pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract no está instalado")


def test_lee_una_foto_de_ticket():
    lectura = ocr.leer(imagen_ticket(), "image/jpeg")
    assert "MERCADONA" in lectura.texto
    assert "TOTAL" in lectura.texto and "4,85" in lectura.texto
    assert lectura.es_util


def test_pdf_escaneado_sin_capa_de_texto_pasa_por_el_ocr():
    salida = io.BytesIO()
    Image.open(io.BytesIO(imagen_ticket())).save(salida, format="PDF", resolution=150)
    lectura = ocr.leer(salida.getvalue(), "application/pdf")
    assert "MERCADONA" in lectura.texto


def test_imagen_sin_texto_no_es_util_y_conserva_la_imagen_para_la_ia():
    salida = io.BytesIO()
    Image.new("RGB", (400, 600), "white").save(salida, format="PNG")
    lectura = ocr.leer(salida.getvalue(), "image/png")
    assert not lectura.es_util
    assert lectura.imagen_png.startswith(b"\x89PNG")


def test_ampliar_tiene_techo_aunque_la_imagen_sea_una_tira():
    """Un PNG de 50 × 50.000 px (unos KB: pasa MAX_IMAGE_PIXELS) se ampliaba ×30: más de 2 GB antes de Tesseract."""
    from PIL import Image

    from tickets.ocr import FACTOR_MAXIMO, MAX_PIXELES, _preparar

    tira = _preparar(Image.new("L", (50, 50_000), 255))
    assert tira.width * tira.height <= MAX_PIXELES * 1.001
    pequena = _preparar(Image.new("L", (100, 120), 255))
    assert pequena.size == (100 * FACTOR_MAXIMO, 120 * FACTOR_MAXIMO)  # ×4, no ×15
    normal = _preparar(Image.new("L", (1000, 2000), 255))
    assert normal.size == (1500, 3000)  # lo de siempre: el lado menor, a 1500


def test_una_pagina_de_pdf_enorme_se_renderiza_con_techo():
    import pypdfium2 as pdfium

    from tickets.ocr import MAX_LADO_PDF, _escala

    pdf = pdfium.PdfDocument.new()
    try:
        enorme = pdf.new_page(14_400, 14_400)  # 5 × 5 metros: a 200 ppp, 40.000 × 40.000 px
        assert round(14_400 * _escala(enorme)) <= MAX_LADO_PDF
        a4 = pdf.new_page(595, 842)
        assert _escala(a4) == 200 / 72
    finally:
        pdf.close()
