# Crea (o actualiza) los accesos directos de Límites IA apuntando a ESTA carpeta.
#   .\crear-accesos.ps1            menú Inicio + abrir al iniciar Windows
#   .\crear-accesos.ps1 -SinInicio sólo el menú Inicio
param([switch]$SinInicio)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$pyw = Join-Path $env:LOCALAPPDATA "Programs\Python\Python313\pythonw.exe"
if (-not (Test-Path $pyw)) {
    $py = (& py -3 -c "import sys; print(sys.executable)").Trim()
    $pyw = Join-Path (Split-Path $py) "pythonw.exe"
}
$target = Join-Path $here "LimitesIA.pyw"
$python = Join-Path (Split-Path $pyw) "python.exe"
& $python (Join-Path $here "limites_ia/brand_icons.py")
function New-Shortcut($path) {
    $sh = New-Object -ComObject WScript.Shell
    $lnk = $sh.CreateShortcut($path)
    $lnk.TargetPath = $pyw
    $lnk.Arguments = '"' + $target + '"'
    $lnk.WorkingDirectory = $here
    $lnk.Description = "Límites de 5 h y semanales de tus cuentas de IA y Coordinador"
    $lnk.IconLocation = "$env:SystemRoot\System32\imageres.dll,109"
    $lnk.Save()
    "Acceso directo: $path"
}
New-Shortcut (Join-Path ([Environment]::GetFolderPath("Programs")) "Límites IA.lnk")
$startup = Join-Path ([Environment]::GetFolderPath("Startup")) "Límites IA.lnk"
if ($SinInicio) { if (Test-Path $startup) { Remove-Item $startup -Force; "Quitado del inicio de Windows." } }
else { New-Shortcut $startup }
