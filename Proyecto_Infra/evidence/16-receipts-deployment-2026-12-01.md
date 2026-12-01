# Evidencia de publicación — 1 de diciembre de 2026

Verificación inicial a las 19:07:34 UTC (14:07:34, America/Cancun); Lambda y rutas se revalidaron entre 19:31 y 19:33 UTC. No se incluyen tokens, identificadores de usuario, contenido del ticket ni contraseñas.

## CloudFormation y recursos

- Cuenta: 014675907640; región: us-east-1.
- Pila Proyectoinfrainicial: UPDATE_COMPLETE, 38 recursos. Última actualización verificada: 2026-12-01 19:31:07.654 UTC.
- Se revisó un change set de siete recursos nuevos sin reemplazos ni eliminaciones; las tablas y recursos de Cognito se conservaron. La última actualización usó HandleTextractOptInError20261201v2 y solo modificó DemoFunction, ReceiptsIntegration y TransactionsIntegration (Replacement=False); no tocó tablas, Cognito, CardsFunction ni BudgetsFunction.
- Parámetro WebAppOrigin=https://d32bc7tq7qvtgu.cloudfront.net.
- Rutas POST /receipts/upload-url, POST /receipts/analyze y GET /receipts/{receiptId}: cada una aparece con AuthorizationType=JWT y el authorizer de Cognito existente. Las tres devolvieron 401 sin JWT.
- Bucket de tickets: proyectoinfrainicial-receiptsbucket-jv1zxmiuajek. AWS confirmó bloqueo público, cifrado AES256, CORS limitado al origen de CloudFront, lifecycle de 30 días para receipts/ y política DenyInsecureTransport.
- API CORS permite solo https://d32bc7tq7qvtgu.cloudfront.net.
- El rol de DemoFunction tiene dynamodb:PutItem y Query sobre TransactionsTable, s3:GetObject/PutObject bajo receipts/* y textract:AnalyzeExpense. No se cambió el alcance de GoalsTable.

## Artefactos Lambda

Prefijo original: s3://cf-templates-1gdqe4ayik5za-us-east-1/finanzas-claras/receipt-feature-20261130/final/. El paquete actualizado de DemoFunction y su plantilla empaquetada están bajo `final/optin-error-20261201/`; CardsFunction y BudgetsFunction conservan sus paquetes del prefijo original.

| Lambda | ZIP | Handler en raíz | CodeSha256 desplegado = hash local base64 |
|---|---:|---|---|
| DemoFunction | 5,234 bytes | handler.py, receipt_service.py | Wxha6sts1nv9XTINp2At3m8DpKqtNbH0bZ+k4SSG15I= |
| CardsFunction | 2,125 bytes | handler.py | f9PRtk9F28NuHN42FANp8CqyFzofk6yiOQeu+NO99tQ= |
| BudgetsFunction | 1,883 bytes | handler.py | oEKCOu8VVDjBU5r6Q+z+N4Kdumh1A/VPwqZmzm/h6jE= |

## Frontend y CloudFront

- Bucket del sitio: finanzas-claras-web--20261109-4826.
- Distribución: EH4B047E53TRH; invalidación I541Q9J7PW4Z5ETK3Z20EE2TVK: Completed.
- /: 200; /manifest.webmanifest: 200, application/manifest+json, share_target.action=/share-ticket; /share-target-worker.js: 200, application/javascript.
- Assets hash de JS y CSS: 200 con MIME de JavaScript y CSS.

## Prueba sintética limitada

- Se generó un PDF sintético de una página de 872 bytes, sin datos reales.
- POST S3 prefirmado: 204. HeadObject: PDF, 872 bytes, SSE AES256.
- Lectura temporal del propietario: URL de 300 segundos y descarga HTTPS 200. Otra identidad sintética recibió 404 después de desplegar el manejo de aislamiento.
- El objeto sintético se eliminó tras comprobar carga y lectura.
- Una única llamada de Lambda al flujo de análisis llegó a Textract AnalyzeExpense y recibió SubscriptionRequiredException. No se obtuvo borrador y no se repitió el análisis.
- AWS documenta `OptInRequired` como un servicio que necesita habilitación para la cuenta ([errores comunes de Textract](https://docs.aws.amazon.com/textract/latest/APIReference/CommonErrors.html)). El código de DemoFunction traduce tanto `OptInRequired` como `SubscriptionRequiredException` a HTTP 503; la prueba unitaria cubre ambos códigos. Lambda se modificó en 2026-12-01 19:31:13 UTC, y su `CodeSha256` coincide con el ZIP local. Las tres rutas de tickets volvieron a responder 401 sin JWT después del cambio.
- A las 19:20 UTC, Cost Explorer para Amazon Textract en el periodo 2026-12-01 a 2026-12-02 (fin exclusivo) devolvió USD 0.00 y UsageQuantity 0, con Estimated=true. Es una estimación del mismo día, no una factura final. No hay una página procesada confirmada.

La prueba de acceso sin token y la prueba sintética con claim de usuario no equivalen a una sesión Cognito firmada. No se probó un flujo de navegador autenticado ni se escribió un movimiento de prueba en la cuenta financiera.

## Verificaciones locales

- Backend: 9 pruebas unitarias, todas pasaron.
- Frontend: npm run lint, npm run build y npm audit pasaron; producción sin vulnerabilidades.
- CloudFormation: cfn-lint --non-zero-exit-code error sobre template.packaged.yaml: pasó.
- El build usó las tres variables públicas de frontend/.env.example; no se versionaron archivos .env.
