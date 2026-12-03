# Finanzas Claras

Aplicación web académica para registrar ingresos y gastos, consultar movimientos y organizar presupuestos y tarjetas. No se conecta a bancos, no mueve dinero y no guarda números de tarjeta ni CVV.

## Funciones

- Registro, confirmación de correo e inicio de sesión con Amazon Cognito.
- Captura de ingresos y gastos actuales o planeados, presupuestos y tarjetas.
- Lectura local de tickets de gasto con Tesseract.js; la persona revisa y confirma los datos.
- Comprobantes de gastos e ingresos guardados en un bucket S3 privado. Desde el historial se pueden abrir, descargar o quitar.
- Bandeja opcional de tickets recibidos por Telegram: se vincula una cuenta, se revisa el archivo dentro de la app y se confirma antes de crear el gasto.
- Cada ingreso o gasto puede asociarse a una tarjeta registrada; el backend comprueba que pertenezca a la cuenta que inició sesión.
- Tarjetas de crédito o débito; las tarjetas se pueden desactivar sin borrar su historial y solo las activas aparecen al registrar un movimiento.
- Reporte mensual por tarjeta, proyección sencilla basada en historial y botón para marcar un gasto previsto como realizado.
- No hay avisos ni recordatorios, conexión bancaria ni pagos.

## Integraciones añadidas y límites

- **Reconocimiento de tickets:** Tesseract.js lee imágenes y PDF en el navegador. Propone campos para revisar; no garantiza una extracción perfecta y no usa Textract ni Bedrock.
- **Comprobantes:** S3 privado guarda los adjuntos; Lambda entrega permisos temporales de carga/lectura y vincula cada archivo al movimiento en DynamoDB.
- **Telegram:** API Gateway recibe el webhook y una Lambda lo valida; DynamoDB conserva la vinculación y la bandeja temporal, S3 guarda tickets pendientes, y SSM Parameter Store guarda el token y secreto del bot como SecureString. La persona confirma el movimiento dentro de la app.
- **Reporte y estimación:** el reporte usa movimientos asociados a tarjeta; la proyección es el promedio de hasta tres meses completos disponibles. Ambas funciones usan los últimos 100 movimientos que devuelve la API; no son análisis contables garantizados.
- **Tarjetas:** se pueden registrar como crédito o débito. Para débito, el saldo es manual; no se consulta al banco. Desactivar conserva los movimientos previos y evita elegir esa tarjeta en registros nuevos.
- **Avisos:** no se implementan alertas ni recordatorios de vencimientos.
- **Gasto previsto:** al marcarlo realizado, la API lo actualiza una sola vez y conserva la fecha planeada como referencia.
- **Dominio propio:** pendiente de que el equipo proporcione y controle un dominio. Requiere configurar DNS y un certificado para CloudFront; no se compró ni añadió porque puede generar cargos.

El código y la plantilla se deben desplegar/publicar para que estas funciones estén disponibles en el sitio en producción. Las nuevas funciones de aplicación no crean por sí solas infraestructura AWS adicional, salvo la ruta `PATCH` y el permiso de lectura de la tabla de tarjetas para validar su pertenencia.

## Flujo de comprobantes

1. React permite tomar una foto o elegir una imagen/PDF de hasta 10 MB.
2. Para gastos, el navegador propone comercio, total, impuesto y fecha con OCR local. Nómina y otros ingresos se capturan manualmente.
3. La app solicita una URL temporal a API Gateway. Lambda valida la cuenta y genera la carga firmada para el bucket privado.
4. Al guardar el movimiento, Lambda verifica el archivo, lo conserva bajo el prefijo del usuario y registra su identificador en DynamoDB.
5. En el historial, otra ruta autenticada genera una URL de lectura o descarga que vence en cinco minutos.
6. Las cargas abandonadas se eliminan a los 30 días. Los comprobantes ya asociados permanecen hasta que el usuario los quite.

## Flujo de Telegram

1. Desde Movimientos se genera un código aleatorio de un solo uso, válido por 10 minutos.
2. La persona vincula su cuenta desde el chat privado del bot.
3. El webhook comprueba el secreto compartido con Telegram, rechaza chats grupales y usuarios no vinculados, y guarda la imagen/PDF de hasta 10 MB en una bandeja privada temporal.
4. La app descarga el archivo para leerlo con el OCR local. La persona revisa y confirma el gasto; no se registra automáticamente.
5. La copia pendiente se elimina al importar o vence a los 30 días.

