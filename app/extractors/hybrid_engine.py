import io
import logging
import os
from dataclasses import dataclass, field
from typing import List, Optional

logger = logging.getLogger("ocr_service.hybrid_engine")

# Verificar disponibilidad de librerías
try:
    import fitz  # PyMuPDF
    PYMUPDF_AVAILABLE = True
except ImportError:
    PYMUPDF_AVAILABLE = False
    logger.warning("PyMuPDF (fitz) no está disponible en este entorno.")

try:
    import pytesseract
    from PIL import Image, ImageOps
    from app.extractors.tesseract_runtime import is_tesseract_ready
    # Además de la librería, debe existir el ejecutable de Tesseract con los idiomas spa/eng.
    TESSERACT_AVAILABLE = is_tesseract_ready()
except ImportError:
    TESSERACT_AVAILABLE = False
    logger.warning("pytesseract o Pillow no están disponibles en este entorno.")


# Una página con al menos esta cantidad de caracteres alfanuméricos ya trae texto digital (no requiere OCR).
MIN_NATIVE_ALNUM_CHARS = 50
FULL_PAGE_DPI = 300
# Encabezado: franja superior de la hoja, a menor resolución. Alcanza para reconocer el tipo de documento.
HEADER_DPI = int(os.getenv("OCR_HEADER_DPI", "200"))
HEADER_FRACTION = float(os.getenv("OCR_HEADER_FRACTION", "0.3"))

MODE_FULL = "full"
MODE_LIMITED = "limited"
MODE_BATCH = "batch"


@dataclass
class ExtractionOutcome:
    raw_text: str
    page_count: int
    engine: str
    processing_mode: str
    page_texts: List[str] = field(default_factory=list)


def preprocess_image_for_ocr(img: "Image.Image") -> "Image.Image":
    """
    Mejora la calidad de la imagen escaneada para maximizar la tasa de acierto de Tesseract:
    1. Conversión a escala de grises.
    2. Autocontraste suave: atenúa el fondo del papel sin borrar trazos finos de lapicera.
    """
    try:
        gray = img.convert("L")
        return ImageOps.autocontrast(gray, cutoff=1)
    except Exception:
        return img


def _native_text(page) -> str:
    try:
        text = page.get_text("text", sort=True) or ""
    except TypeError:
        text = page.get_text("text") or ""
    return text.strip()


def _run_tesseract(img: "Image.Image") -> str:
    processed = preprocess_image_for_ocr(img)
    # Intento 1: segmentación automática estándar con modelo neuronal LSTM
    text = pytesseract.image_to_string(processed, lang="spa+eng", config="--oem 1 --psm 3").strip()
    # Fallback si extrajo muy pocos caracteres (ej. tablas o bloques densos)
    if len(text) < 25:
        fallback = pytesseract.image_to_string(processed, lang="spa+eng", config="--oem 1 --psm 6").strip()
        if len(fallback) > len(text):
            text = fallback
    return text


def _ocr_page(page, header_only: bool) -> str:
    """OCR de una hoja escaneada: completa a 300 DPI o solo la franja del encabezado."""
    if header_only:
        rect = page.rect
        clip = fitz.Rect(rect.x0, rect.y0, rect.x1, rect.y0 + rect.height * HEADER_FRACTION)
        pix = page.get_pixmap(dpi=HEADER_DPI, clip=clip)
    else:
        pix = page.get_pixmap(dpi=FULL_PAGE_DPI)
    return _run_tesseract(Image.open(io.BytesIO(pix.tobytes("png"))))


def resolve_processing_mode(
    page_count: int,
    full_ocr_page_limit: Optional[int],
    batch_page_threshold: Optional[int],
) -> str:
    # Umbral 0 fuerza el modo lote (lectura de encabezados de todas las hojas).
    if batch_page_threshold is not None and page_count > batch_page_threshold:
        return MODE_BATCH
    if full_ocr_page_limit is not None and page_count > full_ocr_page_limit:
        return MODE_LIMITED
    return MODE_FULL


def _page_ocr_plan(page_idx: int, mode: str, full_ocr_page_limit: Optional[int]) -> Optional[bool]:
    """None = no se aplica OCR; True = solo encabezado; False = hoja completa."""
    if mode == MODE_BATCH:
        return True
    if mode == MODE_LIMITED and full_ocr_page_limit is not None and page_idx >= full_ocr_page_limit:
        return None
    return False


def extract_text_and_pages(
    pdf_bytes: bytes,
    full_ocr_page_limit: Optional[int] = None,
    batch_page_threshold: Optional[int] = None,
) -> ExtractionOutcome:
    """
    Motor híbrido:
    1. PyMuPDF extrae el texto digital de cada hoja (gratis, milisegundos).
    2. Las hojas escaneadas (sin texto digital) pasan por Tesseract según el modo:
       - full: todas las hojas completas a 300 DPI.
       - limited: solo las primeras `full_ocr_page_limit` hojas (tipo, paciente y fecha suelen estar ahí).
       - batch: lote grande; de cada hoja solo se lee el encabezado, para sugerir cómo separarlo.
    """
    if not PYMUPDF_AVAILABLE:
        raise RuntimeError("PyMuPDF no está instalado para procesar archivos PDF.")

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page_count = len(doc)
    mode = resolve_processing_mode(page_count, full_ocr_page_limit, batch_page_threshold)
    page_texts: List[str] = []
    has_raster_page = False

    for page_idx in range(page_count):
        page = doc[page_idx]
        native = _native_text(page)
        if sum(1 for ch in native if ch.isalnum()) >= MIN_NATIVE_ALNUM_CHARS:
            page_texts.append(native)
            continue

        has_raster_page = True
        header_only = _page_ocr_plan(page_idx, mode, full_ocr_page_limit)
        if header_only is None or not TESSERACT_AVAILABLE:
            page_texts.append(native)
            continue

        try:
            text = _ocr_page(page, header_only)
            logger.info(
                f"Hoja {page_idx + 1}/{page_count} OCR ({'encabezado' if header_only else 'completa'}): "
                f"{len(text)} caracteres"
            )
            page_texts.append(text)
        except Exception as ocr_err:
            logger.warning(f"No se pudo ejecutar OCR en la hoja {page_idx + 1}: {ocr_err}")
            page_texts.append(native)

    doc.close()
    engine = "python_tesseract_ocr" if has_raster_page else "python_pymupdf_native"
    raw_text = "\n\n".join(text for text in page_texts if text)
    return ExtractionOutcome(
        raw_text=raw_text,
        page_count=page_count,
        engine=engine,
        processing_mode=mode,
        page_texts=page_texts,
    )
