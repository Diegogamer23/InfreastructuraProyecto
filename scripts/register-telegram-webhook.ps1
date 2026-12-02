param(
  [string]$StackName = "Proyectoinfrainicial",
  [string]$Region = "us-east-1"
)

$ErrorActionPreference = "Stop"

function Get-AwsValue {
  param([string[]]$AwsArgs)
  $value = & aws @AwsArgs 2>$null
  if ($LASTEXITCODE -ne 0) { throw "AWS CLI request failed." }
  return ($value -join "`n").Trim()
}

try {
  $webhookUrl = Get-AwsValue -AwsArgs @(
    "cloudformation", "describe-stacks", "--stack-name", $StackName,
    "--region", $Region, "--query",
    "Stacks[0].Outputs[?OutputKey=='TelegramWebhookUrl'].OutputValue | [0]",
    "--output", "text"
  )
  $parameterRoot = "/finanzasclaras/$StackName/telegram"
  $botToken = Get-AwsValue -AwsArgs @(
    "ssm", "get-parameter", "--name", "$parameterRoot/bot-token",
    "--with-decryption", "--query", "Parameter.Value", "--output", "text",
    "--region", $Region
  )
  $webhookSecret = Get-AwsValue -AwsArgs @(
    "ssm", "get-parameter", "--name", "$parameterRoot/webhook-secret",
    "--with-decryption", "--query", "Parameter.Value", "--output", "text",
    "--region", $Region
  )

  if (!$webhookUrl -or $webhookUrl -eq "None" -or !$botToken -or !$webhookSecret) {
    throw "Required stack output or SSM values are missing."
  }

  $body = @{
    url = $webhookUrl
    secret_token = $webhookSecret
    allowed_updates = '["message"]'
    drop_pending_updates = $false
  }
  $result = Invoke-RestMethod `
    -Uri "https://api.telegram.org/bot$botToken/setWebhook" `
    -Method Post `
    -Body $body `
    -TimeoutSec 15

  if ($result.ok -ne $true) { throw "Telegram rejected the webhook configuration." }
  Write-Output "Webhook de Telegram registrado correctamente."
} catch {
  throw "No se pudo registrar el webhook. Revisa la sesión de AWS, la pila, los parámetros SSM y el token del bot; los valores secretos no se muestran."
}
