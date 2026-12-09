"""Localiza el ejecutable de Tesseract y verifica que tenga los idiomas que usa el OCR."""
import logging
import os
import shutil
from functools import lru_cache
from typing import List, Optional

logger = logging.getLogger("ocr_service.tesseract_runtime")

REQUIRED_LANGUAGES = ("spa", "eng")
# Rutas habituales del instalador de Windows (UB Mannheim).
WINDOWS_DEFAULT_PATHS = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
)


def _resolve_command() -> Optional[str]:
    configured = os.getenv("TESSERACT_CMD", "").strip()
    if configured:
        return configured if os.path.isfile(configured) else None
    on_path = shutil.which("tesseract")
    if on_path:
        return on_path
    return next((path for path in WINDOWS_DEFAULT_PATHS if os.path.isfile(path)), None)


@lru_cache(maxsize=1)
def tesseract_status() -> dict:
    """Estado del motor OCR: disponible, versión e idiomas faltantes (se calcula una vez)."""
    try:
        import pytesseract
    except ImportError:
        return {"available": False, "reason": "pytesseract no está instalado"}

    command = _resolve_command()
    if not command:
        return {
            "available": False,
            "reason": "No se encontró tesseract.exe. Instalalo o configurá TESSERACT_CMD.",
        }
    pytesseract.pytesseract.tesseract_cmd = command
    try:
        version = str(pytesseract.get_tesseract_version())
        languages: List[str] = pytesseract.get_languages(config="")
    except Exception as err:  # noqa: BLE001 - cualquier fallo deja el OCR deshabilitado
        return {"available": False, "reason": f"Tesseract no responde: {err}"}

    missing = [lang for lang in REQUIRED_LANGUAGES if lang not in languages]
    if missing:
        return {
            "available": False,
            "command": command,
            "version": version,
            "reason": f"Faltan los idiomas de Tesseract: {', '.join(missing)}",
        }
    return {"available": True, "command": command, "version": version}


def is_tesseract_ready() -> bool:
    status = tesseract_status()
    if not status["available"]:
        logger.warning(f"OCR de imágenes deshabilitado: {status['reason']}")
    return status["available"]
