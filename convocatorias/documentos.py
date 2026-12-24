"""Saca el texto de PDF, PDF escaneados y afiches en imagen (OCR con Tesseract en español)."""
from __future__ import annotations

import html
import io
import os
import re
import shutil
import subprocess
import tempfile
import warnings
import zipfile
from pathlib import Path

from .texto import limpiar

PAGINAS_PDF = 6
PAGINAS_OCR = 3
MIN_TEXTO = 120  # un PDF con menos que esto es un escaneo


def ocr(imagen: bytes) -> str:
    if not shutil.which("tesseract"):
        return ""
    from PIL import Image, ImageOps
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(imagen)) as im:
            if min(im.size) < 250:  # íconos y logos
                return ""
            gris = ImageOps.exif_transpose(im).convert("L")
    # Tesseract lee mal la letra chica: los afiches de redes se agrandan.
    factor = min(3.0, max(1.0, 2000 / gris.width))
    if gris.width > 3000:
        factor = 3000 / gris.width
    gris = gris.resize((int(gris.width * factor), int(gris.height * factor)))
    png = io.BytesIO()
    gris.save(png, "PNG")
    r = subprocess.run(["tesseract", "stdin", "stdout", "-l", "spa", "--psm", "3"], input=png.getvalue(),
                       capture_output=True, timeout=90, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    return limpiar(r.stdout.decode("utf-8", "replace"))


def texto_pdf(datos: bytes) -> str:
    from pypdf import PdfReader
    try:
        texto = limpiar(" ".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(datos)).pages[:PAGINAS_PDF]))
    except Exception:  # hay PDF que pypdf no entiende y que igual se pueden dibujar
        texto = ""
    if len(texto) >= MIN_TEXTO or not shutil.which("pdftoppm"):
        return texto
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["pdftoppm", "-r", "170", "-l", str(PAGINAS_OCR), "-scale-to", "2400", "-gray", "-png", "-", f"{d}/p"],
                       input=datos, capture_output=True, timeout=90)
        return limpiar(" ".join(ocr(p.read_bytes()) for p in sorted(Path(d).glob("*.png")))) or texto


def texto_docx(datos: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(datos)) as z:
            if z.getinfo("word/document.xml").file_size > 20_000_000:
                return ""
            xml = z.read("word/document.xml").decode("utf-8", "replace")
    except (KeyError, zipfile.BadZipFile):
        return ""
    return limpiar(html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</w:p>|<w:tab/>|<w:br/>", " ", xml))))


def texto_de(datos: bytes, tipo: str = "") -> str | None:
    """None si no es un PDF, un Word ni una imagen."""
    if datos[:5] == b"%PDF-":
        return texto_pdf(datos)
    if datos[:4] == b"PK\x03\x04":
        return texto_docx(datos)
    if tipo.startswith("image/") and "svg" not in tipo or datos[:3] == b"\xff\xd8\xff" or datos[:4] == b"\x89PNG":
        return ocr(datos)
    return None
