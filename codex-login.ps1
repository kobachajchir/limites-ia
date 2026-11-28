# Login fijo de un workspace de Codex para que Límites IA lo lea siempre en vivo.
#   .\codex-login.ps1 personal    -> ~/.codex-personal  (elegí tu workspace personal en el navegador)
#   .\codex-login.ps1 business    -> ~/.codex-business  (elegí el workspace Business)
param([Parameter(Mandatory = $true)][ValidateSet("personal", "business")][string]$Workspace)
$homeDir = Join-Path $HOME ".codex-$Workspace"
New-Item -ItemType Directory -Force $homeDir | Out-Null
$codex = Get-ChildItem "$env:LOCALAPPDATA\OpenAI\Codex\bin\*\codex.exe" -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1 -ExpandProperty FullName
if (-not $codex) { $codex = (Get-Command codex -ErrorAction SilentlyContinue).Source }
if (-not $codex) { throw "No encuentro codex." }
Write-Host "Se abre el navegador: iniciá sesión y elegí el workspace '$Workspace'." -ForegroundColor Cyan
$old = $env:CODEX_HOME
$env:CODEX_HOME = $homeDir
try { & $codex login } finally { if ($old) { $env:CODEX_HOME = $old } else { Remove-Item Env:CODEX_HOME } }
if (Test-Path (Join-Path $homeDir "auth.json")) { Write-Host "Listo: $homeDir. Límites IA lo va a leer en vivo." -ForegroundColor Green }
