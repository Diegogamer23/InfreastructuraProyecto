[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("DynamoDBRelease", "PrepareAurora", "PauseWrites", "Cutover", "ResumeAurora", "PauseAurora", "Revert", "ResumeDynamoDB")]
    [string]$Phase,
    [string]$Region = "us-east-1",
    [string]$StackName = "Proyectoinfrainicial",
    [string]$ArtifactBucket = "cf-templates-1gdqe4ayik5za-us-east-1",
    [string]$ArtifactPrefix = "finanzas-claras/aurora"
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$templatePath = Join-Path $repoRoot "Proyecto_Infra/template.yaml"
$builderPath = Join-Path $PSScriptRoot "build-lambda.ps1"
$changeSetName = "FinanzasClaras-$Phase-$(Get-Date -Format 'yyyyMMddHHmmss')"
$packagedTemplate = Join-Path $env:TEMP "$changeSetName.packaged.yaml"

function Invoke-AwsJson {
    param([string[]]$Arguments)
    $result = & aws @Arguments 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "AWS CLI falló: $($result -join ' ')"
    }
    return ($result -join "`n") | ConvertFrom-Json
}

function Invoke-Aws {
    param([string[]]$Arguments)
    $result = & aws @Arguments 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "AWS CLI falló: $($result -join ' ')"
    }
    return $result
}

