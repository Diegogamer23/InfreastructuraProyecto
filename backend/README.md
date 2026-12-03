# Backend serverless

El frontend React llama a API Gateway HTTP API. Para las rutas de la aplicación, API Gateway valida el JWT de Cognito y cada Lambda obtiene el identificador del usuario desde el claim validado `sub`. La interfaz no puede elegir otra cuenta.

## Funciones

| Carpeta fuente | Lambda | Rutas | Recursos de datos |
|---|---|---|---|
| `src/transactions/` | `DemoFunction` | `GET/POST /transactions`; rutas `/receipts/*` | `TransactionsTable` y bucket privado de documentos |
| `src/cards/` | `CardsFunction` | `GET/POST /cards` | `CardsTable` |
| `src/budgets/` | `BudgetsFunction` | `GET/POST /budgets` | `BudgetsTable` |
Las funciones usan Python 3.12 y el handler `handler.handler`. API Gateway valida el JWT de Cognito en las rutas de la aplicación; el backend toma el identificador de la cuenta del claim validado `sub`.

## Comprobantes

`receipt_service.py` emite cargas prefirmadas de cinco minutos, limitadas a JPG, PNG y PDF de 10 MB o menos. Los adjuntos comienzan en `pending-attachments/{userId}/`. Al guardar el movimiento, Lambda los valida, registra el movimiento y pasa el archivo a `receipts/{userId}/` o `income-documents/{userId}/`. Si la copia falla, elimina el movimiento recién creado y conserva el archivo pendiente para volver a intentarlo. Los adjuntos asociados permanecen hasta que el usuario los quite.

La app lee tickets y nómina con OCR local; para nómina solo sugiere un neto explícito y una fecha reconocida, y la persona revisa el borrador. El archivo de ingreso se conserva en `income-documents/{userId}/`. El backend no llama a Textract. Las cargas no asociadas expiran a los 30 días. Las URLs para abrir o descargar el documento duran cinco minutos y se firman únicamente después de comprobar la identidad y el prefijo del usuario.

## Modo de base de datos

Los handlers admiten `DATABASE_MODE=DYNAMODB` o `DATABASE_MODE=AURORA`. La pila desplegada debe continuar en DynamoDB hasta completar el backfill. En Aurora PostgreSQL, las funciones se conectan usando token IAM temporal, TLS y el usuario SQL restringido `finanzas_app`; no hay contraseñas SQL en el repositorio. `aurora_migration.py` es una Lambda privada para copiar o restaurar los datos. Su uso, fases, verificación y límites están descritos en [`../Proyecto_Infra/relational-migration.md`](../Proyecto_Infra/relational-migration.md).

## Recursos persistentes y costos

DynamoDB está configurado bajo demanda. Los archivos asociados a movimientos no expiran automáticamente; las cargas que no se vinculan expiran a los 30 días. S3, API Gateway, Lambda, CloudWatch y CloudFront pueden generar cargos según el uso; la implementación evita Textract y Bedrock para no cobrar por cada lectura de ticket.

`GoalsTable` se conserva fuera de CloudFormation. La plantilla no reemplaza tablas, Cognito o bucket de adjuntos de forma intencional; revisa el change set antes de desplegar.

## Pruebas locales

Desde la raíz del repositorio:

```powershell
python -m pip install -r backend/requirements-dev.txt
python -m unittest discover -s backend/tests -v
python -m compileall -q backend/src backend/tests
cfn-lint --non-zero-exit-code error Proyecto_Infra/template.yaml
```

Para verificar el frontend:

```powershell
Set-Location frontend
npm ci
npm test
npm run lint
npm run build
```

Estas pruebas locales no sustituyen despliegue y pruebas reales con Cognito y S3.
