# CDK de Finanzas Claras

Este scaffold da una entrada TypeScript de AWS CDK a la plantilla de infraestructura existente. `CfnInclude` conserva los recursos y sus logical IDs de `../template.yaml`; así evita inventar una segunda versión de la API, Cognito, DynamoDB e IAM. Las tres carpetas de código Lambda se convierten en assets de CDK para que el template sintetizado apunte a paquetes ZIP administrados por CDK.

## Sintetizar localmente

Requisitos: Node.js 20 o posterior.

Desde esta carpeta:

```powershell
npm ci
npm run typecheck
npm run synth
```

`synth` genera `cdk.out/Proyectoinfrainicial.template.json` localmente. La síntesis no inicia recursos en AWS ni ejecuta Textract.

## Antes de cualquier despliegue

- Este stack conserva los logical IDs y el nombre `Proyectoinfrainicial` para que una futura comparación pueda dirigirse a la pila existente, en lugar de crear deliberadamente otra pila con los mismos nombres físicos.
- No ejecutar `cdk deploy` todavía. Primero hay que confirmar la cuenta y región de destino, revisar `npm run diff`, comprobar todos los reemplazos y eliminaciones, y acordar el cambio con el equipo.
- El template fuente incluye los endpoints de tickets aún pendientes de despliegue. Aplicar el stack actualizaría la infraestructura activa y puede cambiar servicios facturables; Textract cobra cada página analizada. Este scaffold no modifica AWS ni publica el frontend.
- La primera publicación de assets CDK puede requerir bootstrap y subir los ZIP a S3. No se ejecutó bootstrap ni se subieron assets.
- La publicación del frontend está separada de esta pila; se construye desde `../../frontend` y se publica por el proceso S3/CloudFront existente.

## Archivos

- `bin/app.ts`: crea la aplicación y el stack dirigido a la pila existente.
- `lib/finanzas-claras-stack.ts`: incluye el template fuente y sustituye las rutas locales de código Lambda por referencias a assets CDK.
- `cdk.json`: punto de entrada del CDK CLI.
