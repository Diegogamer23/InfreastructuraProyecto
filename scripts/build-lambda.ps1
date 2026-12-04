[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$sourceRoot = Join-Path $repoRoot "backend/src"
$buildRoot = [System.IO.Path]::GetFullPath((Join-Path $repoRoot "backend/build"))
$repoPrefix = [System.IO.Path]::GetFullPath($repoRoot).TrimEnd('\') + '\'

if (-not $buildRoot.StartsWith($repoPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "La carpeta de compilación resuelta queda fuera del repositorio."
}

if (Test-Path -LiteralPath $buildRoot) {
    $resolvedBuildRoot = (Resolve-Path -LiteralPath $buildRoot).Path
    if (-not $resolvedBuildRoot.Equals($buildRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "La carpeta de compilación no coincide con el destino esperado."
    }
    Remove-Item -LiteralPath $resolvedBuildRoot -Recurse -Force
}

$dependencyRoot = Join-Path $buildRoot "_dependencies"
New-Item -ItemType Directory -Path $dependencyRoot -Force | Out-Null
& python -m pip install --disable-pip-version-check --no-compile --target $dependencyRoot --requirement (Join-Path $repoRoot "backend/requirements-lambda.txt")
if ($LASTEXITCODE -ne 0) {
    throw "No se pudieron preparar las dependencias PostgreSQL para Lambda."
}

$packages = @{
    transactions = @(
        "transactions/handler.py",
        "transactions/receipt_service.py",
        "aurora_db.py",
        "aurora_transactions.py"
    )
    cards = @(
        "cards/handler.py",
        "aurora_db.py",
        "aurora_cards.py"
    )
    budgets = @(
        "budgets/handler.py",
        "aurora_db.py",
        "aurora_budgets.py"
    )
    migration = @(
        "aurora_db.py",
        "aurora_migration.py",
        "migration_audit.py"
    )
}

foreach ($packageName in $packages.Keys) {
    $packagePath = Join-Path $buildRoot $packageName
    New-Item -ItemType Directory -Path $packagePath -Force | Out-Null
    Copy-Item -Path (Join-Path $dependencyRoot "*") -Destination $packagePath -Recurse -Force
    foreach ($relativeFile in $packages[$packageName]) {
        $sourcePath = Join-Path $sourceRoot $relativeFile
        if (-not (Test-Path -LiteralPath $sourcePath -PathType Leaf)) {
            throw "No se encontró el módulo requerido: $relativeFile"
        }
        Copy-Item -LiteralPath $sourcePath -Destination $packagePath -Force
    }
}

$migrationPath = Join-Path $buildRoot "migration"
$migrationScript = Join-Path $migrationPath "aurora_migration.py"
if (-not (Test-Path -LiteralPath $migrationScript -PathType Leaf)) {
    throw "El paquete de migración no quedó completo."
}

Write-Host "Paquetes preparados: transactions, cards, budgets y migration."
Write-Host "Las dependencias quedan solo en backend/build, carpeta excluida de Git."
