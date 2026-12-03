# Finanzas Claras — infraestructura AWS

## Cambios de esta entrega

La plantilla añade soporte para comprobantes privados y persistentes de gastos e ingresos, además de una bandeja opcional de tickets desde Telegram. Estos cambios **aún no están desplegados**: la sesión AWS CLI del entorno caducó y no se actualizó la pila. El frontend requiere publicación aparte en S3/CloudFront. No se ha comprobado el flujo completo con una cuenta Cognito real ni con un bot real.

En el código de esta revisión se añadieron la ruta autenticada `PATCH /transactions/{transactionId}` para ejecutar un movimiento previsto, la validación de que una tarjeta asociada pertenezca al usuario autenticado y `PATCH /cards/{cardId}` para activar o desactivar una tarjeta propia. Las tarjetas pueden ser de crédito o débito; las de débito no requieren límite o días de pago. Desactivarlas conserva el historial y evita asociarlas a movimientos nuevos. El reporte mensual por tarjeta y la proyección aritmética se calculan en el frontend y no crean recursos AWS nuevos. **No se implementan avisos ni recordatorios**, de acuerdo con el alcance aprobado. Estos cambios requieren despliegue y verificación en una cuenta real.

La plantilla vigente es `template.yaml`; contiene el backend, Cognito y la infraestructura de Telegram. El hosting de React en S3/CloudFront se gestiona por separado. El scaffold de CDK en `cdk/` no se despliega.

## Flujo y servicios

- S3 guarda comprobantes en un bucket privado, cifrado y con bloqueo de acceso público.
- Los gastos y nóminas admiten JPG, PNG y PDF de hasta 10 MB. La foto de gasto se lee con Tesseract.js en el navegador; los datos deben revisarse. La nómina se captura manualmente.
- Lambda mueve el archivo de una zona temporal al prefijo privado de la cuenta cuando se guarda el movimiento. Los adjuntos asociados permanecen hasta que el usuario los quite. Las cargas abandonadas y la bandeja de Telegram vencen en 30 días.
- API Gateway valida el JWT de Cognito para operaciones de usuario. Lambda deriva el usuario del claim `sub`; nunca se acepta un usuario arbitrario desde la solicitud.
- Telegram usa un webhook público con secreto, bot token en SSM SecureString y chats privados previamente vinculados. Los archivos pasan por Telegram, quedan en una bandeja temporal y se revisan dentro de la app antes de registrar el gasto.
- El webhook tiene un objetivo de throttling de 5 solicitudes por segundo y ráfaga de 10. API Gateway lo aplica como mejor esfuerzo, no como límite de gasto garantizado.
- No se usa Textract ni Bedrock. Esta elección evita cobro por documento y evita depender de la suscripción de Textract que falló antes.
- Un movimiento puede guardar un `cardId`; DemoFunction verifica la tarjeta en `CardsTable` usando el mismo `userId` autenticado. Su rol recibe únicamente `dynamodb:GetItem` en esa tabla.
- Las tarjetas tienen tipo `credit` o `debit` y estado `active`. La ruta autenticada `PATCH /cards/{cardId}` cambia el estado sin borrar la tarjeta ni los movimientos anteriores. Solo se pueden asociar tarjetas activas a registros nuevos. CardsFunction recibe `dynamodb:UpdateItem` únicamente sobre `CardsTable`.
- `PATCH /transactions/{transactionId}` cambia un movimiento `planned` a `actual` una sola vez y conserva la fecha planeada en `plannedDate`. La ruta usa el JWT de Cognito y el mismo partition key del usuario.
- No hay avisos, alertas ni recordatorios de vencimientos implementados.
- El reporte por tarjeta y el promedio estimado se calculan en React con los 100 movimientos más recientes. La estimación no usa aprendizaje automático ni debe presentarse como pronóstico garantizado.
- No se configura un dominio propio. Para eso el equipo debe proporcionar un dominio y configurar DNS y certificado de CloudFront; el registro o algunos servicios relacionados pueden tener costo.

## Rutas declaradas

Rutas autenticadas de usuario:

