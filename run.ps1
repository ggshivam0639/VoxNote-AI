$VenvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Error "Virtual environment python not found at $VenvPython. Run: py -3.12 -m venv .venv"
    exit 1
}
Set-Location (Join-Path $PSScriptRoot "backend")
& $VenvPython -m uvicorn app.main:app --host 127.0.0.1 --port 8000
