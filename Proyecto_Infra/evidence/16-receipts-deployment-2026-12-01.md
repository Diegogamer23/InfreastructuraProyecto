# Evidencia de publicación — 1 de diciembre de 2026

Verificado a las 19:07:34 UTC (14:07:34, America/Cancun). No se incluyen tokens, identificadores de usuario, contenido del ticket ni contraseñas.

## CloudFormation y recursos

- Cuenta: 014675907640; región: us-east-1.
- Pila Proyectoinfrainicial: UPDATE_COMPLETE, 38 recursos. Última actualización: 2026-12-01 18:59:20.733 UTC.
- Se revisó un change set de siete recursos nuevos sin reemplazos ni eliminaciones; las tablas y recursos de Cognito se conservaron. El change set de actualización posterior solo modificó código de Lambdas e integraciones, sin reemplazos ni eliminaciones.
- Parámetro WebAppOrigin=https://d32bc7tq7qvtgu.cloudfront.net.
- Rutas POST /receipts/upload-url, POST /receipts/analyze y GET /receipts/{receiptId}: cada una aparece con AuthorizationType=JWT y el authorizer de Cognito existente. Las tres devolvieron 401 sin JWT.
- Bucket de tickets: proyectoinfrainicial-receiptsbucket-jv1zxmiuajek. AWS confirmó bloqueo público, cifrado AES256, CORS limitado al origen de CloudFront, lifecycle de 30 días para receipts/ y política DenyInsecureTransport.
- API CORS permite solo https://d32bc7tq7qvtgu.cloudfront.net.
- El rol de DemoFunction tiene dynamodb:PutItem y Query sobre TransactionsTable, s3:GetObject/PutObject bajo receipts/* y textract:AnalyzeExpense. No se cambió el alcance de GoalsTable.

## Artefactos Lambda

Prefijo: s3://cf-templates-1gdqe4ayik5za-us-east-1/finanzas-claras/receipt-feature-20261130/final/.

| Lambda | ZIP | Handler en raíz | CodeSha256 desplegado = hash local base64 |
|---|---:|---|---|
| DemoFunction | 5,229 bytes | handler.py, receipt_service.py | VcbxHYKUa3UjaPco7pdSabZQwihjUBZkRXMA4Qopl+g= |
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
- A las 19:20 UTC, Cost Explorer para Amazon Textract en el periodo 2026-12-01 a 2026-12-02 (fin exclusivo) devolvió USD 0.00 y UsageQuantity 0, con Estimated=true. Es una estimación del mismo día, no una factura final. No hay una página procesada confirmada.

La prueba de acceso sin token y la prueba sintética con claim de usuario no equivalen a una sesión Cognito firmada. No se probó un flujo de navegador autenticado ni se escribió un movimiento de prueba en la cuenta financiera.

## Verificaciones locales

- Backend: 9 pruebas unitarias, todas pasaron.
- Frontend: npm run lint, npm run build y npm audit pasaron; producción sin vulnerabilidades.
- CloudFormation: cfn-lint --non-zero-exit-code error sobre template.packaged.yaml: pasó.
- El build usó las tres variables públicas de frontend/.env.example; no se versionaron archivos .env.
