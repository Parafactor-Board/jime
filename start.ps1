param(
    [switch]$NoGame,
    [switch]$NoCollector,
    [switch]$Console,
    [string]$SpeechVoice = ""
)

$root = $PSScriptRoot
# a keretprogram gyokere (kozos .venv): a keret adja at, kulonben ket szinttel feljebb
$base = if ($env:KERET_ROOT) { $env:KERET_ROOT } else { (Resolve-Path "$root\..\..").Path }
$python = Join-Path $base ".venv\Scripts\python.exe"
# A hangszerver cime es kulcsa a keretprogram kozos taroloja (userdata\services.json, az indito Szolgaltatasok ablaka).
# A kulcsot a meselo olvassa ki, ide csak a cim kell az ellenorzeshez.
$ttsUrl = "http://127.0.0.1:8020"
try {
    $shared = Get-Content (Join-Path $base "userdata\services.json") -Raw -Encoding UTF8 -ErrorAction Stop | ConvertFrom-Json
    if ($shared.xtts.url) { $ttsUrl = $shared.xtts.url }
} catch {}

Write-Host "Hangszerver ellenorzese: $ttsUrl"
try {
    $health = Invoke-RestMethod -Uri "$ttsUrl/health" -TimeoutSec 5
    Write-Host ("  rendben ({0}), hangok: {1}" -f $health.device, ($health.voices -join ", "))
} catch {
    Write-Host "  NEM ELERHETO - inditsd el a szerveren: docker compose up -d" -ForegroundColor Yellow
}

if (-not $NoCollector) {
    # Windowson a masodik peldany is raul a portra (SO_REUSEADDR), ezert a futo peldanyt meg kell kerdezni
    $running = $false
    try { Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/state" -TimeoutSec 2 | Out-Null; $running = $true } catch {}
    if ($running) {
        Write-Host "Adatgyujto mar fut (http://127.0.0.1:8765/api/state)"
    } else {
        Write-Host "Adatgyujto inditasa rejtve, naplo: collector\collector.log"
        Start-Process -FilePath $python -ArgumentList "-u", "`"$root\collector\jime_collector.py`"" `
            -WorkingDirectory "$root\collector" -WindowStyle Hidden `
            -RedirectStandardOutput "$root\collector\collector.log" -RedirectStandardError "$root\collector\collector.err.log"
    }
}

if (-not $NoGame -and -not (Get-Process JiME -ErrorAction SilentlyContinue)) {
    Write-Host "Jatek inditasa Steamen keresztul"
    Start-Process "steam://rungameid/1003400"
}

Set-Location "$root\narrator"
if ($Console) {
    Write-Host "Meselo indul (parancssor). Kilepes: Ctrl+C"
    if ($SpeechVoice) { & $python jime_narrator.py --speech-voice $SpeechVoice } else { & $python jime_narrator.py }
} else {
    Write-Host "Meselo kezelofelulete indul"
    $pythonw = Join-Path $base ".venv\Scripts\pythonw.exe"
    Start-Process -FilePath $pythonw -ArgumentList "`"$root\narrator\gui.py`"" -WorkingDirectory "$root\narrator"
}
