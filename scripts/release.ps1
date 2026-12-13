param(
    [Parameter(Mandatory = $true)]
    [string]$Version
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

$Version = $Version.TrimStart("v")
if ($Version -notmatch '^\d+\.\d+\.\d+$') {
    throw "Usa una versión semver, por ejemplo: 1.1.0"
}

$dirty = git status --porcelain
if ($dirty) {
    Write-Host "Hay cambios sin commitear:" -ForegroundColor Yellow
    $dirty
    throw "Haz commit de los cambios antes de publicar."
}

$existing = git tag --list "v$Version"
if ($existing) {
    throw "El tag v$Version ya existe."
}

$versionFile = "osiris\version.py"
$content = Get-Content $versionFile -Raw
$content = $content -replace 'VERSION = ".*"', "VERSION = `"$Version`""
Set-Content -Path $versionFile -Value $content -Encoding utf8

git add $versionFile README.md
git commit -m "Release v$Version"
git tag "v$Version"
git push
git push origin "v$Version"

Write-Host ""
Write-Host "Tag v$Version publicado. GitHub Actions está construyendo la release." -ForegroundColor Green
Write-Host "Sigue el progreso con: gh run watch" -ForegroundColor Cyan
