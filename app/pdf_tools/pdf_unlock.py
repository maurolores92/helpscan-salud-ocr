"""
Quita la protección de un PDF (cifrado con clave de propietario y permisos restringidos)
para que el backend pueda separar y unir sus hojas.

pdf-lib, que usa el backend, no descifra: si recibe un PDF protegido copia el contenido
todavía cifrado y las hojas generadas salen en blanco.
"""

import logging

import pymupdf

logger = logging.getLogger("hc_scan_ocr.pdf_unlock")


class PdfPasswordRequiredError(Exception):
    """El PDF pide contraseña para abrirse: no se puede desbloquear sin ella."""


class InvalidPdfError(Exception):
    """El archivo no es un PDF válido."""


def _declares_encryption(document: "pymupdf.Document") -> bool:
    # Con clave de apertura vacía PyMuPDF abre el PDF sin pedir nada y `is_encrypted` es False:
    # el cifrado se detecta por lo que declara el archivo.
    return bool(document.needs_pass or (document.metadata or {}).get("encryption"))


def unlock_pdf(pdf_bytes: bytes) -> tuple[bytes, bool]:
    """
    Devuelve el PDF sin cifrado y si hizo falta desbloquearlo.
    Un PDF sin protección se devuelve tal cual. El contenido y la apariencia de las hojas no cambian;
    una firma digital deja de ser verificable en la copia (cubre los bytes del archivo original).
    """
    try:
        document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as error:  # PyMuPDF lanza distintos tipos según la falla
        raise InvalidPdfError(str(error)) from error

    try:
        if document.needs_pass and not document.authenticate(""):
            raise PdfPasswordRequiredError()
        if not _declares_encryption(document):
            return pdf_bytes, False

        unlocked = document.tobytes(encryption=pymupdf.PDF_ENCRYPT_NONE, garbage=1)
        logger.info(f"PDF desbloqueado ({len(document)} hojas, {len(pdf_bytes)} → {len(unlocked)} bytes)")
        return unlocked, True
    finally:
        document.close()
