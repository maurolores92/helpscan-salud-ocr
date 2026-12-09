from typing import List, Optional
from pydantic import BaseModel, Field


class ExtractionRequest(BaseModel):
    file_path: Optional[str] = Field(None, alias="filePath")
    original_name: Optional[str] = Field(None, alias="originalName")
    company_id: Optional[int] = Field(None, alias="companyId")

    class Config:
        populate_by_name = True


class ExtractionResponse(BaseModel):
    """Texto plano del PDF. La clasificación y estructuración la realiza la IA en el backend."""

    rawText: str = Field("", alias="raw_text")
    pageCount: int = Field(1, alias="page_count")
    extractionEngine: str = Field("python_ocr", alias="extraction_engine")
    # full | limited | batch (ver extractors/hybrid_engine.py)
    processingMode: str = Field("full", alias="processing_mode")
    # Texto de cada hoja, en orden (índice 0 = hoja 1). En lotes, solo el encabezado de las hojas escaneadas.
    pageTexts: List[str] = Field(default_factory=list, alias="page_texts")

    class Config:
        populate_by_name = True
