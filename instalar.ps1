param(
    [string]$Python,
    [string]$Destino = (Join-Path $env:LOCALAPPDATA 'LimitesIA'),
    [switch]$Conectar,
    [switch]$Inicio,
    [switch]$NoAbrir
)
$ErrorActionPreference = 'Stop'
if (-not $Python) {
    $Python = & py -3.13 -c 'import sys; print(sys.executable)'
    if ($LASTEXITCODE -ne 0) { throw 'Instalá Python 3.13 o indicá -Python con su ruta completa.' }
}
& $Python -c 'import sys; assert sys.version_info >= (3,13); import PIL, tkinter'
if ($LASTEXITCODE -ne 0) { throw 'Se requiere Python 3.13 y Pillow. Ejecutá python -m pip install -r requirements.txt.' }
$target = [IO.Path]::GetFullPath($Destino)
$source = [IO.Path]::GetFullPath($PSScriptRoot)
if ($target -ne $source) {
    New-Item -ItemType Directory -Path $target -Force | Out-Null
    foreach ($name in @('LimitesIA.pyw','limites_ia','conectar.py','conectar_coordinador.py','codex-login.ps1','requirements.txt')) {
        Copy-Item -LiteralPath (Join-Path $source $name) -Destination $target -Recurse -Force
    }
}
$pyw = Join-Path (Split-Path $Python) 'pythonw.exe'
if (-not (Test-Path -LiteralPath $pyw)) { $pyw = $Python }
$shell = New-Object -ComObject WScript.Shell
$programs = [Environment]::GetFolderPath('Programs')
$shortcut = $shell.CreateShortcut((Join-Path $programs 'Límites IA.lnk'))
$shortcut.TargetPath = $pyw
$shortcut.Arguments = '"' + (Join-Path $target 'LimitesIA.pyw') + '"'
$shortcut.WorkingDirectory = $target
$shortcut.Save()
if ($Inicio) {
    Copy-Item -LiteralPath (Join-Path $programs 'Límites IA.lnk') -Destination ([Environment]::GetFolderPath('Startup')) -Force
}
if ($Conectar) {
    & $Python (Join-Path $target 'conectar.py')
    if ($LASTEXITCODE -ne 0) { throw 'La conexión de agentes terminó con error; revisá su salida.' }
}
if (-not $NoAbrir) { Start-Process -FilePath $pyw -ArgumentList ('"' + (Join-Path $target 'LimitesIA.pyw') + '"') -WindowStyle Hidden }
Write-Host "Instalado en $target. La configuración existente se conserva."
