# Finanzas Claras — infraestructura AWS

## Estado comprobado al 1 de diciembre de 2026

La pila y el sitio se comprobaron directamente después de la publicación. La infraestructura de tickets está desplegada. La única solicitud sintética a Textract terminó con `SubscriptionRequiredException`, así que no se obtuvo un borrador.

| Parte | Estado comprobado |
|---|---|
| Cuenta y región | Identidad AWS verificada mediante AWS Core; ID omitido de la documentación pública. Región `us-east-1`. |
| CloudFormation Proyectoinfrainicial | UPDATE_COMPLETE, 38 recursos; última actualización 2026-12-01 21:01:54 UTC |
| API Gateway HTTP API | 9 rutas; las 3 rutas de tickets usan el JWT authorizer de Cognito |
| Lambda | 3 funciones Python 3.12; DemoFunction tiene timeout de 30 s |
| Tablas bajo demanda | TransactionsTable, CardsTable y BudgetsTable; no se reemplazaron |
| Cognito | User Pool y cliente existentes; no se modificaron |
| Bucket privado de tickets | proyectoinfrainicial-receiptsbucket-jv1zxmiuajek |
| Sitio | https://d32bc7tq7qvtgu.cloudfront.net, distribución EH4B047E53TRH |
| Bucket del sitio | finanzas-claras-web--20261109-4826, publicado fuera de CloudFormation |
| GoalsTable | Sigue separada de la pila; no se consultó ni modificó |

El inventario de CloudFormation confirma 38 recursos: los 31 anteriores y siete recursos nuevos para tickets (bucket y política privada, integración, permiso y tres rutas). Los eventos confirman que se crearon el 1 de diciembre entre 18:41 y 18:42 UTC. La actualización de 19:31 UTC solo actualizó `DemoFunction`; no cambió el inventario. El change set se revisó sin reemplazos ni eliminaciones de tablas, Cognito u otros recursos con datos. Los commits locales relacionados todavía no estaban en `origin/main` durante esta verificación: el despliegue de AWS se hizo directamente desde artefactos empaquetados.

La evidencia resumida está en [evidence/16-receipts-deployment-2026-12-01.md](evidence/16-receipts-deployment-2026-12-01.md).

## Diagrama

El diagrama editable está en [architecture.mmd](architecture.mmd). Incluye la carga directa a S3 y la limitación actual de acceso a Textract.

## Recursos y responsabilidades

| Servicio | Uso |
|---|---|
| S3 y CloudFront | El bucket del sitio sirve el frontend estático. Un bucket distinto guarda tickets temporalmente. |
| Amazon Cognito | Administra registro e inicio de sesión y emite los JWT. |
| API Gateway HTTP API | Valida JWT antes de invocar las rutas. CORS se limita al origen de CloudFront. |
| Lambda DemoFunction | Movimientos y rutas de tickets; guarda en TransactionsTable. |
| Lambda BudgetsFunction | Consulta y guarda presupuestos. |
| Lambda CardsFunction | Consulta y guarda tarjetas manuales; no persiste PAN/CVV. |
| DynamoDB | Tres tablas existentes, PAY_PER_REQUEST; el usuario se guarda bajo el claim sub. |
| Amazon Textract | `AnalyzeExpense` está configurado. IAM simula `allowed` y el catálogo regional confirma `isAvailableIn` en `us-east-1`; la única llamada recibió `SubscriptionRequiredException` con el mensaje `The AWS Access Key Id needs a subscription for the service`. La métrica agregada registró una muestra y un `UserErrorCount` en el mismo minuto. El mensaje apunta a un requisito de suscripción, pero no se verificó por separado el estado de la cuenta. No se obtuvo borrador ni se repitió la llamada. DemoFunction traduce `OptInRequired` y `SubscriptionRequiredException` a HTTP 503. |
| CloudWatch Logs | Retención configurada en siete días. |
| CloudFormation | Administra la API, Cognito, Lambdas, tablas, roles, bucket y rutas. |

## Sitio y API publicados

