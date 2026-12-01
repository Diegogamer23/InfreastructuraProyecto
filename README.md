# Finanzas Claras

Aplicación web académica para registrar información financiera manual y consultar un resumen, presupuestos y datos de tarjetas. No se conecta a bancos, no mueve dinero y no guarda números de tarjeta ni CVV.

## Estado desplegado

Verificado el 1 de diciembre de 2026 en AWS `us-east-1`:

- Pila `Proyectoinfrainicial`: `UPDATE_COMPLETE`, 38 recursos.
- Tres funciones Lambda Python 3.12 y nueve rutas API protegidas con JWT de Amazon Cognito.
- Tres tablas DynamoDB vigentes, con capacidad `PAY_PER_REQUEST`; la función de tickets reutiliza `TransactionsTable`.
- El bucket de tickets es privado, cifra los objetos y los elimina a los 30 días.
- El frontend React se publica en S3 y se sirve con CloudFront, por separado de CloudFormation.
- `Proyecto_Infra/template.yaml` incluye la infraestructura activa de tickets.

La integración de carga y lectura privada está desplegada. El único análisis sintético de Textract terminó con `SubscriptionRequiredException`, así que no se obtuvo un borrador y el análisis automático no está comprobado como disponible. El estado y límites verificados están en [`Proyecto_Infra/README.md`](Proyecto_Infra/README.md) y [`Proyecto_Infra/receipt-import.md`](Proyecto_Infra/receipt-import.md). AWS conserva una tabla antigua `GoalsTable` fuera de esta pila; la aplicación no la usa.

## Funcionalidades actuales

- Crear cuenta, confirmar correo, iniciar sesión y cerrar sesión.
- Registrar ingresos y gastos actuales o planeados.
- Consultar el resumen y hasta los últimos 100 movimientos.
- Crear o actualizar presupuestos mensuales por categoría.
- Registrar o actualizar datos manuales de tarjetas: nombre, emisor, límite, saldo y fechas de corte y pago.
- Cargar un ticket JPG, PNG o PDF de una página a S3 privado y revisar un borrador editable cuando Textract lo devuelve.

Las metas, los reportes mensuales y los avisos automáticos se retiraron. Tampoco hay conexión bancaria, pagos ni cargos automáticos.

## Flujo

```mermaid
flowchart LR
  U[Persona usuaria] --> CDN[CloudFront HTTPS]
  CDN --> S3[S3: archivos React]
  S3 --> B[Navegador]
  B -->|Registro e inicio de sesión| C[Cognito]
  B -->|Solicitud HTTPS con JWT| API[API Gateway HTTP API]
  API -->|Valida el JWT| C
  API -->|GET y POST /transactions| TX[Lambda movimientos]
  B -->|Carga directa prefirmada| RB[S3 privado de tickets]
  API -->|Rutas de ticket autenticadas| TX
  TX -->|AnalyzeExpense| TR[Textract]
  API -->|GET y POST /budgets| BG[Lambda presupuestos]
  API -->|GET y POST /cards| CD[Lambda tarjetas]
  TX --> T[(DynamoDB TransactionsTable)]
  BG --> BT[(DynamoDB BudgetsTable)]
  CD --> CT[(DynamoDB CardsTable)]
  TX --> CW[CloudWatch Logs]
  BG --> CW
  CD --> CW
```

El diagrama detallado está en [`Proyecto_Infra/architecture.mmd`](Proyecto_Infra/architecture.mmd). La plantilla CloudFormation administra el backend y Cognito; el bucket S3 del sitio y CloudFront se mantienen por separado.

## API

| Método y ruta | Función | Uso |
|---|---|---|
| `GET /transactions` | `DemoFunction` | Consultar movimientos propios |
| `POST /transactions` | `DemoFunction` | Guardar un ingreso o gasto |
| `GET /budgets` | `BudgetsFunction` | Consultar presupuestos |
| `POST /budgets` | `BudgetsFunction` | Crear o actualizar un presupuesto |
| `GET /cards` | `CardsFunction` | Consultar tarjetas propias |
| `POST /cards` | `CardsFunction` | Crear o actualizar una tarjeta |
| `POST /receipts/upload-url` | `DemoFunction` | Solicitar carga temporal privada a S3 |
| `POST /receipts/analyze` | `DemoFunction` | Verificar propiedad y solicitar borrador a Textract |
| `GET /receipts/{receiptId}` | `DemoFunction` | Solicitar lectura temporal del ticket propio |

- **Sitio:** https://d32bc7tq7qvtgu.cloudfront.net
- **API:** https://3wsywaa6oh.execute-api.us-east-1.amazonaws.com

Cada función obtiene el identificador de usuario de los claims del JWT validado y consulta su propia tabla. El frontend no puede elegir un `userId` distinto.

## Verificaciones recientes

- Las comprobaciones locales de la última revisión: nueve pruebas backend, lint y build frontend, y `cfn-lint` sobre la plantilla empaquetada.
- La página, el manifiesto, el service worker y los assets del build responden `200` desde CloudFront.
- Las tres rutas de tickets aparecen con authorizer JWT y rechazan llamadas sin token con `401`.
- Un PDF sintético se cargó a S3, se leyó con URL temporal propia y otra identidad recibió `404`; el objeto fue eliminado.
- Textract no devolvió un borrador. No se probó una sesión Cognito autorizada desde navegador ni se guardó un movimiento de prueba en datos reales.

La evidencia actual está en [`Proyecto_Infra/evidence/16-receipts-deployment-2026-12-01.md`](Proyecto_Infra/evidence/16-receipts-deployment-2026-12-01.md). Los JSON anteriores son históricos y describen versiones previas.

## Desarrollo local

Se requiere Node.js y npm.

```powershell
Set-Location frontend
npm ci
Copy-Item .env.example .env.local
npm run dev
```

Para comprobar el frontend:

```powershell
npm run lint
npm run build
```

## Empaquetar funciones antes de actualizar AWS

Desde la raíz del repositorio, usa un bucket privado de artefactos en `us-east-1`:

```powershell
$bucketArtefactos = "NOMBRE_DE_BUCKET_PRIVADO_EN_US_EAST_1"
aws cloudformation package --template-file Proyecto_Infra/template.yaml --s3-bucket $bucketArtefactos --s3-prefix finanzas-claras/lambda --output-template-file Proyecto_Infra/template.packaged.yaml --region us-east-1
```

Carga la plantilla empaquetada en CloudFormation, revisa el change set antes de ejecutarlo y usa `CAPABILITY_NAMED_IAM` si AWS lo solicita. No uses el bucket público del sitio para los paquetes de Lambda.

## Límites que conviene tener presentes

- Es una demostración académica con captura manual, no un servicio bancario.
- Web Share Target depende de que el navegador, el sistema y la instalación de la PWA lo admitan; la cámara y el selector de archivos siguen disponibles.
- No hay AWS Budgets ni alertas de presupuesto configurados. Los servicios generan costos según el uso; revisar Billing periódicamente.
- `GoalsTable` se conserva fuera de CloudFormation. No la borres sin confirmar que sus datos ya no se necesitan.
