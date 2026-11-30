# A jatek inditasa Steamen keresztul (ha meg nem fut). Az Utitars kulon gombbal indul (start.ps1 -NoGame).
if (Get-Process JiME -ErrorAction SilentlyContinue) {
    Write-Host "A jatek mar fut."
} else {
    Write-Host "Jatek inditasa Steamen keresztul"
    Start-Process "steam://rungameid/1003400"
}
