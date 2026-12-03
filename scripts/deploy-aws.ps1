[CmdletBinding()]
param(
    [string]$Region = "us-east-1",
    [string]$StackName = "Proyectoinfrainicial",
    [string]$ArtifactBucket = "cf-templates-1gdqe4ayik5za-us-east-1",
    [string]$ArtifactPrefix = "finanzas-claras/lambda",
    [string]$SiteBucket = "finanzas-claras-web--20261109-4826",
    [string]$DistributionId = "EH4B047E53TRH",
    [string]$ExecuteChangeSetName,
    [switch]$PublishFrontend,
    [switch]$AllowResourceRemoval
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$templatePath = Join-Path $repoRoot "Proyecto_Infra/template.yaml"
$frontendPath = Join-Path $repoRoot "frontend"

function Invoke-AwsCli {
    param([string[]]$Arguments)

    $result = & aws @Arguments 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "AWS CLI falló: $($result -join ' ')"
    }
    return ($result -join "`n")
}

function Invoke-AwsJson {
    param([string[]]$Arguments)
    $json = Invoke-AwsCli -Arguments $Arguments
    return $json | ConvertFrom-Json
}

function Get-StackSnapshot {
    $result = Invoke-AwsJson -Arguments @(
        "cloudformation", "describe-stacks", "--stack-name", $StackName,
        "--region", $Region, "--output", "json"
    )
    if (-not $result.Stacks -or $result.Stacks.Count -ne 1) {
        throw "No se encontró una sola pila llamada $StackName en $Region. No se creó ni modificó infraestructura."
    }
    return $result.Stacks[0]
}

function Assert-AwsSession {
    $account = Invoke-AwsCli -Arguments @(
        "sts", "get-caller-identity", "--query", "Account", "--output", "text", "--region", $Region
    )
    if ($account.Trim() -notmatch '^\d{12}$') {
        throw "La sesión AWS no devolvió una identidad válida. Vuelve a autenticar la CLI y reintenta."
    }
}

function Get-OutputMap {
    param($Stack)
    $map = @{}
    foreach ($output in $Stack.Outputs) {
        $map[$output.OutputKey] = $output.OutputValue
    }
    foreach ($required in @("CognitoUserPoolId", "CognitoAppClientId", "TransactionsApiEndpoint")) {
        if (-not $map.ContainsKey($required) -or [string]::IsNullOrWhiteSpace($map[$required])) {
            throw "La pila no publica el valor requerido '$required'; no se publicará el frontend."
        }
    }
    return $map
}

function Set-FrontendEnvironment {
    param($Stack)
    $outputs = Get-OutputMap -Stack $Stack
    $envFile = Join-Path $frontendPath ".env.production.local"
    $lines = @(
        "VITE_COGNITO_USER_POOL_ID=$($outputs.CognitoUserPoolId)",
        "VITE_COGNITO_USER_POOL_CLIENT_ID=$($outputs.CognitoAppClientId)",
        "VITE_API_BASE_URL=$($outputs.TransactionsApiEndpoint.TrimEnd('/'))"
    )
    [System.IO.File]::WriteAllLines($envFile, $lines, [System.Text.UTF8Encoding]::new($false))
}

function Invoke-FrontendChecks {
    if (-not (Test-Path (Join-Path $frontendPath "node_modules"))) {
        Push-Location $frontendPath
        try {
            & npm ci
            if ($LASTEXITCODE -ne 0) { throw "npm ci falló." }
        }
        finally { Pop-Location }
    }

    Push-Location $frontendPath
    try {
        foreach ($command in @(@("test"), @("run", "lint"), @("run", "build"))) {
            & npm @command
            if ($LASTEXITCODE -ne 0) { throw "Falló npm $($command -join ' ')." }
        }
    }
    finally { Pop-Location }
}

function Invoke-BackendChecks {
    & python -m unittest discover -s (Join-Path $repoRoot "backend/tests") -v
    if ($LASTEXITCODE -ne 0) { throw "Fallaron las pruebas del backend." }
    & python -m compileall -q (Join-Path $repoRoot "backend/src") (Join-Path $repoRoot "backend/tests")
    if ($LASTEXITCODE -ne 0) { throw "Falló la compilación de Python." }
    & cfn-lint --non-zero-exit-code error $templatePath
    if ($LASTEXITCODE -ne 0) { throw "cfn-lint encontró errores bloqueantes." }
}

function Build-LambdaPackages {
    $builderPath = Join-Path $PSScriptRoot "build-lambda.ps1"
    & $builderPath
    if ($LASTEXITCODE -ne 0) { throw "No se pudieron preparar los paquetes Lambda." }
}

