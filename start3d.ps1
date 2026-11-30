param(
    [switch]$Windowed,
    [switch]$Calibrate,
    [string]$File = ""
)
# 3D térkép: a Python adapter (narrator\map_export.py) követi a játékot és írja a data\3d\layout.json-t,
# a Godot nézet (jime3d\) ezt olvassa. -File: felvett játék végállapota követés helyett.

$root = $PSScriptRoot
# a keretprogram gyokere (kozos .venv es .godot-bin): a keret adja at, kulonben ket szinttel feljebb
$base = if ($env:KERET_ROOT) { $env:KERET_ROOT } else { (Resolve-Path "$root\..\..").Path }
$python = Join-Path $base ".venv\Scripts\python.exe"
$godot = Join-Path $base ".godot-bin\Godot_v4.7.2-stable_win64.exe"
if (-not (Test-Path $godot)) {
    Write-Host "Nincs Godot: $godot (lasd README-3D.md)" -ForegroundColor Yellow
    exit 1
}

$exportArgs = @("`"$root\narrator\map_export.py`"")
if ($File) { $exportArgs += @("--file", "`"$File`"") }
Write-Host "Elrendezes-adapter inditasa (data\3d\layout.json)"
Start-Process -FilePath $python -ArgumentList $exportArgs -WorkingDirectory "$root\narrator" -WindowStyle Minimized

$godotArgs = @("--path", "`"$root\jime3d`"", "--")
if (-not $Windowed) { $godotArgs += "--fullscreen" }
if ($Calibrate) { $godotArgs += "--calibrate" }
Write-Host "3D terkep indul. F2 kalibracio, P animacio szunet, F3 3D/2D, Ctrl+Q kilepes"
Start-Process -FilePath $godot -ArgumentList $godotArgs