Se subieron los 10 archivos de frontend/dist/ al bucket del sitio, con rutas y tipos MIME explícitos, sin borrar objetos previos. La invalidación /* de CloudFront EH4B047E53TRH terminó en Completed el 1 de diciembre de 2026.

Comprobaciones HTTPS posteriores a la invalidación:

- /: HTTP 200, HTML servido como text/html.
- /manifest.webmanifest: HTTP 200, application/manifest+json; el JSON anuncia /share-ticket con método POST.
- /share-target-worker.js: HTTP 200, application/javascript; el contenido incluye el manejador de archivos compartidos.
- Los assets hash del build JS y CSS: HTTP 200 con sus tipos MIME.
- Las tres rutas de tickets respondieron HTTP 401 sin JWT, también después de la actualización final de Lambda. API Gateway declara AuthorizationType=JWT para cada una.

## Rutas API activas

Las seis rutas preexistentes y las tres rutas de tickets están protegidas por el authorizer JWT de Cognito.

| Método y ruta | Función | Uso |
|---|---|---|
| GET /transactions | DemoFunction | Lista movimientos del usuario |
| POST /transactions | DemoFunction | Guarda movimiento y, si aplica, receiptId e impuestos |
| GET /budgets | BudgetsFunction | Lista presupuestos |
| POST /budgets | BudgetsFunction | Guarda presupuesto |
| GET /cards | CardsFunction | Lista tarjetas |
| POST /cards | CardsFunction | Guarda tarjeta |
| POST /receipts/upload-url | DemoFunction | Emite carga prefirmada de cinco minutos |
| POST /receipts/analyze | DemoFunction | Verifica propiedad y solicita AnalyzeExpense |
| GET /receipts/{receiptId} | DemoFunction | Emite URL de lectura de cinco minutos solo para el propietario |

API base: https://3wsywaa6oh.execute-api.us-east-1.amazonaws.com

## Seguridad y límites comprobados

- El bucket de tickets bloquea acceso público, cifra con AES-256, deniega transporte inseguro, limita CORS al origen de CloudFront y elimina los objetos bajo receipts/ tras 30 días.
- La API permite CORS solo desde https://d32bc7tq7qvtgu.cloudfront.net. El rol de DemoFunction accede a objetos bajo receipts/* y a textract:AnalyzeExpense.
- La Lambda obtiene userId del claim sub de Cognito. Los bytes van del navegador a S3 con POST prefirmado; no pasan por API Gateway.
- Un PDF sintético de 872 bytes se cargó mediante POST prefirmado (HTTP 204). Se comprobó cifrado AES256, lectura del propietario (HTTP 200) y rechazo de otra identidad (HTTP 404). El objeto sintético se eliminó después.
- Si S3 confirma la carga pero el análisis falla, el frontend conserva `receiptId` para completar el gasto manualmente y asociar el ticket al movimiento. Este fallback está publicado; no se verificó con una sesión Cognito real.
- La llamada única de prueba a Textract devolvió SubscriptionRequiredException; el log de Lambda y las métricas de AnalyzeExpense sitúan un error 4xx en el mismo minuto, sin identificar la causa exacta. No produjo borrador y no se repitió. Cost Explorer reportó USD 0.00 estimados y uso 0 para Textract el 1 de diciembre; la cifra del mismo día es provisional, no una factura final.
- No se confirmó una sesión Cognito de demostración aislada. Por eso no se probó una llamada autorizada desde el navegador ni se guardó un movimiento en AWS. La asociación de receiptId e impuestos se cubre con pruebas unitarias.
- Web Share Target está configurado y sus archivos se sirven, pero solo aparece cuando la app web está instalada y el navegador/sistema admite Web Share Target. No se probó desde un teléfono.
- No hay AWS Budgets ni alertas de presupuesto configurados.

## Verificaciones locales

- 9 pruebas de backend: pasaron, incluida la traducción de SubscriptionRequiredException y OptInRequired a HTTP 503.
- npm run lint: pasó.
- npm run build con los tres valores públicos de frontend/.env.example: pasó.
- cfn-lint --non-zero-exit-code error sobre la plantilla empaquetada final: pasó.
- Los ZIP sitúan handler.py y receipt_service.py en la raíz esperada por Lambda. CodeSha256 de DemoFunction es Wxha6sts1nv9XTINp2At3m8DpKqtNbH0bZ+k4SSG15I= y coincide con el ZIP corregido; los hashes de Cards y Budgets siguen coincidiendo con sus ZIP desplegados.
- npm audit y npm audit --omit=dev: sin vulnerabilidades después de actualizar dependencias de desarrollo dentro de sus rangos.

## Alcance histórico

El recorte de noviembre retiró PlanningFunction, sus rutas y recursos, y dejó 31 recursos, tres Lambdas y seis rutas. La tabla GoalsTable permanece fuera de la pila por separado; la aplicación no la usa.

El scaffold de CDK en [cdk/](cdk/README.md) no está desplegado y no sustituye al flujo actual de CloudFormation.

La consulta AWS Price List API del 1 de diciembre de 2026 devolvió para Textract AnalyzeExpense en us-east-1 USD 0.01 por página hasta el primer millón y USD 0.008 por página después. Cost Explorer mostró USD 0.00 y uso 0 el día de la prueba, con `Estimated=true`; no es una factura final. No hay una página procesada confirmada.

## Actualizar infraestructura

El despliegue comprobado usa el bucket de artefactos cf-templates-1gdqe4ayik5za-us-east-1 y el prefijo finanzas-claras/receipt-feature-20261130/final/. La plantilla empaquetada más reciente está bajo `final/update-cards-logs-scope-20261201/template.packaged.yaml` y referencia ZIPs ya existentes cuyo contenido y rutas se comprobaron. El change set `DynamicCardsLogArnScope20261201v1` se revisó con una sola modificación de metadata y sin reemplazos; la pila terminó `UPDATE_COMPLETE` a las 21:02 UTC. Para futuras actualizaciones, configura WebAppOrigin con el origen del sitio y revisa todas las acciones antes de ejecutar.