function Get-ChangeSet {
    param([string]$Name)
    return Invoke-AwsJson -Arguments @(
        "cloudformation", "describe-change-set", "--stack-name", $StackName,
        "--change-set-name", $Name, "--region", $Region, "--output", "json"
    )
}

function Show-ChangeSet {
    param($ChangeSet, [switch]$AllowResourceRemoval)
    if ($ChangeSet.Status -ne "CREATE_COMPLETE") {
        $reason = $ChangeSet.StatusReason
        if ([string]::IsNullOrWhiteSpace($reason)) { $reason = $ChangeSet.Status }
        throw "El change set no está listo: $reason"
    }

    $rows = @($ChangeSet.Changes | ForEach-Object { $_.ResourceChange } | Where-Object { $_ })
    if ($rows.Count -eq 0) {
        throw "El change set no contiene cambios que aplicar. No se hizo ningún despliegue."
    }

    $rows | Select-Object LogicalResourceId, ResourceType, Action, Replacement | Format-Table -AutoSize | Out-String | Write-Host
    $unsafe = @($rows | Where-Object {
        ($_.Action -in @("Remove", "Delete") -and -not $AllowResourceRemoval) -or
            $_.Replacement -in @("True", "Conditional")
    })
    if ($unsafe.Count -gt 0) {
        throw "El change set incluye borrados o reemplazos. Se detuvo para revisión manual; no se desplegó."
    }
    if ($AllowResourceRemoval -and @($rows | Where-Object { $_.Action -in @("Remove", "Delete") }).Count -gt 0) {
        Write-Host "Se permitió revisar y aplicar las retiradas mostradas; todos los reemplazos siguen bloqueados. Comprueba DeletionPolicy para recursos con datos."
    }
}

function Publish-Frontend {
    param($Stack)
    Set-FrontendEnvironment -Stack $Stack
    Invoke-FrontendChecks

    $distPath = Join-Path $frontendPath "dist"
    if (-not (Test-Path (Join-Path $distPath "index.html"))) {
        throw "No se encontró frontend/dist/index.html después de compilar."
    }

    # Deliberately omit --delete so prior production assets are not removed.
    Invoke-AwsCli -Arguments @(
        "s3", "sync", $distPath, "s3://$SiteBucket", "--region", $Region,
        "--only-show-errors", "--cache-control", "public,max-age=300"
    ) | Write-Host
    Invoke-AwsCli -Arguments @(
        "s3", "cp", (Join-Path $distPath "index.html"), "s3://$SiteBucket/index.html",
        "--region", $Region, "--only-show-errors", "--content-type", "text/html; charset=utf-8",
        "--cache-control", "no-cache,no-store,must-revalidate", "--metadata-directive", "REPLACE"
    ) | Write-Host
    $invalidation = Invoke-AwsJson -Arguments @(
        "cloudfront", "create-invalidation", "--distribution-id", $DistributionId,
        "--paths", "/*", "--region", $Region, "--output", "json"
    )
    Write-Host "Invalidación CloudFront solicitada: $($invalidation.Invalidation.Id)"
}

