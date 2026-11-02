param(
    [ValidateRange(1, 65535)][int]$Port = 8000,
    [switch]$NoBrowser,
    [switch]$SkipStudentBuild,
    [switch]$Check,
    [switch]$PrepareOnly,
    [switch]$Restart
)
$ErrorActionPreference = 'Stop'
try {
    Set-Location -LiteralPath $PSScriptRoot
    & (Join-Path $PSScriptRoot 'tools/load_backend_env.ps1') -Path (Join-Path $PSScriptRoot 'backend/.env')
    $env:PYTHONUTF8 = '1'
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $env:PYTHONUNBUFFERED = '1'
    if (-not $env:DATABASE_URL) { $env:DATABASE_URL = 'sqlite:///./backend/data/jinke.db' }
    if (-not $env:ALLOWED_ORIGINS) { $env:ALLOWED_ORIGINS = "http://127.0.0.1:$Port,http://localhost:$Port" }
    # 安全默认：未显式配置时不启用本机验证码模式。本地调试请在 backend/.env 里写
    # SMS_MODE=development（仅本机回环地址会显示验证码）；对外部署必须 SMS_MODE=provider 或 disabled。
    if (-not $env:SMS_MODE) { $env:SMS_MODE = 'disabled' }
    $taskPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $taskPython -PathType Leaf)) {
        if ($Check) { throw 'Python 环境缺失。请双击 start_platform.cmd 完成首次准备。' }
        Write-Host '正在准备本项目的 Python 环境…'
        & python -m venv (Join-Path $PSScriptRoot '.venv')
        if ($LASTEXITCODE -ne 0) { throw '需要 Python 3.11 或更新版本才能准备本项目。' }
    }
    $taskArguments = @('-B', (Join-Path $PSScriptRoot 'tools/start_platform.py'), '--port', "$Port")
    if ($NoBrowser) { $taskArguments += '--no-browser' }
    if ($SkipStudentBuild) { $taskArguments += '--skip-student-build' }
    if ($Check) { $taskArguments += '--check' }
    if ($PrepareOnly) { $taskArguments += '--prepare-only' }
    if ($Restart) { $taskArguments += '--restart' }
    & $taskPython @taskArguments
    exit $LASTEXITCODE
} catch {
    Write-Host ("启动失败：" + $_.Exception.Message) -ForegroundColor Red
    Write-Host '未停止任何无关服务。请检查上面的提示后重新双击 start_platform.cmd。'
    exit 1
}
