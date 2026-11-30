param([string]$GameDir = "")
# A jatek-bovitmeny (JimeBridge\JimeBridge.dll) telepitese a jatek BepInEx\plugins mappajaba.
# Ha a BepInEx meg nincs fent, letolti (5.4.23.3, x86, a jatekban ellenorzott verzio) es kicsomagolja.
# -GameDir: a jatek mappaja, ha nem a Steam konyvtaraiban van.

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = $PSScriptRoot
$bepinexUrl = "https://github.com/BepInEx/BepInEx/releases/download/v5.4.23.3/BepInEx_win_x86_5.4.23.3.zip"
$gameFolder = "Journeys in Middle-earth"

function Find-Game {
    if ($GameDir) { return $GameDir }
    $libs = @()
    $steam = (Get-ItemProperty HKCU:\Software\Valve\Steam -ErrorAction SilentlyContinue).SteamPath
    if ($steam) {
        $libs += $steam
        $vdf = Join-Path $steam "steamapps\libraryfolders.vdf"
        if (Test-Path $vdf) {
            $libs += Select-String -Path $vdf -Pattern '"path"\s+"([^"]+)"' | ForEach-Object { $_.Matches[0].Groups[1].Value -replace '\\\\', '\' }
        }
    }
    $libs += "C:\Program Files (x86)\Steam"
    foreach ($lib in $libs) {
        $dir = Join-Path $lib "steamapps\common\$gameFolder"
        if (Test-Path (Join-Path $dir "JiME.exe")) { return $dir }
    }
    return $null
}

function Finish([string]$msg, [string]$color) {
    Write-Host ""
    Write-Host $msg -ForegroundColor $color
    Read-Host "Enter: bezaras" | Out-Null
}

$game = $null
try {
    $game = Find-Game
    if (-not $game) { throw "Nem talalom a jatekot. Add meg kezzel: install_bridge.ps1 -GameDir `"<a jatek mappaja>`"" }
    Write-Host "Jatek: $game"
    if (Get-Process JiME -ErrorAction SilentlyContinue) { throw "A jatek fut. Zard be, es probald ujra." }

    if (Test-Path "$game\BepInEx\core\BepInEx.dll") {
        Write-Host "BepInEx: mar fent van."
    } else {
        Write-Host "BepInEx letoltese: $bepinexUrl"
        $zip = Join-Path $env:TEMP "BepInEx_win_x86_5.4.23.3.zip"
        Invoke-WebRequest $bepinexUrl -OutFile $zip -UseBasicParsing
        Expand-Archive $zip $game -Force
        Remove-Item $zip
        Write-Host "BepInEx: telepitve."
    }

    $dll = Join-Path $root "JimeBridge\JimeBridge.dll"
    $plugins = Join-Path $game "BepInEx\plugins"
    $target = Join-Path $plugins "JimeBridge.dll"
    New-Item -ItemType Directory -Force $plugins | Out-Null
    if ((Test-Path $target) -and (Get-FileHash $target).Hash -eq (Get-FileHash $dll).Hash) {
        Write-Host "JimeBridge.dll: mar a legujabb van fent."
    } else {
        Copy-Item $dll $plugins -Force
        Write-Host "JimeBridge.dll: bemasolva."
    }
    $probe = Join-Path $plugins "JimeProbe.dll"
    if (Test-Path $probe) { Remove-Item $probe; Write-Host "A regi JimeProbe.dll eltavolitva." }

    Finish "Kesz. A kovetkezo jatekinditastol a jatek esemenyeket ir: $game\BepInEx\jime_events" Green
} catch {
    $denied = $_.Exception -is [UnauthorizedAccessException] -or $_.CategoryInfo.Category -eq 'PermissionDenied'
    $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
    if ($denied -and -not $admin) {
        Write-Host "Nincs irasi jog a jatek mappajaban, ujrainditas rendszergazdakent..." -ForegroundColor Yellow
        $argList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
        if ($game) { $argList += " -GameDir `"$game`"" }
        Start-Process powershell -Verb RunAs -ArgumentList $argList
    } else {
        Finish "HIBA: $($_.Exception.Message)" Red
    }
}
