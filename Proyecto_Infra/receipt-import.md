# Tickets y gastos desde una foto

## Estado desplegado al 1 de diciembre de 2026

La plantilla, las tres rutas protegidas y el frontend están desplegados. El bucket de tickets privado está operativo. Una prueba sintética confirmó la carga directa a S3, una URL de lectura temporal para el propietario y el rechazo de otra identidad. La única llamada a Textract devolvió SubscriptionRequiredException; por ello, la cuenta AWS no devolvió un borrador y no se puede afirmar que el flujo completo esté disponible. DemoFunction mapea `SubscriptionRequiredException` y `OptInRequired` a HTTP 503 para mostrar un error recuperable.

Cuando S3 confirma la carga pero el análisis falla, el frontend conserva `receiptId` y permite completar el gasto manualmente para guardarlo asociado al ticket. La versión desplegada incluye este fallback; todavía no se probó con una sesión Cognito real.

La evidencia de CloudFormation, CloudFront y las comprobaciones está en [evidence/16-receipts-deployment-2026-12-01.md](evidence/16-receipts-deployment-2026-12-01.md).

## Flujo previsto

1. La persona inicia sesión con Cognito. El frontend usa el ID token para llamar a API Gateway.
2. POST /receipts/upload-url genera un identificador y una carga prefirmada de S3 que dura cinco minutos. Acepta JPG, PNG o PDF y limita el tamaño a 10 MB.
3. El navegador envía el archivo directamente a ReceiptsBucket; los bytes no pasan por API Gateway.
4. POST /receipts/analyze construye la clave con el sub del JWT validado, comprueba el objeto bajo la carpeta de esa persona y llama a Textract AnalyzeExpense.
5. Si Textract está disponible, el formulario muestra comercio, total, fecha e impuestos como sugerencias editables. La persona revisa los datos antes de guardar.
6. POST /transactions guarda el movimiento en la tabla existente TransactionsTable, con receiptId e impuestos opcionales. No se agrega una tabla para tickets.
7. GET /receipts/{receiptId} comprueba propiedad y devuelve una URL de lectura temporal de cinco minutos.

No se pasó una sesión Cognito real a las rutas en esta verificación. API Gateway declara JWT y las llamadas sin token devolvieron 401; la prueba de S3 invocó directamente la Lambda con una identidad sintética. No se guardó ningún movimiento en datos financieros reales.

## Cámara, archivos y compartir

La página ofrece capture="environment" para tomar una foto con la cámara, además de selector de JPG, PNG y PDF. El flujo revisa límite de 10 MB y muestra errores de autenticación, carga, formato y análisis. El formulario es de una columna en pantallas pequeñas y conserva el historial de movimientos existente.

El manifiesto define Web Share Target en /share-ticket y el service worker recibe el archivo en la caché local del navegador. Para recibir un archivo desde el menú del teléfono, Finanzas Claras debe estar instalada como aplicación web; además, el navegador y el sistema operativo deben admitir Web Share Target. La cámara y el selector normal no dependen de esa función. Se comprobó que manifiesto y worker se sirven desde CloudFront; no se hizo una prueba desde un teléfono instalado.

Los archivos compartidos se mantienen temporalmente en el navegador hasta abrir el formulario, se consumen una sola vez y se rechazan si superan 10 MB o tienen más de 30 minutos.

## Alcance y seguridad

