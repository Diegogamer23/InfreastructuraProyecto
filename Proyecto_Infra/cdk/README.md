# CDK de Finanzas Claras

Este scaffold da una entrada TypeScript de AWS CDK a la plantilla de infraestructura existente. `CfnInclude` conserva los recursos y sus logical IDs de `../template.yaml`; así evita inventar una segunda versión de la API, Cognito, DynamoDB e IAM. Las cuatro carpetas de paquetes Lambda completos (incluyendo PostgreSQL, certificados TLS y migración) se convierten en assets de CDK para que el template sintetizado apunte a paquetes ZIP administrados por CDK.

## Sintetizar localmente

Requisitos: Node.js 20 o posterior.

Primero ejecuta `scripts/build-lambda.ps1` desde la raíz para preparar `backend/build`. Después, desde esta carpeta:

```powershell
npm ci
npm run typecheck
npm run synth
```

`synth` genera `cdk.out/FinanzasClarasCdk.template.json` localmente. La síntesis no inicia recursos en AWS ni llama a servicios de OCR.

## Antes de cualquier despliegue

- Este stack conserva los logical IDs y el nombre `Proyectoinfrainicial` para que una futura comparación pueda dirigirse a la pila existente, en lugar de crear deliberadamente otra pila con los mismos nombres físicos.
- No ejecutar `cdk deploy` ni `cdk bootstrap` en este proyecto. La infraestructura activa se administra con CloudFormation desde `../template.yaml` y la pila ya contiene los endpoints de tickets.
- Este scaffold no está desplegado; no lo uses para crear una segunda pila ni para modificar la activa. El OCR actual corre localmente en el navegador y no tiene cobro por ticket; el scaffold no modifica AWS ni publica el frontend.
- No se ejecutó bootstrap ni se subieron assets CDK.
- La publicación del frontend está separada de esta pila; se construye desde `../../frontend` y se publica por el proceso S3/CloudFront existente.

## Archivos

- `bin/app.ts`: crea la aplicación y el stack dirigido a la pila existente.
- `lib/finanzas-claras-stack.ts`: incluye el template fuente y sustituye las rutas locales de código Lambda por referencias a assets CDK.
- `cdk.json`: punto de entrada del CDK CLI.
