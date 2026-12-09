# Kit montage vidéo pour Claude Code — installation Windows (PowerShell)
# Usage, dans le dossier du kit :
#   powershell -ExecutionPolicy Bypass -File .\install.ps1                      (profil « complet »)
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 -SansExtras          (profil « standard »)
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 -Profil minimal
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 -Composants "ffmpeg,python"
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 -DryRun              (afficher le plan, ne rien modifier)
#
# Amorce vers `video-kit install` (idempotent, vérifié, réversible avec `video-kit rollback`).
# Audit statique et CI Windows effectués ; installation sur machine Windows physique encore NON TESTÉE.
param(
  [switch]$SansExtras,
  [string]$Profil = "",
  [string]$Composants = "",
  [switch]$DryRun,
  [switch]$Force
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Kit = Split-Path -Parent $MyInvocation.MyCommand.Path

function Test-WindowsPreflight {
  param([string]$TargetPath)
  try {
    $lp = Get-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem" -Name "LongPathsEnabled" -ErrorAction SilentlyContinue
    if ($lp -and $lp.LongPathsEnabled -eq 0 -and $TargetPath.Length -gt 120) {
      Write-Warning "Chemin long détecté ($($TargetPath.Length) car.) avec LongPathsEnabled=0 : préférer un dossier court (ex. C:\video-kit)."
    }
  } catch {}
  if ($TargetPath -match "OneDrive") {
    Write-Warning "Dossier dans OneDrive : vérifiez « Toujours conserver sur cet appareil » pour éviter les fichiers verrouillés ou hors-ligne pendant les rendus."
  }
}

function Trouver-Python {
  # `py -3` d'abord : `python` peut n'être qu'un raccourci vers le Microsoft Store (WindowsApps).
  foreach ($c in @(@("py", "-3"), @("python"), @("python3"))) {
    $exe = Get-Command $c[0] -ErrorAction SilentlyContinue
    if (-not $exe -or $exe.Source -like "*WindowsApps*") { continue }
    $testArgs = @($c | Select-Object -Skip 1) + @("-c", "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)")
    & $c[0] @testArgs 2>$null
    if ($LASTEXITCODE -eq 0) { return ,$c }
  }
  return $null
}

Test-WindowsPreflight -TargetPath $Kit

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
if ($Composants) { $opts += @("--composants", $Composants) }
elseif ($SansExtras) { $opts += @("--profil", "standard") }
elseif ($Profil) { $opts += @("--profil", $Profil) }
if ($Force) { $opts += "--force" }
if ($DryRun) { $opts += "--dry-run" }

if (-not $py) { Write-Host "(simulation : video-kit serait lancé avec : $($opts -join ' '))"; exit 0 }

$env:PYTHONPATH = Join-Path $Kit "tools"
$env:PYTHONUTF8 = "1"
$pyArgs = @($py | Select-Object -Skip 1) + @("-m", "video_kit") + $opts
& $py[0] @pyArgs
exit $LASTEXITCODE