- Formatos permitidos: JPG, PNG o PDF de una página, máximo 10 MB. La operación síncrona de Textract es la que analiza el documento; los formatos o límites no compatibles se devuelven como error para permitir captura manual.
- S3 bloquea acceso público, cifra en reposo con AES256, deniega transporte HTTP, limita CORS al origen https://d32bc7tq7qvtgu.cloudfront.net y elimina objetos bajo receipts/ a los 30 días.
- userId viene del claim sub; la Lambda no confía en identificadores enviados por el navegador.
- El rol de DemoFunction limita S3 a receipts/* y solicita solo textract:AnalyzeExpense para lectura.
- No hay claves AWS en el frontend. Las URL prefirmadas de carga y lectura duran cinco minutos.
- El texto del ticket no se escribe en CloudWatch. Los errores de formato o lectura permiten capturar el gasto manualmente.
- Textract puede reconocer campos incorrectamente. El total queda vacío si la confianza es menor de 65 o si la moneda detectada no es MXN; la persona debe revisar y corregir el borrador.
- Si otro usuario intenta leer un objeto fuera de su prefijo, la API interna responde como no encontrado y no genera una URL.
- No hay una ruta para borrar tickets al instante; el ciclo de vida de S3 los elimina después de 30 días.

## Verificación de esta versión

- 9 pruebas unitarias de backend pasaron, incluidas propiedad del objeto, URL temporal, asociación de receiptId e impuestos y ambos errores de habilitación de Textract.
- Lint y build del frontend pasaron con los valores públicos de frontend/.env.example.
- cfn-lint --non-zero-exit-code error pasó sobre la plantilla empaquetada final.
- Las rutas nuevas aparecen protegidas con JWT; llamadas sin JWT a las tres rutas devolvieron 401.
- Con un PDF sintético de una página se comprobó carga S3 (HTTP 204), cifrado AES256, lectura del propietario (HTTP 200) y respuesta 404 para otra identidad. El objeto se eliminó tras la prueba.
- La única solicitud a Textract terminó con `SubscriptionRequiredException` y no devolvió borrador. No se repitió el análisis. La escritura de un movimiento real no se probó.
- Revalidación AWS a las 22:12 UTC: el log de `/aws/lambda/Proyectoinfrainicial-DemoFunction` registra `SubscriptionRequiredException` a las 18:51:50.046 UTC, con el mensaje literal `The AWS Access Key Id needs a subscription for the service`. El mensaje apunta a un requisito de suscripción/entitlement, aunque no se verificó por separado su estado ni un procedimiento de habilitación. Para el minuto 18:51 UTC, las métricas `AWS/Textract` con `Operation=AnalyzeExpense` devuelven `UserErrorCount` Sum=1 y `ResponseTime` SampleCount=1. Son agregadas por cuenta y operación, coinciden con el evento de Lambda y confirman un error 4xx de AnalyzeExpense, sin identificar por sí solas al llamador. `SimulatePrincipalPolicy` devuelve `allowed` para `textract:AnalyzeExpense`, el catálogo regional devuelve `isAvailableIn` en `us-east-1` y Service Quotas lista AnalyzeExpense en 5 TPS. El código de error no aparece en la referencia de [AnalyzeExpense](https://docs.aws.amazon.com/textract/latest/APIReference/API_AnalyzeExpense.html) ni en [Common Error Types](https://docs.aws.amazon.com/textract/latest/APIReference/CommonErrors.html). No se cambió IAM, no se repitió la solicitud ni se intentó habilitar el servicio.
- Después de la actualización final de Lambda, las tres rutas volvieron a responder HTTP 401 sin JWT.

## Coste y situación de Textract

La única solicitud de prueba a AnalyzeExpense ocurrió el 1 de diciembre de 2026 y devolvió `SubscriptionRequiredException` antes de producir un borrador. Cost Explorer se consultó ese día para Amazon Textract y devolvió USD 0.00 y UsageQuantity 0, con `Estimated=true` para el periodo 2026-12-01 (fin exclusivo 2026-12-02). La reconsulta de las 21:48 UTC mantuvo el mismo resultado. Es una estimación provisional, no la factura final; no hay una página procesada confirmada.

La consulta regional de AWS Price List API para Textract AnalyzeExpense en US East (N. Virginia) confirmó USD 0.01 por página hasta el primer millón y USD 0.008 por página después. La página de precios de AWS describe además una oferta de 100 páginas mensuales para clientes nuevos durante los primeros tres meses; no se verificó que esta cuenta califique. Cost Explorer mostró USD 0.00 y uso 0 para el día de la prueba, con `Estimated=true`; no es una factura final. La llamada de prueba falló antes de devolver un resultado y no hay una página procesada confirmada. [AWS Textract Pricing](https://aws.amazon.com/textract/pricing/).

## Qué falta para completar el flujo

1. El servicio debe dejar de devolver `SubscriptionRequiredException` antes de que pueda verificarse el borrador. En esta revisión no se encontró una corrección documentada de IAM o región; no se repitió la solicitud ni se intentó habilitar el servicio. Si el servicio vuelve a responder, se usará como máximo un único ticket sintético.
2. Obtener una sesión Cognito de demostración aislada para probar el recorrido autorizado desde el navegador y, si se requiere, el guardado en una tabla de prueba.
3. Probar Web Share Target en un dispositivo con Finanzas Claras instalada. En navegadores no compatibles se mantiene la cámara y la selección normal de archivos.

No hay AWS Budgets ni alertas de presupuesto configurados. La prueba no produjo costo Textract observado en Cost Explorer al momento de la consulta; el valor sigue siendo una estimación provisional.
