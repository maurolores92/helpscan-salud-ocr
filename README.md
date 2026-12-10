# HelpScan Salud OCR Microservice (Python FastAPI)

Microservicio de extracción de texto de PDFs para el backend de HelpScan Salud.
Devuelve **solo texto plano** (`rawText`, `pageCount`, `extractionEngine`); la clasificación del documento
y la estructuración de datos (tipo, título, resumen, atributos) las realiza la IA en el backend.

## Características
1. **Doble Motor Híbrido**:
   - **PyMuPDF (`fitz`)**: extracción nativa de la capa de texto de PDFs digitales (10-30 ms).
   - **Tesseract OCR (spa + eng)**: renderizado a 200 DPI y reconocimiento óptico de caracteres para escaneos sin capa de texto (multifuncionales, fotos de estudios, etc.).
2. **Modos de Ingesta**:
   - `POST /extract` con archivo binario `multipart/form-data` (aislamiento por red HTTP).
   - `POST /extract` con ruta en disco compartido `file_path` (máxima velocidad en Docker con volumen compartido).

## Límites de OCR por pedido

`POST /extract` acepta campos opcionales (form-data):

- `full_ocr_page_limit`: solo las primeras N hojas escaneadas se leen completas (300 DPI).
- `batch_page_threshold`: con más hojas que N, el PDF es un lote y de cada hoja escaneada se lee solo el encabezado
  (franja superior `OCR_HEADER_FRACTION`, default 0.3, a `OCR_HEADER_DPI`, default 200). Con 0 se fuerza el modo lote.

La respuesta incluye `processing_mode` (`full` | `limited` | `batch`) y `page_texts` (texto de cada hoja, en orden).
Las hojas con texto digital nunca pasan por OCR.

## Desbloqueo de PDFs protegidos

`POST /pdf/unlock` (multipart, campo `file`) devuelve el PDF sin cifrado. Lo usa el backend antes de separar o unir hojas:
pdf-lib no descifra, y con un PDF protegido (por ejemplo, documentos firmados con permisos de edición restringidos)
las hojas generadas salían en blanco.

- `200` con el PDF (`application/pdf`). La cabecera `X-Pdf-Unlocked` indica si hizo falta desbloquearlo
  (`false`: el PDF no estaba protegido y vuelve tal cual).
- `422` (`PDF_PASSWORD_REQUIRED`) si el PDF pide contraseña para abrirse.
- `400` si el archivo no es un PDF válido.

El backend trabaja sobre esa copia en memoria: el archivo original guardado no se modifica.

Tests: `venv\Scripts\python.exe -m unittest discover tests`

## Ejecución Local

### Recomendado: Docker (Tesseract incluido)

`pytesseract` es solo un puente: el reconocimiento lo hace el programa **Tesseract** (C++), que no se instala con `pip`.
La imagen Docker del servicio ya lo trae con español e inglés, así que no hay que instalar nada en la PC.

```powershell
# Desde la raíz del proyecto (construye la imagen la primera vez y levanta en http://localhost:8000)
.\ocr-service\start-ocr.ps1

# Reconstruir la imagen (por ejemplo, si cambió requirements.txt o el Dockerfile)
.\ocr-service\start-ocr.ps1 -Rebuild
```

El código de `app/` se monta en el contenedor y se recarga solo al editarlo. `GET /health` informa el estado de
Tesseract (`tesseract.available`).

### Alternativa: venv de Python en Windows (sin Docker)

Requiere instalar Tesseract en la PC (`winget install --id UB-Mannheim.TesseractOCR`, marcando el idioma **Spanish**).
Se busca en el `PATH`, en `C:\Program Files\Tesseract-OCR\tesseract.exe` o en la ruta de `TESSERACT_CMD`.

```powershell
.\ocr-service\start-ocr.ps1 -Local

# O a mano
cd ocr-service
python -m venv venv # solo la primera vez
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

### Linux / macOS
```bash
cd ocr-service
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python3 -m uvicorn app.main:app --reload --port 8000
```

## Ejecución con Docker
```bash
docker build -t helpscan-salud-ocr .
docker run -p 8000:8000 helpscan-salud-ocr
```
