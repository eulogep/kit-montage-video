# Kit montage vidéo pour Claude Code — installation Windows (PowerShell)
# Usage, dans le dossier du kit :
#   powershell -ExecutionPolicy Bypass -File .\install.ps1                      (profil « complet »)
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 -SansExtras          (profil « standard »)
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 -Profil minimal
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 -DryRun              (afficher le plan, ne rien modifier)
#
# Amorce seulement : s'assure que Python 3.9+ est présent (via winget), puis délègue à video-kit
# (idempotent, vérifié, réversible avec `video-kit rollback`). Statut : NON TESTÉ sur une machine Windows réelle
# à la date du 2026-12-08 (voir docs/TEST_REPORT.md).
param(
  [switch]$SansExtras,
  [string]$Profil = "",
  [switch]$DryRun
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Kit = Split-Path -Parent $MyInvocation.MyCommand.Path

function Trouver-Python {
  # `py -3` d'abord : `python` peut n'être qu'un raccourci vers le Microsoft Store.
  foreach ($c in @(@("py", "-3"), @("python"))) {
    $exe = Get-Command $c[0] -ErrorAction SilentlyContinue
    if (-not $exe -or $exe.Source -like "*WindowsApps*") { continue }
    $testArgs = @($c | Select-Object -Skip 1) + @("-c", "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)")
    & $c[0] @testArgs 2>$null
    if ($LASTEXITCODE -eq 0) { return ,$c }
  }
  return $null
}

$py = Trouver-Python
if (-not $py) {
  if ($DryRun) { Write-Host "→ Python absent : il serait installé avec winget (Python.Python.3.13)." }
  elseif (Get-Command winget -ErrorAction SilentlyContinue) {
    Write-Host "==> Installation de Python 3.13 (winget)" -ForegroundColor Magenta
    winget install --id Python.Python.3.13 -e --silent --accept-package-agreements --accept-source-agreements
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
    $py = Trouver-Python
  }
  if (-not $py -and -not $DryRun) {
    Write-Host "✗ Python 3.9+ introuvable. Installer « App Installer » (winget) depuis le Microsoft Store, ou Python depuis python.org, puis relancer." -ForegroundColor Red
    exit 2
  }
}

$opts = @("install")
if ($SansExtras) { $opts += @("--profil", "standard") }
elseif ($Profil) { $opts += @("--profil", $Profil) }
if ($DryRun) { $opts += "--dry-run" }

if (-not $py) { Write-Host "(simulation : video-kit serait lancé avec : $($opts -join ' '))"; exit 0 }

$env:PYTHONPATH = Join-Path $Kit "tools"
$pyArgs = @($py | Select-Object -Skip 1) + @("-m", "video_kit") + $opts
& $py[0] @pyArgs
exit $LASTEXITCODE
