<#
.SYNOPSIS
    Lanceur Windows PowerShell 5.1+ pour validation-elec-v2 (aucune dépendance à pwsh 7).
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\recette.ps1 check-env
    powershell -ExecutionPolicy Bypass -File .\recette.ps1 tout-rapide --coll publies --passe 20261217-v2
#>
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    & python (Join-Path $PSScriptRoot 'recette.py') @args
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