Push-Location $repoRoot
try {
    Invoke-Aws @("--version") | Out-Null
    Invoke-Aws @("sts", "get-caller-identity", "--query", "UserId", "--output", "text", "--region", $Region) | Out-Null

    $stackResult = Invoke-AwsJson @(
        "cloudformation", "describe-stacks", "--stack-name", $StackName,
        "--region", $Region, "--output", "json"
    )
    if (-not $stackResult.Stacks -or $stackResult.Stacks.Count -ne 1) {
        throw "No se encontró una sola pila llamada $StackName en $Region. No se preparó el change set."
    }
    $stack = $stackResult.Stacks[0]
    if ($stack.StackStatus -notin @("CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE")) {
        throw "La pila está en estado '$($stack.StackStatus)'. Espera a que quede estable."
    }
    $currentParameters = @{}
    foreach ($parameter in $stack.Parameters) { $currentParameters[$parameter.ParameterKey] = $parameter.ParameterValue }
    if ($Phase -in @("Cutover", "Revert") -and $currentParameters["PauseWrites"] -ne "true") {
        throw "Antes de $Phase debes aplicar la fase PauseWrites/PauseAurora y verificar el backfill manualmente. No se preparó el change set."
    }
    if ($Phase -eq "ResumeAurora" -and ($currentParameters["DatabaseMode"] -ne "AURORA" -or $currentParameters["PauseWrites"] -ne "true")) {
        throw "ResumeAurora requiere Aurora activa y las escrituras pausadas. No se preparó el change set."
    }
    if ($Phase -eq "ResumeDynamoDB" -and ($currentParameters["DatabaseMode"] -ne "DYNAMODB" -or $currentParameters["PauseWrites"] -ne "true")) {
        throw "ResumeDynamoDB requiere DynamoDB activa y las escrituras pausadas. No se preparó el change set."
    }

    & cfn-lint --non-zero-exit-code error $templatePath
    if ($LASTEXITCODE -ne 0) { throw "cfn-lint encontró errores bloqueantes." }

    & $builderPath
    if ($LASTEXITCODE -ne 0) { throw "No se pudieron preparar los paquetes Lambda." }

    Invoke-Aws @(
        "cloudformation", "package", "--template-file", $templatePath,
        "--s3-bucket", $ArtifactBucket, "--s3-prefix", "$ArtifactPrefix/$Phase",
        "--output-template-file", $packagedTemplate, "--region", $Region
    ) | Out-Null

    if (-not (Test-Path -LiteralPath $packagedTemplate -PathType Leaf)) {
        throw "CloudFormation package no produjo una plantilla empaquetada."
    }
    if ((Get-Item -LiteralPath $packagedTemplate).Length -gt 51200) {
        throw "La plantilla empaquetada supera el límite para --template-body."
    }

    $mode = if ($Phase -in @("Cutover", "ResumeAurora", "PauseAurora")) { "AURORA" } else { "DYNAMODB" }
    $enableAurora = if ($Phase -eq "DynamoDBRelease") { "false" } else { "true" }
    $enableMigration = if ($Phase -eq "DynamoDBRelease") { "false" } else { "true" }
    $pauseWrites = if ($Phase -in @("PauseWrites", "Cutover", "PauseAurora", "Revert")) { "true" } else { "false" }
    $parameters = @(
        "ParameterKey=DatabaseMode,ParameterValue=$mode",
        "ParameterKey=EnableAuroraDatabase,ParameterValue=$enableAurora",
        "ParameterKey=EnableMigrationRunner,ParameterValue=$enableMigration",
        "ParameterKey=PauseWrites,ParameterValue=$pauseWrites"
    )
    if (@($stack.Parameters | ForEach-Object { $_.ParameterKey }) -contains "WebAppOrigin") {
        $parameters += "ParameterKey=WebAppOrigin,UsePreviousValue=true"
    }

    $templateBodyFile = "file://$((Resolve-Path -LiteralPath $packagedTemplate).Path)"
    $createChangeSetArguments = @(
        "cloudformation", "create-change-set", "--stack-name", $StackName,
        "--change-set-name", $changeSetName, "--change-set-type", "UPDATE",
        "--template-body", $templateBodyFile, "--capabilities", "CAPABILITY_NAMED_IAM",
        "--parameters"
    ) + $parameters + @("--description", "Finanzas Claras: $Phase", "--region", $Region, "--output", "json")
    Invoke-Aws -Arguments $createChangeSetArguments | Out-Null

    Invoke-Aws @(
        "cloudformation", "wait", "change-set-create-complete", "--stack-name", $StackName,
        "--change-set-name", $changeSetName, "--region", $Region
    ) | Out-Null

    $changeSet = Invoke-AwsJson @(
        "cloudformation", "describe-change-set", "--stack-name", $StackName,
        "--change-set-name", $changeSetName, "--region", $Region, "--output", "json"
    )
    if ($changeSet.Status -ne "CREATE_COMPLETE") {
        throw "El change set no quedó listo: $($changeSet.StatusReason)"
    }

    $rows = @($changeSet.Changes | ForEach-Object { $_.ResourceChange } | Where-Object { $_ })
    if ($rows.Count -eq 0) { throw "El change set no contiene cambios." }
    $rows |
        Select-Object LogicalResourceId, ResourceType, Action, Replacement |
        Format-Table -AutoSize |
        Out-String |
        Write-Host

    $unsafe = @($rows | Where-Object {
        $_.Action -in @("Remove", "Delete") -or $_.Replacement -in @("True", "Conditional")
    })
    if ($unsafe.Count -gt 0) {
        throw "El plan contiene eliminaciones o reemplazos; se dejó sin ejecutar para revisión."
    }

    Write-Host "Change set preparado: $changeSetName"
    Write-Host "Fase: $Phase | DatabaseMode=$mode | EnableAuroraDatabase=$enableAurora | EnableMigrationRunner=$enableMigration | PauseWrites=$pauseWrites | no se ejecutó ningún cambio de CloudFormation."
    if ($Phase -eq "DynamoDBRelease") {
        Write-Host "Esta fase publica los paquetes y rutas manteniendo DynamoDB; no crea Aurora ni recursos de migración."
    } else {
        Write-Host "Revisa cada recurso antes de ejecutarlo. Para PrepareAurora, Aurora se crea y los datos permanecen en DynamoDB."
    }
}
finally {
    if (Test-Path -LiteralPath $packagedTemplate) {
        Remove-Item -LiteralPath $packagedTemplate -Force
    }
    Pop-Location
}