Push-Location $repoRoot
try {
    $branch = (git branch --show-current).Trim()
    if ($LASTEXITCODE -ne 0 -or $branch -ne "main") {
        throw "El despliegue requiere estar en la rama main. Rama actual: '$branch'."
    }
    $worktreeChanges = git status --porcelain
    if ($LASTEXITCODE -ne 0 -or $worktreeChanges) {
        throw "El árbol de trabajo tiene cambios sin commit. Confírmalos y vuelve a ejecutar el despliegue."
    }

    Assert-AwsSession
    $stack = Get-StackSnapshot
    Invoke-BackendChecks
    $stableStates = @("CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE", "IMPORT_COMPLETE")
    if ($stack.StackStatus -notin $stableStates) {
        throw "La pila está en estado '$($stack.StackStatus)'. Espera a que termine antes de desplegar."
    }

    if ($ExecuteChangeSetName) {
        $changeSet = Get-ChangeSet -Name $ExecuteChangeSetName
        Show-ChangeSet -ChangeSet $changeSet -AllowResourceRemoval:$AllowResourceRemoval
        $answer = Read-Host "Para aplicar exactamente los cambios mostrados, escribe APLICAR"
        if ($answer -cne "APLICAR") {
            throw "Despliegue cancelado; la pila no se modificó."
        }

        Invoke-AwsCli -Arguments @(
            "cloudformation", "execute-change-set", "--stack-name", $StackName,
            "--change-set-name", $ExecuteChangeSetName, "--region", $Region
        ) | Write-Host
        Invoke-AwsCli -Arguments @(
            "cloudformation", "wait", "stack-update-complete", "--stack-name", $StackName,
            "--region", $Region
        ) | Write-Host

        if ($PublishFrontend) {
            $stack = Get-StackSnapshot
            Publish-Frontend -Stack $stack
        }
        Write-Host "Despliegue terminado. Revisa el estado del change set y prueba el inicio de sesión desde el sitio."
        return
    }

    if ($PublishFrontend) {
        throw "Primero prepara y revisa un change set. Luego usa -ExecuteChangeSetName <nombre> -PublishFrontend."
    }

    $commit = (git rev-parse --short HEAD).Trim()
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($commit)) {
        throw "No se pudo leer el commit actual de Git."
    }
    $changeSetName = "FinanzasClaras-$commit-$(Get-Date -Format 'yyyyMMddHHmmss')"
    $packagedTemplate = Join-Path $env:TEMP "$changeSetName.packaged.yaml"
    $s3Prefix = "$ArtifactPrefix/$commit"

    Set-FrontendEnvironment -Stack $stack
    Invoke-FrontendChecks
    Build-LambdaPackages
    Invoke-AwsCli -Arguments @(
        "cloudformation", "package", "--template-file", $templatePath,
        "--s3-bucket", $ArtifactBucket, "--s3-prefix", $s3Prefix,
        "--output-template-file", $packagedTemplate, "--region", $Region
    ) | Write-Host

    if (-not (Test-Path $packagedTemplate)) {
        throw "CloudFormation package no creó la plantilla empaquetada."
    }
    if ((Get-Item $packagedTemplate).Length -gt 51200) {
        throw "La plantilla empaquetada supera el límite de 51,200 bytes para --template-body."
    }

    # AWS CLI's file:// parameter reader on Windows expects the native drive
    # path after the scheme. Uri.AbsoluteUri turns C:\... into file:///C:/...,
    # which AWS CLI interprets as an invalid /C:/... filesystem path.
    $templateBodyFile = "file://$((Resolve-Path $packagedTemplate).Path)"
    $previousParameterKeys = @($stack.Parameters | ForEach-Object { $_.ParameterKey })
    $previousParameters = @()
    foreach ($parameterKey in @("WebAppOrigin", "DatabaseMode", "EnableAuroraDatabase", "EnableMigrationRunner")) {
        if ($previousParameterKeys -contains $parameterKey) {
            $previousParameters += "ParameterKey=$parameterKey,UsePreviousValue=true"
        }
    }

    $createArgs = @(
        "cloudformation", "create-change-set", "--stack-name", $StackName,
        "--change-set-name", $changeSetName, "--change-set-type", "UPDATE",
        "--template-body", $templateBodyFile, "--capabilities", "CAPABILITY_NAMED_IAM",
        "--description", "Actualización desde main commit $commit", "--region", $Region,
        "--output", "json"
    )
    if ($previousParameters.Count -gt 0) {
        $createArgs += @("--parameters") + $previousParameters
    }
    Invoke-AwsCli -Arguments $createArgs | Out-Null
    try {
        Invoke-AwsCli -Arguments @(
            "cloudformation", "wait", "change-set-create-complete", "--stack-name", $StackName,
            "--change-set-name", $changeSetName, "--region", $Region
        ) | Out-Null
    }
    catch {
        $failedChangeSet = Get-ChangeSet -Name $changeSetName
        if ($failedChangeSet.Status -eq "FAILED" -and $failedChangeSet.StatusReason -match "didn't contain changes|No updates are to be performed") {
            Write-Host "La plantilla ya coincide con la pila; no hay cambios de infraestructura por aplicar."
            return
        }
        throw
    }

    $changeSet = Get-ChangeSet -Name $changeSetName
    Show-ChangeSet -ChangeSet $changeSet -AllowResourceRemoval:$AllowResourceRemoval
    Write-Host "Change set preparado: $changeSetName"
    Write-Host "Se creó el plan, pero no se aplicó. Para revisarlo y desplegarlo, ejecuta:"
    Write-Host ".\scripts\deploy-aws.ps1 -ExecuteChangeSetName '$changeSetName' -PublishFrontend"
}
finally {
    if ($packagedTemplate -and (Test-Path $packagedTemplate)) {
        Remove-Item -LiteralPath $packagedTemplate -Force
    }
    Pop-Location
}
