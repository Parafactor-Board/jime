param([switch]$Install)

$ErrorActionPreference = 'Stop'
$game = "C:\Program Files (x86)\Steam\steamapps\common\Journeys in Middle-earth"
$managed = "$game\JiME_Data\Managed"
$core = "$game\BepInEx\core"
$csc = "C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"

Push-Location $PSScriptRoot
try {
    & $csc /noconfig /nologo /target:library /optimize /out:JimeBridge.dll /nostdlib `
        /r:"$managed\mscorlib.dll" /r:"$managed\netstandard.dll" /r:"$managed\System.dll" /r:"$managed\System.Core.dll" `
        /r:"$core\BepInEx.dll" /r:"$core\0Harmony.dll" `
        /r:"$managed\UnityEngine.dll" /r:"$managed\UnityEngine.CoreModule.dll" `
        JimeBridge.cs
    if ($LASTEXITCODE -ne 0) { throw "Forditasi hiba" }
    Write-Host "Leforditva: JimeBridge.dll"

    if ($Install) {
        if (Get-Process JiME -ErrorAction SilentlyContinue) { throw "A jatek fut, zard be telepites elott." }
        $plugins = "$game\BepInEx\plugins"
        New-Item -ItemType Directory -Force $plugins | Out-Null
        Copy-Item JimeBridge.dll $plugins -Force
        $probe = Join-Path $plugins "JimeProbe.dll"
        if (Test-Path $probe) { Remove-Item $probe; Write-Host "JimeProbe.dll eltavolitva" }
        Write-Host "Telepitve: $plugins\JimeBridge.dll"
    }
}
finally { Pop-Location }
