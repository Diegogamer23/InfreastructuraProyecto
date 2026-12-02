# Evidencia de publicación — 1 de diciembre de 2026

Verificación inicial a las 19:07:34 UTC; estado publicado revalidado a las 21:04 UTC, diagnóstico IAM/región/costo a las 21:48 UTC, logs/métricas de Textract a las 22:12 UTC y frontend revalidado desde un clon fresco de `main` a las 22:35 UTC (17:35, America/Cancun). No se incluyen tokens, identificadores de usuario, contenido del ticket, Request ID ni contraseñas.

## CloudFormation y recursos

- Cuenta y región se verificaron directamente con AWS Core; el ID de cuenta se omite de la evidencia pública. Región: us-east-1.
- Pila Proyectoinfrainicial: UPDATE_COMPLETE, 38 recursos. Última actualización verificada: 2026-12-01 21:01:54.517 UTC.
- El inventario muestra 31 recursos previos más siete de tickets: ReceiptsBucket, ReceiptsBucketPolicy, ReceiptsIntegration, ReceiptsApiInvokePermission y tres rutas. Los eventos confirman su creación el 1 de diciembre entre 18:41 y 18:42 UTC. La actualización HandleTextractOptInError20261201v2 solo actualizó DemoFunction. El change set DynamicCardsLogArnScope20261201v1 después cambió solo metadata de CardsFunctionLoggingPolicy (`Replacement=False`); la pila terminó UPDATE_COMPLETE a las 21:02 UTC. No se reemplazaron ni eliminaron tablas, Cognito u otros recursos con datos.
- El template activo usa `AWS::Partition`, `AWS::Region` y `AWS::AccountId` para construir los ARN de logs de Cards, con el mismo alcance efectivo. AWS `GetTemplate` confirma que ya no contiene el ID de cuenta literal.
- Parámetro WebAppOrigin=https://d32bc7tq7qvtgu.cloudfront.net.
- Rutas POST /receipts/upload-url, POST /receipts/analyze y GET /receipts/{receiptId}: cada una aparece con AuthorizationType=JWT y el authorizer de Cognito existente. Las tres devolvieron 401 sin JWT.
- Bucket de tickets: proyectoinfrainicial-receiptsbucket-jv1zxmiuajek. AWS confirmó bloqueo público, cifrado AES256, CORS limitado al origen de CloudFront, lifecycle de 30 días para receipts/ y política DenyInsecureTransport.
- API CORS permite solo https://d32bc7tq7qvtgu.cloudfront.net.
- El rol de DemoFunction tiene dynamodb:PutItem y Query sobre TransactionsTable, s3:GetObject/PutObject bajo receipts/* y textract:AnalyzeExpense. No se cambió el alcance de GoalsTable.

## Artefactos Lambda

Prefijo original: s3://cf-templates-1gdqe4ayik5za-us-east-1/finanzas-claras/receipt-feature-20261130/final/. El paquete actualizado de DemoFunction y su plantilla anterior están bajo `final/optin-error-20261201/`; CardsFunction y BudgetsFunction conservan sus paquetes del prefijo original. La plantilla empaquetada que se usó en el cambio de metadata está bajo `final/update-cards-logs-scope-20261201/template.packaged.yaml`; los tres `S3Key` coinciden con ZIP existentes y verificados.

La plantilla empaquetada se cargó con cifrado AES256; AWS confirmó su existencia y tamaño de 21,882 bytes. No se volvieron a subir ZIPs sin cambios: se reutilizaron los tres objetos ya referenciados por CloudFormation.

| Lambda | ZIP | Handler en raíz | CodeSha256 desplegado = hash local base64 |
|---|---:|---|---|
| DemoFunction | 5,234 bytes | handler.py, receipt_service.py | Wxha6sts1nv9XTINp2At3m8DpKqtNbH0bZ+k4SSG15I= |
| CardsFunction | 2,125 bytes | handler.py | f9PRtk9F28NuHN42FANp8CqyFzofk6yiOQeu+NO99tQ= |
| BudgetsFunction | 1,883 bytes | handler.py | oEKCOu8VVDjBU5r6Q+z+N4Kdumh1A/VPwqZmzm/h6jE= |

## Frontend y CloudFront

- Bucket del sitio: finanzas-claras-web--20261109-4826.
- Distribución: EH4B047E53TRH; invalidación más reciente I9NS759J41SK012JS8F4HINLHP (`/*`): Completed.
- Se publicaron `assets/index-BjW_q1bi.js` (441,142 bytes; `application/javascript`) y `index.html` (700 bytes; `text/html; charset=utf-8`) con SSE AES256. Los objetos existentes no se borraron.
- A las 22:35 UTC, los 10 archivos de `frontend/dist/` del clon fresco de `main` respondieron HTTPS 200, con MIME correcto y SHA-256 idéntico byte a byte al build local. El HTML apunta al JS nuevo; el manifiesto incluye `share_target.action=/share-ticket`; `share-target-worker.js` y el CSS también coinciden.
- El bundle desplegado conserva `receiptId` si la carga terminó y el análisis falla, para permitir captura manual y asociación del ticket al guardar. Esto se verificó en el bundle servido; el flujo no se probó en un navegador con JWT Cognito.

## Prueba sintética limitada

- Se generó un PDF sintético de una página de 872 bytes, sin datos reales.
- POST S3 prefirmado: 204. HeadObject: PDF, 872 bytes, SSE AES256.
- Lectura temporal del propietario: URL de 300 segundos y descarga HTTPS 200. Otra identidad sintética recibió 404 después de desplegar el manejo de aislamiento.
- El objeto sintético se eliminó tras comprobar carga y lectura.
- Una única llamada de Lambda al flujo de análisis llegó a Textract AnalyzeExpense y recibió SubscriptionRequiredException. No se obtuvo borrador y no se repitió el análisis.
- Revisión de logs del 1 de diciembre: `/aws/lambda/Proyectoinfrainicial-DemoFunction` registra `SubscriptionRequiredException` a las 18:51:50.046 UTC; esa invocación empezó a las 18:51:49.421 y terminó a las 18:51:50.066. La búsqueda exacta desde el 30 de noviembre hasta el 1 de diciembre a las 19:31 UTC encontró una coincidencia.
- El mensaje literal del error en esa traza fue `The AWS Access Key Id needs a subscription for the service`. Apunta a un requisito de suscripción/entitlement del servicio para la credencial o cuenta, pero no se comprobó por separado el estado de esa suscripción ni un procedimiento de habilitación; no se intentó activarlo.
- Métricas CloudWatch `AWS/Textract`, dimensión `Operation=AnalyzeExpense`, para el minuto 18:51 UTC: `UserErrorCount` (Sum)=1 y `ResponseTime` (SampleCount)=1. AWS define `UserErrorCount` como respuestas HTTP 400–499 y señala que `ResponseTime` incluye solicitudes con error ([métricas de Textract](https://docs.aws.amazon.com/textract/latest/dg/cloudwatch-metricsdim.html), [monitoreo de Textract](https://docs.aws.amazon.com/textract/latest/dg/textract-monitoring.html)). Son métricas agregadas por cuenta/operación, no identifican por sí solas al llamador; coinciden en minuto con la excepción de Lambda y respaldan que AnalyzeExpense devolvió un error de usuario. No revelan la causa exacta.
- Service Quotas lista `AnalyzeExpense throttle limit in transactions per second` en 5 TPS para us-east-1. No es la excepción de throttling y no demuestra por sí sola el estado de suscripción.
- AWS documenta `OptInRequired` como un servicio que necesita habilitación para la cuenta ([errores comunes de Textract](https://docs.aws.amazon.com/textract/latest/APIReference/CommonErrors.html)). El código de DemoFunction traduce tanto `OptInRequired` como `SubscriptionRequiredException` a HTTP 503; la prueba unitaria cubre ambos códigos. Lambda se modificó en 2026-12-01 19:31:13 UTC, y su `CodeSha256` coincide con el ZIP local. Las tres rutas de tickets volvieron a responder 401 sin JWT después del cambio.
- Cost Explorer para Amazon Textract en el periodo 2026-12-01 a 2026-12-02 (fin exclusivo) devolvió USD 0.00 y UsageQuantity 0, con `Estimated=true`, tanto a las 19:20 como a las 21:48 UTC. Es una estimación del mismo día, no una factura final. No hay una página procesada confirmada.
- Simulación IAM actual: `textract:AnalyzeExpense` = `allowed`. El catálogo regional de AWS devuelve `isAvailableIn` para `Textract+AnalyzeExpense` en `us-east-1`. El error observado `SubscriptionRequiredException` no figura en los errores publicados de [AnalyzeExpense](https://docs.aws.amazon.com/textract/latest/APIReference/API_AnalyzeExpense.html) ni en [Common Error Types](https://docs.aws.amazon.com/textract/latest/APIReference/CommonErrors.html); el mensaje literal apunta a suscripción, pero no se verificó un estado de cuenta independiente. Las métricas confirman un error de usuario de AnalyzeExpense en el mismo minuto. No se cambió IAM, no se repitió el análisis ni se intentó habilitar el servicio.
- La consulta AWS Price List API del 1 de diciembre devolvió USD 0.01 por página en us-east-1 hasta el primer millón y USD 0.008 después. No hay AWS Budgets ni alertas configurados.
- En la verificación final a las 21:04 UTC las tres rutas sin JWT volvieron a responder 401; API Gateway mantiene `AuthorizationType=JWT` con el authorizer de Cognito.

La prueba de acceso sin token y la prueba sintética con claim de usuario no equivalen a una sesión Cognito firmada. No se probó un flujo de navegador autenticado ni se escribió un movimiento de prueba en la cuenta financiera.

## Verificaciones locales

- Backend: 9 pruebas unitarias pasaron y `compileall` terminó sin errores.
- Frontend: `npm run lint` y `npm run build` con las tres variables públicas de `.env.example` pasaron.
- CloudFormation: `cfn-lint --non-zero-exit-code error Proyecto_Infra/template.packaged.yaml` pasó. Sobre la fuente se reportaron solo tres advertencias `W3002` de CodeUri local, con código de salida 0.
- Reejecución final en el árbol actual el 1 de diciembre: `npm run lint`, `npm run build` con las tres variables públicas, `python -m unittest discover -s backend/tests -v` (9/9) y cfn-lint sobre `template.packaged.yaml` pasaron. Las dependencias de verificación se instalaron en `backend/.venv`, ignorado por Git.
- Desde el clon fresco de `origin/main` se repitieron `npm ci`, `npm run lint`, `npm run build` con las tres variables públicas, 9/9 pruebas de backend, `compileall` y cfn-lint del template empaquetado recuperado del prefijo S3 ya usado por CloudFormation; todo pasó. cfn-lint sobre `template.yaml` también salió 0, con tres avisos `W3002` por CodeUri local.
- El build usó las tres variables públicas de frontend/.env.example; no se versionaron archivos .env.
- Al preparar esta evidencia, `main` local llevaba tres commits de la función por delante de `origin/main`; GitHub no otorgaba permiso Write a la cuenta conectada. Los recursos AWS ya estaban desplegados desde artefactos empaquetados; el push Git seguía pendiente.
- Tras obtener Write, se subieron los cuatro commits pendientes sin force y se confirmó el 1 de diciembre a las 21:49 UTC que `main` y `origin/main` coincidían en `12d8b6e70bdf5699d80833f81e26cedc46f5b420`. La actualización de diagnóstico posterior también llegó a `origin/main` como `8b3f13ff4c448e5717750abd9f94bf0655a305a6`; antes de esta revalidación, no había commits pendientes.

## Actualización final: OCR local, 1 de diciembre de 2026

Para evitar depender del entitlement de Textract o cambiar el plan de la cuenta, se reemplazó la lectura en AWS por Tesseract.js en el navegador. Esta sección describe el estado posterior al cambio; los eventos y pruebas anteriores de Textract se conservan arriba como historial.

- La pila `Proyectoinfrainicial` terminó en `UPDATE_COMPLETE`. El cambio quitó `POST /receipts/analyze`, su salida y el permiso IAM `textract:AnalyzeExpense`. No se eliminaron tablas ni datos; la pila quedó con 37 recursos.
- API Gateway presenta ocho rutas activas y las ocho usan el authorizer JWT de Cognito. `POST /receipts/upload-url` devolvió HTTP 401 sin token, confirmando que sigue protegido.
- La nueva versión de `DemoFunction` está activa en Python 3.12 y mantiene el flujo de carga privada a S3 y guardado del movimiento. El backend no llama a Textract.
- Se publicó `frontend/dist` en el bucket del sitio mediante sincronización sin opción de borrado. CloudFront completó la invalidación. La portada, `/app/movements`, el worker OCR, el WebAssembly y el modelo español respondieron HTTP 200.
- Comprobaciones locales posteriores al cambio: siete pruebas frontend, seis pruebas backend, ESLint, build Vite y `compileall` pasaron. `cfn-lint --non-zero-exit-code error Proyecto_Infra/template.yaml` terminó con código 0 y tres avisos `W3002` relacionados con `CodeUri` local que se resuelve al empaquetar.
- No se volvió a llamar a Textract. El OCR de foto no tiene cobro por página; el alojamiento estático, las llamadas de API, las cargas S3 y DynamoDB siguen sujetos al consumo normal de AWS.
- Sigue pendiente la prueba con una sesión Cognito real: autenticarse en el sitio, escanear un ticket propio, revisar el borrador, guardar el movimiento y abrir el adjunto. También falta validar compartir desde un teléfono con la PWA instalada. Las pruebas automatizadas y los chequeos HTTP no sustituyen esa comprobación de usuario.

## Corrección de CORS para pruebas locales

Al probar una carga desde `http://127.0.0.1:5173`, el navegador mostró un error de conexión con S3. La inspección confirmó que el bucket solo permitía el origen CloudFront; la llamada a la API se hace por el proxy local y el bloqueo ocurría en la carga directa del archivo a S3.

- Se añadió únicamente `http://127.0.0.1:5173` a `AllowedOrigins` del bucket privado. Los métodos permitidos y la política del bucket no cambiaron; CORS no concede acceso sin la URL prefirmada emitida tras validar Cognito.
- CloudFormation terminó en `UPDATE_COMPLETE`; no se reemplazó ni eliminó ningún recurso.
- La preflight de navegador para `POST` desde el origen local respondió HTTP 200 y devolvió `Access-Control-Allow-Origin: http://127.0.0.1:5173`. El servidor Vite local también respondió HTTP 200.
- Falta que la persona vuelva a elegir su archivo en el formulario para confirmar una carga prefirmada real desde su sesión Cognito.
