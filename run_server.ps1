param(
    [ValidateRange(1, 65535)][int]$Port = 8000,
    [string]$BindAddress = '0.0.0.0',
    [string]$PythonExecutable = '',
    [switch]$PrepareOnly
)
$ErrorActionPreference = 'Stop'
try {
    Set-Location -LiteralPath $PSScriptRoot
    & (Join-Path $PSScriptRoot 'tools/load_backend_env.ps1') -Path (Join-Path $PSScriptRoot 'backend/.env')
    $env:PYTHONUTF8 = '1'
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $env:PYTHONUNBUFFERED = '1'
    $taskServerPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
    if ($PythonExecutable) {
        $taskServerPython = (Resolve-Path -LiteralPath $PythonExecutable).Path
    }
    if (-not (Test-Path -LiteralPath $taskServerPython -PathType Leaf)) {
        Write-Host 'Preparing a Python environment on this server...'
        & python -m venv (Join-Path $PSScriptRoot '.venv')
        if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12 (recommended) and add it to PATH.' }
    }
    $env:PYTHONPATH = Join-Path $PSScriptRoot 'backend'
    if (-not $env:SMS_MODE) { $env:SMS_MODE = 'disabled' }
    if (-not $env:ALLOWED_ORIGINS) {
        $env:ALLOWED_ORIGINS = "http://127.0.0.1:$Port,http://localhost:$Port"
        Write-Host 'Remote access requires ALLOWED_ORIGINS=http://SERVER_IP:PORT in backend/.env.'
    }
    & $taskServerPython -B (Join-Path $PSScriptRoot 'tools/prepare_backend.py')
    if ($LASTEXITCODE -ne 0) { throw 'Backend dependency preparation failed. See the error above.' }
    & $taskServerPython -B (Join-Path $PSScriptRoot 'tools/provision_tools_runtime.py')
    if ($LASTEXITCODE -ne 0) { throw 'DSH/Bailian/media dependency preparation failed. See the error above.' }
    & $taskServerPython -B (Join-Path $PSScriptRoot 'tools/prepare_video_browser.py')
    if ($LASTEXITCODE -ne 0) { throw 'Video browser preparation failed. See the error above.' }
    $taskServerArguments = @('-B', (Join-Path $PSScriptRoot 'tools/serve_platform.py'), '--host', $BindAddress, '--port', "$Port")
    if ($PrepareOnly) { $taskServerArguments += '--prepare-only' }
    & $taskServerPython @taskServerArguments
    exit $LASTEXITCODE
} catch {
    Write-Host ("Server startup failed: " + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
