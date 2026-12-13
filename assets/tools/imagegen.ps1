param(
    [Parameter(Mandatory = $true)]
    [string]$Prompt,
    [int]$Width = 1024,
    [int]$Height = 1024,
    [string]$Model = "flux",
    [switch]$NoOpen
)

$ErrorActionPreference = "Stop"
$outDir = Join-Path $env:USERPROFILE "Pictures\Osiris"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$suffix = Get-Random -Minimum 100 -Maximum 999
$outFile = Join-Path $outDir ("osiris-$stamp-$suffix.jpg")
$encoded = [Uri]::EscapeDataString($Prompt)
$url = "https://image.pollinations.ai/prompt/$encoded`?width=$Width&height=$Height&nologo=true&model=$Model"

Write-Output "Generando imagen con Pollinations…"
Invoke-WebRequest -Uri $url -OutFile $outFile -UseBasicParsing -TimeoutSec 180 -Headers @{
    "User-Agent" = "Osiris/1.0.3"
}

$info = Get-Item -LiteralPath $outFile
if ($info.Length -lt 1000) {
    Remove-Item -LiteralPath $outFile -Force -ErrorAction SilentlyContinue
    throw "La imagen generada está vacía o es demasiado pequeña."
}

if (-not $NoOpen) {
    Start-Process -FilePath $outFile
}
Write-Output "Imagen guardada en: $outFile"
