<#
.SYNOPSIS
    Archive proprement l'ancienne copie incomplète dots-autopilot/essai-elec sans perte de données.
    À exécuter uniquement lorsque vous décidez de basculer vers validation-elec-v2.
#>
param(
    [string]$Source = "$HOME\dots-autopilot\essai-elec",
    [string]$ArchiveDir = "$HOME\dots-autopilot\_archives",
    [switch]$SupprimerApresArchive
)
$ErrorActionPreference = 'Stop'
if (!(Test-Path -LiteralPath $Source)) {
    Write-Output "Dossier déjà absent : $Source"
    exit 0
}
New-Item -ItemType Directory -Force -Path $ArchiveDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$zipPath = Join-Path $ArchiveDir "essai-elec-$stamp.zip"
# Exclure les jonctions NTFS (depots, etalon-elec, outils) lors de l'archivage pour éviter de dupliquer les dépôts
$items = Get-ChildItem -LiteralPath $Source | Where-Object { -not $_.LinkType }
Compress-Archive -Path $items.FullName -DestinationPath $zipPath -CompressionLevel Optimal
Write-Output "Archive créée (hors jonctions NTFS) : $zipPath"
if ($SupprimerApresArchive) {
    # Supprimer d'abord les jonctions en sécurité (sans toucher à leur cible)
    Get-ChildItem -LiteralPath $Source -Directory | Where-Object { $_.LinkType } | ForEach-Object {
        cmd /c rmdir "$($_.FullName)"
    }
    Remove-Item -LiteralPath $Source -Recurse -Force
    Write-Output "Ancien dossier supprimé : $Source"
} else {
    Write-Output "Ancien dossier conservé. Relancer avec -SupprimerApresArchive pour le retirer après vérification."
}
