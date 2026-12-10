import os
import logging
from typing import Optional
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Body
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware
from app.extractors.tesseract_runtime import tesseract_status

try:
    from app.models.schemas import ExtractionResponse, ExtractionRequest
    from app.extractors.hybrid_engine import extract_text_and_pages
    from app.pdf_tools.pdf_unlock import InvalidPdfError, PdfPasswordRequiredError, unlock_pdf
except (ImportError, ValueError):
    from models.schemas import ExtractionResponse, ExtractionRequest
    from extractors.hybrid_engine import extract_text_and_pages
    from pdf_tools.pdf_unlock import InvalidPdfError, PdfPasswordRequiredError, unlock_pdf

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("hc_scan_ocr")

app = FastAPI(
    title="HelpScan Salud OCR Microservice",
    description="Microservicio de extracción de texto (capa nativa + OCR Tesseract) de documentos PDF",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health_check():
    return {
        "status": "ok",
        "service": "helpscan-salud-ocr",
        "version": "1.0.0",
        "tesseract": tesseract_status(),
    }


@app.post("/pdf/unlock")
async def unlock_document(file: UploadFile = File(...)):
    """
    Devuelve el PDF sin protección (cifrado con clave de propietario / permisos restringidos)
    para que el backend pueda separar y unir sus hojas. Un PDF sin protección vuelve tal cual.
    La cabecera `X-Pdf-Unlocked` indica si hizo falta desbloquearlo.
    """
    pdf_bytes = await file.read()
    if not pdf_bytes or len(pdf_bytes) < 5:
        raise HTTPException(status_code=400, detail="El archivo PDF está vacío o corrupto")

    try:
        unlocked, changed = unlock_pdf(pdf_bytes)
    except PdfPasswordRequiredError:
        raise HTTPException(
            status_code=422,
            detail={"code": "PDF_PASSWORD_REQUIRED", "message": "El PDF pide contraseña para abrirse"},
        )
    except InvalidPdfError as error:
        raise HTTPException(status_code=400, detail=f"El archivo no es un PDF válido: {error}")

    return Response(
        content=unlocked,
        media_type="application/pdf",
        headers={"X-Pdf-Unlocked": "true" if changed else "false"},
    )


@app.post("/extract", response_model=ExtractionResponse)
async def extract_document(
    file: Optional[UploadFile] = File(None),
    file_path: Optional[str] = Form(None),
    original_name: Optional[str] = Form(None),
    full_ocr_page_limit: Optional[int] = Form(None),
    batch_page_threshold: Optional[int] = Form(None),
    body: Optional[ExtractionRequest] = Body(None),
):
    """
    Extrae el texto plano y la cantidad de páginas de un documento PDF.
    Acepta el archivo por:
    1. HTTP Multipart (subida directa de binario en `file`)
    2. Ruta compartida en disco (`file_path` por formulario o por body JSON)
    Límites opcionales de OCR (hojas escaneadas):
    - `full_ocr_page_limit`: solo las primeras N hojas se leen completas.
    - `batch_page_threshold`: por encima de N hojas es un lote; de cada hoja se lee solo el encabezado.
    """
    pdf_bytes: Optional[bytes] = None
    file_name = original_name or "documento.pdf"

    # Caso 1: Envió archivo binario multipart
    if file is not None:
        file_name = file.filename or file_name
        pdf_bytes = await file.read()
    # Caso 2: Envió ruta por form-data o body JSON
    else:
        target_path = file_path or (body.file_path if body else None)
        if body and body.original_name:
            file_name = body.original_name

        if not target_path:
            raise HTTPException(
                status_code=400,
                detail="Se debe proporcionar un archivo en 'file' o una ruta en 'file_path'",
            )

        if not os.path.isfile(target_path):
            raise HTTPException(
                status_code=404,
                detail=f"El archivo especificado no existe en el sistema de archivos: {target_path}",
            )

        try:
            with open(target_path, "rb") as f:
                pdf_bytes = f.read()
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"No se pudo leer el archivo en disco ({target_path}): {str(e)}",
            )

    if not pdf_bytes or len(pdf_bytes) < 5:
        raise HTTPException(status_code=400, detail="El archivo PDF está vacío o corrupto")

    logger.info(f"Iniciando extracción OCR para '{file_name}' ({len(pdf_bytes)} bytes)...")

    try:
        outcome = extract_text_and_pages(
            pdf_bytes,
            full_ocr_page_limit=full_ocr_page_limit,
            batch_page_threshold=batch_page_threshold,
        )
        logger.info(
            f"Extracción finalizada para '{file_name}': {outcome.page_count} páginas, "
            f"modo={outcome.processing_mode}, motor={outcome.engine}, caracteres={len(outcome.raw_text)}"
        )

        return ExtractionResponse(
            raw_text=outcome.raw_text,
            page_count=outcome.page_count,
            extraction_engine=outcome.engine,
            processing_mode=outcome.processing_mode,
            page_texts=outcome.page_texts,
        )
    except Exception as e:
        logger.error(f"Error procesando '{file_name}': {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Fallo en motor de extracción: {str(e)}")
