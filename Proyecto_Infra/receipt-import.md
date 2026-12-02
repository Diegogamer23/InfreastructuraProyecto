# Comprobantes de gastos e ingresos

## Flujo

1. La persona inicia sesión con Cognito.
2. Elige un archivo JPG, PNG o PDF de hasta 10 MB. Para un gasto, la app propone datos con OCR local; para un ingreso, adjunta el archivo y la persona captura los datos de nómina.
3. La persona revisa y corrige los datos antes de guardar el movimiento.
4. La app solicita una carga temporal a `POST /receipts/upload-url` y sube el archivo al bucket privado de S3.
5. Al guardar el movimiento, Lambda valida que el archivo pertenezca a la cuenta, lo mueve del prefijo temporal al prefijo privado del gasto o ingreso y guarda el identificador en `TransactionsTable`.
6. En el historial, la persona puede abrir, descargar o quitar el archivo. Las URLs de lectura vencen en cinco minutos.

Los comprobantes quedan bajo `receipts/{userId}/` o `income-documents/{userId}/`. Los archivos que no se asocian a un movimiento vencen automáticamente después de 30 días desde `pending-attachments/`.

## Formatos y lectura

- JPG y PNG: Tesseract.js propone comercio, total, impuesto, fecha y categoría en el navegador.
- PDF de gasto: PDF.js lee el texto y, si hace falta, Tesseract.js procesa una página. Los PDF de varias páginas se pueden adjuntar, pero el OCR del gasto requiere una sola página.
- Comprobante de ingreso: JPG, PNG y PDF de hasta 10 MB. El formulario no interpreta la nómina; la persona captura monto, fecha y categoría.
- La lectura es una sugerencia. La forma de pago, incluida transferencia, se confirma manualmente.

## Seguridad y costo

- El bucket bloquea acceso público, cifra los objetos y exige HTTPS.
- Los prefijos incluyen la identidad `sub` del token Cognito validado por API Gateway. La interfaz no usa credenciales AWS.
- Las cargas usan una URL firmada de cinco minutos, limitan tamaño y formato, y pasan por una zona temporal que se limpia en 30 días.
- Los archivos asociados permanecen hasta que la persona los quite desde el historial. El almacenamiento y las solicitudes de S3 pueden generar cargos; los archivos pendientes y de Telegram sí tienen vencimiento automático.
- El OCR corre en el dispositivo y no llama a Textract ni a otro servicio de OCR.

## Prueba

Las pruebas locales cubren carga, asociación a gastos e ingresos, descarga firmada, eliminación y aislamiento por usuario. La revisión final de la cámara, la carga a S3 y Cognito requiere una cuenta real y una pila actualizada.
