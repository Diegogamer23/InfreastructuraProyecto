# Finanzas Claras — infraestructura AWS

## Estado actual

Verificado y publicado el **1 de diciembre de 2026** (hora de Cancún):

- CloudFormation: pila `Proyectoinfrainicial` en `UPDATE_COMPLETE`, con 37 recursos.
- API Gateway: ocho rutas activas, todas protegidas por el JWT de Cognito.
- Backend: tres funciones Lambda (Python 3.12) y tres tablas DynamoDB existentes.
- Sitio React: publicado con S3 y CloudFront en [Finanzas Claras](https://d32bc7tq7qvtgu.cloudfront.net).
- Tickets: bucket S3 privado con cifrado y eliminación automática a los 30 días.
- OCR: Tesseract.js lee fotos JPG/PNG en el navegador. **Textract ya no forma parte del flujo.**

La última actualización quitó de CloudFormation la ruta `/receipts/analyze`, su salida y el permiso `textract:AnalyzeExpense`. No se cambiaron ni reemplazaron tablas, cuentas Cognito ni datos de usuarios. El bucket del sitio y CloudFront se publican fuera de la pila.

## Recorrido de una foto

1. La persona inicia sesión. Cognito entrega los tokens que el frontend presenta a API Gateway.
2. Al elegir o tomar una foto, Tesseract.js procesa la imagen localmente en el navegador y sugiere comercio, total, impuesto y fecha.
3. La persona revisa y corrige los campos; la aplicación no guarda nada sin que confirme el gasto.
4. API Gateway entrega una URL temporal de carga. El navegador adjunta el archivo directamente al bucket S3 privado.
5. Lambda guarda el movimiento y el identificador del ticket en DynamoDB. El archivo permanece en S3.
6. Al abrir un ticket, Lambda comprueba que pertenezca al usuario y entrega una URL temporal de lectura.

El PDF se puede adjuntar, pero Tesseract.js no lo lee directamente; sus datos se capturan manualmente. Si la lectura falla o el importe no es claro, la persona puede completar los campos a mano. El OCR es una sugerencia, no una validación contable.

Los archivos del worker, WebAssembly y modelo de español se sirven desde el mismo sitio y se descargan en la primera lectura (aprox. 5 MB). La foto no se manda a un proveedor de OCR. No hay costo de OCR por ticket ni hace falta actualizar el plan de AWS. El alojamiento, las solicitudes API y el almacenamiento de tickets siguen usando AWS y pueden generar cargos si se superan créditos o cuotas gratuitas; no se promete uso ilimitado sin costo.

## Servicios

| Servicio | Función en el proyecto |
|---|---|
| S3 + CloudFront | S3 guarda los archivos del sitio; CloudFront los entrega al navegador. |
| Cognito | Registro, confirmación del correo e inicio de sesión de los usuarios. |
| API Gateway HTTP API | Recibe las solicitudes y valida el token de Cognito antes de dirigirlas. |
| Lambda | Procesa movimientos, tarjetas, presupuestos y la emisión de URLs temporales para tickets. |
| DynamoDB | Guarda movimientos, tarjetas y presupuestos en tablas separadas. |
| S3 privado | Conserva los tickets adjuntos con acceso limitado al propietario. |
| IAM | Da a cada Lambda solo los permisos que requiere para sus datos y logs. |
| CloudWatch Logs | Conserva los registros técnicos de ejecución por siete días. |
| CloudFormation | Describe y actualiza la infraestructura del backend y Cognito. |

El diagrama editable está en [architecture.mmd](architecture.mmd). El proyecto no incluye actualmente metas, reportes ni avisos automáticos. El scaffold de CDK en [cdk/README.md](cdk/README.md) no está desplegado; la pila activa se administra con `template.yaml`.

## Rutas activas

Todas las rutas requieren un JWT de Cognito.

| Método y ruta | Lambda | Uso |
|---|---|---|
| `GET /transactions` | `DemoFunction` | Consulta movimientos propios. |
| `POST /transactions` | `DemoFunction` | Guarda ingreso o gasto y, si se adjuntó, el identificador del ticket. |
| `GET /budgets` | `BudgetsFunction` | Consulta presupuestos propios. |
| `POST /budgets` | `BudgetsFunction` | Crea o actualiza un presupuesto. |
| `GET /cards` | `CardsFunction` | Consulta tarjetas propias. |
| `POST /cards` | `CardsFunction` | Crea o actualiza una tarjeta manual. |
| `POST /receipts/upload-url` | `DemoFunction` | Solicita una URL temporal para cargar un ticket. |
| `GET /receipts/{receiptId}` | `DemoFunction` | Solicita una URL temporal de lectura para el ticket propio. |

Sitio: [Finanzas Claras](https://d32bc7tq7qvtgu.cloudfront.net)

API: `https://3wsywaa6oh.execute-api.us-east-1.amazonaws.com`

## Verificación y límites

- Frontend: siete pruebas de parser, `npm run lint` y `npm run build` pasaron.
- Backend: seis pruebas, `compileall` y pruebas de carga, autorización por propietario y asociación del ticket pasaron.
- Plantilla: `cfn-lint --non-zero-exit-code error` salió correctamente; conserva tres avisos `W3002` porque el código Lambda local se empaqueta con `cloudformation package`.
- Publicación HTTPS: el sitio, la ruta de movimientos y los recursos OCR (worker, WebAssembly y modelo español) respondieron HTTP 200.
- API sin token: `POST /receipts/upload-url` respondió HTTP 401, como corresponde a una ruta protegida.
- CORS del bucket de tickets permite el origen del sitio publicado y `http://127.0.0.1:5173` para pruebas locales. El bucket sigue siendo privado; CORS no concede permisos de lectura ni de carga por sí solo.
- No se probó en esta revisión una sesión Cognito real, guardar un movimiento desde una cuenta real ni compartir desde un teléfono. Se necesita iniciar sesión con una cuenta de prueba para confirmar ese tramo de navegador. Web Share Target depende de que el navegador y sistema lo soporten y de instalar la PWA.
- No hay alertas de AWS Budgets configuradas; Billing, créditos y costos deben revisarse por separado.

## Antecedente de Textract

Una prueba previa de Textract devolvió `SubscriptionRequiredException` y no generó un borrador. Por la restricción de plan gratuito, se retiraron esa integración y su permiso IAM; no se volvió a llamar al servicio. El detalle histórico se conserva en [evidence/16-receipts-deployment-2026-12-01.md](evidence/16-receipts-deployment-2026-12-01.md), separado del estado actual.