| Método y ruta | Función | Uso |
|---|---|---|
| `GET /transactions` | DemoFunction | Consultar movimientos propios. |
| `POST /transactions` | DemoFunction | Crear un gasto o ingreso. |
| `PATCH /transactions/{transactionId}` | DemoFunction | Marcar como realizado un movimiento previsto, una sola vez. |
| `POST /receipts/upload-url` | DemoFunction | Solicitar carga temporal de un comprobante. |
| `GET /receipts/{receiptId}` | DemoFunction | Solicitar lectura/descarga temporal del comprobante propio. |
| `DELETE /receipts/{receiptId}` | DemoFunction | Quitar el archivo sin borrar el movimiento. |
| `GET /cards`, `POST /cards` | CardsFunction | Consultar y guardar tarjetas manuales de crédito o débito. |
| `PATCH /cards/{cardId}` | CardsFunction | Activar o desactivar una tarjeta propia, conservando el historial. |
| `GET /budgets`, `POST /budgets` | BudgetsFunction | Consultar y guardar presupuestos. |
| `GET /telegram/status` | DemoFunction | Consultar si hay vínculo. |
| `POST /telegram/link-code` | DemoFunction | Crear código de vínculo de un solo uso. |
| `GET /telegram/imports` | DemoFunction | Ver tickets pendientes de esa cuenta. |
| `DELETE /telegram/imports/{importId}` | DemoFunction | Eliminar una copia pendiente. |
| `DELETE /telegram/link` | DemoFunction | Desvincular la cuenta de Telegram. |

Webhook público con validación propia:

| Método y ruta | Función | Protección |
|---|---|---|
| `POST /telegram/webhook` | TelegramWebhookFunction | Verifica `X-Telegram-Bot-Api-Secret-Token` contra SSM SecureString. |

## Preparar y desplegar

1. Autentica AWS CLI y confirma la identidad y región `us-east-1`.
2. Usa un bucket privado existente para empaquetar funciones. Desde la raíz del repositorio:

```powershell
$artifactBucket = "BUCKET_PRIVADO_DE_ARTEFACTOS"
aws cloudformation package --template-file Proyecto_Infra/template.yaml --s3-bucket $artifactBucket --s3-prefix finanzas-claras/lambda --output-template-file Proyecto_Infra/template.packaged.yaml --region us-east-1
```

3. Revisa la plantilla empaquetada y el change set. Despliega únicamente si los cambios son esperados y se conserva `CAPABILITY_NAMED_IAM`.
4. Publica el frontend actualizado en el bucket del sitio e invalida `/*` en CloudFront.
5. Para activar Telegram, configura `TelegramBotUsername`, crea el bot en BotFather, y guarda el token y un secreto aleatorio en los parámetros SSM SecureString indicados en [`telegram-import.md`](telegram-import.md). Ejecuta `scripts/register-telegram-webhook.ps1` después del despliegue.

No se requieren permisos para Textract. No compartas por chat los secretos del bot; ingrésalos en SSM Parameter Store. No incluyas secretos en commit ni en el frontend.

## Pruebas

```powershell
python -m pip install -r backend/requirements-dev.txt
python -m unittest discover -s backend/tests -v
python -m compileall -q backend/src backend/tests
cfn-lint --non-zero-exit-code error Proyecto_Infra/template.yaml
Set-Location frontend
npm ci
npm test
npm run lint
npm run build
```

Las pruebas locales no validan permisos efectivos ni conectividad real con AWS. Para completar la verificación de punta a punta se necesita desplegar la pila, publicar el frontend y probar una cuenta de Cognito. La ruta de Telegram requiere además un bot configurado.

## Datos existentes y costos

`TransactionsTable`, `CardsTable`, `BudgetsTable`, Cognito y el bucket de adjuntos son recursos persistentes; revisa el change set para confirmar que no se reemplazan. `GoalsTable` se conserva fuera de CloudFormation. DynamoDB usa `PAY_PER_REQUEST`; Lambda, API Gateway, S3, CloudWatch y CloudFront dependen del uso y pueden generar cargos. No se promete que la cuenta sea ilimitadamente gratuita. Los archivos ligados al movimiento pueden acumular almacenamiento hasta que el usuario los elimine.
