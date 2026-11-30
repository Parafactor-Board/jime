# Windows voices for the narrator (tts_backends.WindowsVoices): one JSON request per stdin line, one JSON answer
# per stdout line. {"cmd":"voices"} lists the installed voices, {"cmd":"say","text","voice","rate","out"} writes a
# 24 kHz 16-bit mono WAV to "out". Runs hidden as long as the narrator; nothing leaves the PC.
Add-Type -AssemblyName System.Speech
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(24000,
    [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)

while ($null -ne ($line = [Console]::In.ReadLine())) {
    try {
        $req = $line | ConvertFrom-Json
        if ($req.cmd -eq "voices") {
            $list = @($synth.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object {
                @{ name = $_.VoiceInfo.Name; culture = $_.VoiceInfo.Culture.Name } })
            $answer = ConvertTo-Json -Compress -Depth 4 -InputObject @{ ok = $true; voices = $list }
        } else {
            if ($req.voice) { $synth.SelectVoice([string]$req.voice) }
            $synth.Rate = [int]$req.rate
            $synth.SetOutputToWaveFile([string]$req.out, $format)
            try { $synth.Speak([string]$req.text) } finally { $synth.SetOutputToNull() }
            $answer = '{"ok":true}'
        }
    } catch {
        $answer = ConvertTo-Json -Compress -InputObject @{ ok = $false; error = $_.Exception.Message }
    }
    [Console]::Out.WriteLine($answer)
    [Console]::Out.Flush()
}
