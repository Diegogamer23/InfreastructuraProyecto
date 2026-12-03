# Finanzas Claras

Aplicación web académica para registrar ingresos y gastos, consultar movimientos y organizar presupuestos y tarjetas. No se conecta a bancos, no mueve dinero y no guarda números de tarjeta ni CVV.

## Funciones

- Registro, confirmación de correo e inicio de sesión con Amazon Cognito.
- Captura de ingresos y gastos actuales o planeados, presupuestos y tarjetas.
- Lectura local de tickets de gasto y comprobantes de nómina con Tesseract.js/PDF.js; para nómina se sugiere el importe neto explícito y una fecha clara, y la persona revisa y confirma los datos.
- Comprobantes de gastos e ingresos guardados en un bucket S3 privado. Desde el historial se pueden abrir, descargar o quitar.
- Cada ingreso o gasto puede asociarse a una tarjeta registrada; el backend comprueba que pertenezca a la cuenta que inició sesión.
- Tarjetas de crédito o débito; las tarjetas se pueden desactivar sin borrar su historial y solo las activas aparecen al registrar un movimiento.
- Reporte mensual por tarjeta, proyección sencilla basada en historial y botón para marcar un gasto previsto como realizado.
- No hay avisos ni recordatorios, conexión bancaria ni pagos.

## Integraciones añadidas y límites

- **Reconocimiento de tickets:** Tesseract.js lee imágenes y PDF en el navegador. Propone campos para revisar; no garantiza una extracción perfecta y no usa Textract ni Bedrock.
- **Comprobantes:** S3 privado guarda los adjuntos; Lambda entrega permisos temporales de carga/lectura y vincula cada archivo al movimiento en la base activa.
- **Reporte y estimación:** el reporte usa movimientos asociados a tarjeta; la proyección es el promedio de hasta tres meses completos disponibles. Ambas funciones usan los últimos 100 movimientos que devuelve la API; no son análisis contables garantizados.
- **Tarjetas:** se pueden registrar como crédito o débito. Para débito, el saldo es manual; no se consulta al banco. Desactivar conserva los movimientos previos y evita elegir esa tarjeta en registros nuevos.
- **Avisos:** no se implementan alertas ni recordatorios de vencimientos.
- **Gasto previsto:** al marcarlo realizado, la API lo actualiza una sola vez y conserva la fecha planeada como referencia.
- **Dominio propio:** pendiente de que el equipo proporcione y controle un dominio. Requiere configurar DNS y un certificado para CloudFront; no se compró ni añadió porque puede generar cargos.

El 3 de diciembre de 2026 se publicó el backend compatible con DynamoDB en la pila y el frontend en S3/CloudFront. La plantilla también define una creación opcional de Aurora PostgreSQL y una Lambda privada para migrar/restaurar datos; ese clúster aún no se ha creado y la aplicación continúa con DynamoDB. El flujo autenticado de ingreso de nómina y movimientos todavía necesita una prueba real con Cognito.

## Flujo de comprobantes

1. React permite tomar una foto o elegir una imagen/PDF de hasta 10 MB.
2. Para gastos, el navegador propone comercio, total, impuesto y fecha con OCR local. Para nómina, el navegador propone el neto cuando está etiquetado claramente y una fecha de pago/periodo; la persona revisa el borrador y completa lo que falte.
3. La app solicita una URL temporal a API Gateway. Lambda valida la cuenta y genera la carga firmada para el bucket privado.
4. Al guardar el movimiento, Lambda verifica el archivo, lo conserva bajo el prefijo del usuario y registra su identificador en la base activa (DynamoDB hoy; Aurora después de la migración verificada).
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
  Tx --> DB[(DynamoDB movimientos actual)]
  Cards --> CardsDB[(DynamoDB tarjetas actual)]
  Budgets --> BudgetDB[(DynamoDB presupuestos actual)]
  Migration[Lambda privada de migración] -. copia verificada .-> Aurora[(Aurora PostgreSQL destino)]
  Tx -. tras cambiar DatabaseMode .-> Aurora
  Cards -. tras cambiar DatabaseMode .-> Aurora
  Budgets -. tras cambiar DatabaseMode .-> Aurora
  Tx --> Files[(S3 privado: comprobantes)]
  Browser -->|OCR local| OCR[Tesseract.js]
  Tx --> Logs[CloudWatch Logs]
  Cards --> Logs
  Budgets --> Logs
  CFN[CloudFormation] -. crea/actualiza .-> API
  CFN -. crea/actualiza .-> Cognito
  CFN -. crea/actualiza .-> Tx
  CFN -. crea opcionalmente .-> Aurora
  IAM[IAM: permisos entre servicios] -. autoriza .-> Tx
```

El sitio S3/CloudFront se publica aparte. La plantilla principal es [`Proyecto_Infra/template.yaml`](Proyecto_Infra/template.yaml); el diagrama editable está en [`Proyecto_Infra/architecture.mmd`](Proyecto_Infra/architecture.mmd).

## Costos y privacidad

DynamoDB está configurado bajo demanda; Lambda y API Gateway cobran según uso. S3 cobra por espacio y solicitudes; CloudFront por transferencia y solicitudes. El OCR corre en el dispositivo y no incurre en una llamada de Textract. La plantilla ahora prepara Aurora PostgreSQL Express de forma opcional; el clúster aún no está creado en AWS. Aurora puede consumir créditos del plan gratuito, que es temporal y tiene límites publicados. No se agregaron EC2, Textract ni Bedrock.

El bucket de comprobantes bloquea acceso público y cifra objetos. API Gateway exige JWT de Cognito para las rutas de la aplicación. Lambda recibe de IAM solo los permisos que necesita para trabajar con los datos y comprobantes de la cuenta autenticada.

## Estado de esta entrega

El despliegue de la interfaz (S3/CloudFront) se realiza por separado de la pila de backend en CloudFormation. El sitio ya fue publicado e invalidado el 3 de diciembre de 2026; consulta la evidencia en `Proyecto_Infra/evidence/17-deployment-2026-12-03.md`. Revisa el change set antes de aplicar cambios y no publiques credenciales ni datos personales en Git.

La migración relacional se administra en dos fases. Primero se crea Aurora mientras la app permanece con DynamoDB; después se pausan escrituras, se copia/verifica y solo entonces se cambia `DatabaseMode`. Las tablas DynamoDB se retienen para recuperación. Consulta [`Proyecto_Infra/relational-migration.md`](Proyecto_Infra/relational-migration.md). La nómina conserva su OCR local; no se usa Textract.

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
