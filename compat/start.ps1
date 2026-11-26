param(
    [ValidateRange(1, 65535)][int]$Port = 3012,
    [ValidateRange(1, 65535)][int]$OriginalPort = 3000,
    [ValidateSet("mock", "live")][string]$Mode
)

$ErrorActionPreference = "Stop"
if ($Port -eq $OriginalPort) { throw "The Python gateway and original frontend need separate ports." }

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    throw "Create the Python environment in room-ai before launching."
}

$frontend = "http://127.0.0.1:$OriginalPort"
try {
    $page = Invoke-WebRequest -Uri $frontend -TimeoutSec 30
} catch {
    throw "Start the original roomie-ai Next.js project at $frontend before launching this gateway."
}
if ($page.Content -notmatch '<title>Roomie') {
    throw "The service at $frontend does not appear to be the original Roomie frontend."
}

if ($PSBoundParameters.ContainsKey("Mode")) {
    $env:ROOM_AI_MODE = $Mode
}
$env:ROOM_AI_ORIGINAL_FRONTEND_PORT = [string]$OriginalPort
Push-Location -LiteralPath $root
try {
    & $python -m uvicorn room_ai.api:app_factory --factory --app-dir backend --host 127.0.0.1 --port $Port
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
