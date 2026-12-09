# Levanta el microservicio OCR en el puerto 8000.
# Por defecto corre en Docker: la imagen ya trae Tesseract con español e inglés (no hace falta instalar nada en Windows).
# Con -Local usa el venv de Python (requiere Tesseract instalado en la PC; ver README).
param(
  [switch]$Local,
  [switch]$Rebuild
)

$ErrorActionPreference = 'Stop'
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Image = 'helpscan-ocr:dev'
$Container = 'helpscan-ocr'

if ($Local) {
  $VenvPython = Join-Path $ScriptDir 'venv\Scripts\python.exe'
  if (-not (Test-Path $VenvPython)) {
    Write-Error "No se encontró el entorno virtual en '$VenvPython'."
    exit 1
  }
  Push-Location $ScriptDir
  try {
    & $VenvPython -m uvicorn app.main:app --reload --port 8000
  } finally {
    Pop-Location
  }
  exit 0
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  Write-Error 'Docker no está instalado. Instalá Docker Desktop o usá -Local.'
  exit 1
}

$imageExists = docker image ls -q $Image
if ($Rebuild -or -not $imageExists) {
  Write-Host "Construyendo la imagen $Image (incluye Tesseract)..."
  docker build -t $Image $ScriptDir
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

# Reemplaza un contenedor anterior con el mismo nombre.
docker rm -f $Container 2>$null | Out-Null

# El código de app/ se monta desde el repo y uvicorn recarga ante cambios (no hace falta reconstruir).
$AppDir = Join-Path $ScriptDir 'app'
Write-Host "Microservicio OCR en http://localhost:8000 (Ctrl+C para detener)"
docker run --rm --name $Container -p 8000:8000 `
  -v "${AppDir}:/app/app" `
  $Image uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
