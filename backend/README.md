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

La app lee tickets de gasto con OCR local; el backend no llama a Textract ni procesa PDFs de nómina. Las cargas no asociadas expiran a los 30 días. Las URLs para abrir o descargar el documento duran cinco minutos y se firman únicamente después de comprobar la identidad y el prefijo del usuario.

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
