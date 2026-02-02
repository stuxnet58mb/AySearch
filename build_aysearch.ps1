$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
  $python = "python"
}

Get-Process AySearch -ErrorAction SilentlyContinue | Stop-Process -Force
try { & taskkill /IM AySearch.exe /F | Out-Null } catch { }
$distExe = Join-Path $root "dist\AySearch.exe"
if (Test-Path $distExe) {
  try {
    Remove-Item $distExe -Force -ErrorAction Stop
  } catch {
    Start-Sleep -Seconds 1
    Remove-Item $distExe -Force -ErrorAction SilentlyContinue
  }
}

$pythonDll = & $python -c "import sys, pathlib; name=f'python{sys.version_info.major}{sys.version_info.minor}.dll'; candidates=[pathlib.Path(sys.base_prefix)/name, pathlib.Path(sys.base_prefix)/'DLLs'/name, pathlib.Path(sys.executable).parent/name]; print(next((str(p) for p in candidates if p.exists()), ''))"
$pythonDll = $pythonDll.Trim()
$addBinary = @()
if ($pythonDll -and (Test-Path $pythonDll)) {
  $addBinary = @('--add-binary', "${pythonDll};.")
}

& $python -m PyInstaller `
  --noconsole `
  --onefile `
  --noconfirm `
  --clean `
  --name "AySearch" `
  --icon "aysearch.ico" `
  --hidden-import "stream_and_send" `
  --add-data "aysearch.ico;." `
  $addBinary `
  "aysearch_app.py"

Write-Host "Build complete. Output: dist\AySearch\AySearch.exe"