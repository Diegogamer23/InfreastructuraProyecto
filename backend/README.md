# Backend serverless

El frontend llama a API Gateway desde `frontend/src/services/api.js`. Amazon Cognito entrega un JWT de sesión y API Gateway valida el token antes de invocar una función. Cada handler deriva el `userId` del claim validado `sub` y usa un rol IAM independiente.

## Funciones y rutas

| Carpeta fuente | Lambda desplegada | Rutas | Tabla(s) |
|---|---|---|---|
| `src/transactions/handler.py` | `Proyectoinfrainicial-DemoFunction` | `GET/POST /transactions`; `POST /receipts/upload-url`; `POST /receipts/analyze`; `GET /receipts/{receiptId}` | `TransactionsTable`, bucket privado de tickets y Textract |
| `src/budgets/handler.py` | `Proyectoinfrainicial-BudgetsFunction` | `GET/POST /budgets` | `BudgetsTable` |
| `src/cards/handler.py` | `Proyectoinfrainicial-CardsFunction` | `GET/POST /cards` | `CardsTable` |

Las tres funciones usan Python 3.12 y el handler `handler.handler`. Sus carpetas contienen `handler.py`; `DemoFunction` también empaqueta `receipt_service.py` en la raíz del ZIP. La función tiene timeout de 30 segundos en AWS. Las rutas de tickets están desplegadas, aunque Textract no devolvió un borrador en la única llamada sintética.

## Tablas

| Tabla | Clave de partición | Clave de ordenación | Capacidad |
|---|---|---|---|
| `Proyectoinfrainicial-TransactionsTable-1ODW83QPL6141` | `userId` | `transactionId` | `PAY_PER_REQUEST` |
| `Proyectoinfrainicial-BudgetsTable-7V3OBYTQDKGO` | `userId` | `budgetKey` (`YYYY-MM#categoría`) | `PAY_PER_REQUEST` |
| `Proyectoinfrainicial-CardsTable` | `userId` | `cardId` | `PAY_PER_REQUEST` |

El grupo de logs de cada función tiene retención de siete días. La plantilla administra tres tablas, tres funciones, sus roles/permisos, API Gateway, Cognito y el bucket privado de tickets. `GoalsTable` permanece fuera de CloudFormation y la aplicación no la usa.

## Empaquetar las Lambdas

Los archivos `src/*/handler.py` son las fuentes editables. La propiedad `Code` de cada Lambda apunta a su carpeta local y requiere empaquetarse antes de usar CloudFormation. Desde la raíz del repositorio, con AWS CLI autenticado y un bucket privado existente en `us-east-1`:

```powershell
$bucketArtefactos = "NOMBRE_DE_BUCKET_PRIVADO_EN_US_EAST_1"
aws cloudformation package --template-file Proyecto_Infra/template.yaml --s3-bucket $bucketArtefactos --s3-prefix finanzas-claras/lambda --output-template-file Proyecto_Infra/template.packaged.yaml --region us-east-1
```

El comando sube los paquetes ZIP y crea `Proyecto_Infra/template.packaged.yaml` con sus ubicaciones S3. Carga esa plantilla empaquetada en CloudFormation; no cargues la plantilla fuente sin empaquetar.

## Despliegue

Consulta el procedimiento completo en [`../Proyecto_Infra/README.md`](../Proyecto_Infra/README.md). En AWS Console se usa CloudFormation, se revisa el change set y se ejecuta solo si los cambios son los esperados. La plantilla requiere `CAPABILITY_NAMED_IAM`.

## Seguridad

- Las nueve rutas desplegadas requieren JWT del User Pool Cognito. Las tres rutas de tickets se verificaron en CloudFormation con `AuthorizationType=JWT` y devolvieron `401` sin token.
- El `userId` se obtiene de `requestContext.authorizer.jwt.claims.sub`, no del cuerpo de la solicitud.
- Cada función tiene un rol IAM propio. `DemoFunction` recibe permisos para movimientos, objetos bajo `receipts/*` y `textract:AnalyzeExpense`; este último permiso está presente, pero la única solicitud sintética recibió `SubscriptionRequiredException`.
- Las tarjetas solo guardan nombre, emisor, límite, saldo y días de corte/pago. No se guardan PAN ni CVV.
- Los tickets JPG, PNG o PDF de una página se suben al bucket privado con una carga prefirmada que caduca en cinco minutos y limita el archivo a 10 MB. S3 elimina el contenido a los 30 días. Cuando Textract devuelve campos, la persona puede corregirlos antes de guardar el movimiento; no se obtuvo un borrador en la prueba de producción.
- Nunca añadas access keys, claves secretas, contraseñas o JWT al frontend ni al repositorio.

La ampliación, el resultado de la llamada a Textract y el costo regional verificado están en [`../Proyecto_Infra/receipt-import.md`](../Proyecto_Infra/receipt-import.md).

## Pruebas locales

Desde la raíz del repositorio, instala las dependencias de desarrollo y ejecuta las pruebas del flujo de tickets:

```powershell
python -m pip install -r backend/requirements-dev.txt
python -m unittest discover -s backend/tests -v
python -m compileall -q backend/src/transactions backend/tests
cfn-lint --non-zero-exit-code error Proyecto_Infra/template.yaml
```

`cfn-lint` puede mostrar advertencias por el empaquetado local de Lambdas y la política existente del grupo de logs; no son errores de validación de la plantilla. Las pruebas unitarias simulan S3, Textract, DynamoDB y la solicitud autenticada; no sustituyen una prueba real en AWS.

Durante `npm run dev`, Vite envía `/api` mediante un proxy al `VITE_API_BASE_URL` configurado localmente, evitando que el navegador bloquee las solicitudes por el origen `localhost`. El proxy no crea rutas en AWS; si falta una ruta, la API seguirá respondiendo 404.
