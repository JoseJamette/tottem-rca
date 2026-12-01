# Ejecuta en serie las repeticiones de E1, E2 y E3 (Windows / PowerShell).
# Equivalente a `make scenario S=<E> RUN=<n>` en bucle. Uso:
#   .\scenarios\run_all.ps1                      # E1..E3, repeticiones 1..5
#   .\scenarios\run_all.ps1 -Scenarios E2 -Runs 2,3
# Cada repeticion tarda unos 8 minutos; los incidentes quedan en experiments/incidents/.
param(
    [string[]]$Scenarios = @('E1', 'E2', 'E3'),
    [int[]]$Runs = @(1, 2, 3, 4, 5),
    [switch]$SkipExisting
)
$ErrorActionPreference = 'Stop'
$env:PYTHONIOENCODING = 'utf-8'
$repo = Split-Path -Parent $PSScriptRoot
$py = Join-Path $repo '.venv\Scripts\python.exe'
foreach ($s in $Scenarios) {
    foreach ($n in $Runs) {
        $id = '{0}-{1:D2}' -f $s, $n
        if ($SkipExisting -and (Test-Path (Join-Path $repo "experiments\incidents\$id.json"))) {
            Write-Host "$id ya existe, se omite"; continue
        }
        & $py (Join-Path $repo 'scenarios\run_scenario.py') $s --run $n
        if ($LASTEXITCODE -ne 0) { throw "$id fallo (codigo $LASTEXITCODE)" }
    }
}