Telegram necesita un bot creado con BotFather, su nombre público y dos valores SecureString en SSM Parameter Store. La guía está en [`Proyecto_Infra/telegram-import.md`](Proyecto_Infra/telegram-import.md). No se usa Textract ni Bedrock; el OCR funciona en el navegador para evitar cargos por documento.

## Arquitectura

```mermaid
flowchart LR
  U[Persona] --> CDN[CloudFront]
  CDN --> Site[S3 sitio React]
  Site --> Browser[React en navegador]
  Browser --> Cognito[Cognito: cuenta y sesión]
  Browser -->|JWT| API[API Gateway HTTP]
  API -->|Valida JWT| Cognito
  API --> Tx[Lambda movimientos y comprobantes]
  API --> Cards[Lambda tarjetas: crédito/débito y estado]
  API --> Budgets[Lambda presupuestos]
  Tx --> DB[(DynamoDB movimientos)]
  Cards --> CardsDB[(DynamoDB tarjetas)]
  Budgets --> BudgetDB[(DynamoDB presupuestos)]
  Tx --> Files[(S3 privado: comprobantes)]
  Browser -->|OCR local| OCR[Tesseract.js]
  Telegram[Telegram] -->|Webhook con secreto| BotLambda[Lambda webhook]
  BotLambda --> Inbox[(S3 privado: tickets pendientes)]
  BotLambda --> ImportDB[(DynamoDB vínculos y bandeja)]
  Browser -->|Revisión y confirmación| Inbox
  Tx --> Logs[CloudWatch Logs]
  Cards --> Logs
  Budgets --> Logs
  BotLambda --> Logs
  CFN[CloudFormation] -. crea/actualiza .-> API
  CFN -. crea/actualiza .-> Cognito
  CFN -. crea/actualiza .-> Tx
  CFN -. crea/actualiza .-> BotLambda
  IAM[IAM: permisos entre servicios] -. autoriza .-> Tx
  IAM -. autoriza .-> BotLambda
```

El sitio S3/CloudFront se publica aparte. La plantilla principal es [`Proyecto_Infra/template.yaml`](Proyecto_Infra/template.yaml); el diagrama editable está en [`Proyecto_Infra/architecture.mmd`](Proyecto_Infra/architecture.mmd).

## Costos y privacidad

DynamoDB está configurado bajo demanda; Lambda y API Gateway cobran según uso. S3 cobra por espacio y solicitudes; CloudFront por transferencia y solicitudes. El OCR corre en el dispositivo y no incurre en una llamada de Textract. Esto reduce costos, pero no permite prometer que AWS sea gratis si se rebasan créditos o cuotas gratuitas. No se agregaron EC2, RDS, Textract ni Bedrock.

El bucket de comprobantes bloquea acceso público y cifra objetos. API Gateway exige JWT Cognito para las rutas de la app. El webhook de Telegram es público por diseño, pero valida un secreto que se guarda en SSM; no acepta grupos ni cuentas sin vínculo. La ruta pública no sustituye autenticación para los datos de la aplicación.

## Estado de esta entrega

El código fuente y la plantilla están preparados para los comprobantes persistentes de gastos/ingresos y la bandeja de Telegram. **Aún requieren actualización de la pila y publicación del frontend para estar disponibles en el sitio.** La sesión AWS CLI de este entorno caducó; no se realizó un despliegue ni se comprobó un flujo real desde Cognito/Telegram.

Para habilitar Telegram faltan además el bot de BotFather, su nombre público y los dos valores seguros de SSM. No pongas tokens, contraseñas ni claves en Git ni en el frontend.

## Pruebas locales

Desde la raíz del repositorio:

```powershell
python -m pip install -r backend/requirements-dev.txt
python -m unittest discover -s backend/tests -v
python -m compileall -q backend/src backend/tests
cfn-lint --non-zero-exit-code error Proyecto_Infra/template.yaml
Set-Location frontend
npm ci
npm test
npm run lint
npm run build
```

Las pruebas con servicios simulados no sustituyen el despliegue real. El frontend se publica en el bucket del sitio y requiere invalidar CloudFront. CloudFormation administra el backend; revisa el change set antes de ejecutarlo. Instrucciones adicionales: [`Proyecto_Infra/README.md`](Proyecto_Infra/README.md).
