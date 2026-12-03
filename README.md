# Finanzas Claras

Aplicación web académica para registrar ingresos y gastos, consultar movimientos y organizar presupuestos y tarjetas. No se conecta a bancos, no mueve dinero y no guarda números de tarjeta ni CVV.

## Funciones

- Registro, confirmación de correo e inicio de sesión con Amazon Cognito.
- Captura de ingresos y gastos actuales o planeados, presupuestos y tarjetas.
- Lectura local de tickets de gasto con Tesseract.js; la persona revisa y confirma los datos.
- Comprobantes de gastos e ingresos guardados en un bucket S3 privado. Desde el historial se pueden abrir, descargar o quitar.
- Cada ingreso o gasto puede asociarse a una tarjeta registrada; el backend comprueba que pertenezca a la cuenta que inició sesión.
- Tarjetas de crédito o débito; las tarjetas se pueden desactivar sin borrar su historial y solo las activas aparecen al registrar un movimiento.
- Reporte mensual por tarjeta, proyección sencilla basada en historial y botón para marcar un gasto previsto como realizado.
- No hay avisos ni recordatorios, conexión bancaria ni pagos.

## Integraciones añadidas y límites

- **Reconocimiento de tickets:** Tesseract.js lee imágenes y PDF en el navegador. Propone campos para revisar; no garantiza una extracción perfecta y no usa Textract ni Bedrock.
- **Comprobantes:** S3 privado guarda los adjuntos; Lambda entrega permisos temporales de carga/lectura y vincula cada archivo al movimiento en DynamoDB.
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
  Tx --> Logs[CloudWatch Logs]
  Cards --> Logs
  Budgets --> Logs
  CFN[CloudFormation] -. crea/actualiza .-> API
  CFN -. crea/actualiza .-> Cognito
  CFN -. crea/actualiza .-> Tx
  IAM[IAM: permisos entre servicios] -. autoriza .-> Tx
```

El sitio S3/CloudFront se publica aparte. La plantilla principal es [`Proyecto_Infra/template.yaml`](Proyecto_Infra/template.yaml); el diagrama editable está en [`Proyecto_Infra/architecture.mmd`](Proyecto_Infra/architecture.mmd).

## Costos y privacidad

DynamoDB está configurado bajo demanda; Lambda y API Gateway cobran según uso. S3 cobra por espacio y solicitudes; CloudFront por transferencia y solicitudes. El OCR corre en el dispositivo y no incurre en una llamada de Textract. Esto reduce costos, pero no permite prometer que AWS sea gratis si se rebasan créditos o cuotas gratuitas. No se agregaron EC2, RDS, Textract ni Bedrock.

El bucket de comprobantes bloquea acceso público y cifra objetos. API Gateway exige JWT de Cognito para las rutas de la aplicación. Lambda recibe de IAM solo los permisos que necesita para trabajar con los datos y comprobantes de la cuenta autenticada.

## Estado de esta entrega

El despliegue de la interfaz (S3/CloudFront) se realiza por separado de la pila de backend en CloudFormation. Revisa el change set antes de aplicar cambios y no publiques credenciales ni datos personales en Git.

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
