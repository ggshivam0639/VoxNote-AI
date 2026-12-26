param(
    [switch]$Reload,
    [switch]$Desktop
)

$Root = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Error "Virtual environment python not found at $VenvPython. Run: py -3.12 -m venv .venv"
    exit 1
}

if ($Desktop) {
    Start-Process -FilePath "powershell.exe" -ArgumentList @(
        "-NoExit",
        "-ExecutionPolicy", "Bypass",
        "-File", (Join-Path $Root "run-desktop.ps1")
    )
}

Set-Location (Join-Path $Root "backend")
$UvicornArgs = @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000")
if ($Reload) {
    $UvicornArgs += "--reload"
}
& $VenvPython @UvicornArgs
