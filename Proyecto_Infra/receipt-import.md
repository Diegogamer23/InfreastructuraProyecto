# Tickets: lectura local y adjunto privado

## Cómo funciona

1. La persona inicia sesión con Cognito.
2. En una foto JPG o PNG, Tesseract.js corre dentro del navegador y propone comercio, total, impuesto y fecha. La foto no se envía a Textract ni a otro proveedor de OCR.
3. La persona corrige las sugerencias. El sistema nunca guarda el movimiento automáticamente.
4. El navegador solicita una URL prefirmada en `POST /receipts/upload-url` y carga el ticket directamente al bucket S3 privado.
5. `POST /transactions` guarda el movimiento en `TransactionsTable` y asocia el `receiptId` del ticket.
6. `GET /receipts/{receiptId}` entrega una URL temporal de lectura únicamente al propietario.

El frontend copia durante `npm run dev` y `npm run build` el worker, WebAssembly y modelo español fijados en `package-lock.json` a `public/ocr`. Así, los recursos OCR se sirven desde el mismo sitio; no se llama a un servicio externo para procesar la imagen.

## Formatos y límites

- JPG y PNG: lectura OCR en el dispositivo y adjunto a S3 privado.
- PDF de una página: se conserva como adjunto privado; el navegador pide capturar los datos manualmente porque Tesseract.js no procesa PDF directamente.
- Máximo 10 MB. La URL de carga dura cinco minutos y S3 elimina el objeto después de 30 días.
- El OCR es una sugerencia; puede equivocarse con totales, impuestos, monedas, fechas o texto pequeño. La persona debe revisar todos los campos antes de guardar.
- El modelo español se descarga localmente desde el mismo sitio la primera vez y Tesseract.js puede guardarlo en la caché del navegador. Esto añade varios megabytes a la primera lectura y al alojamiento estático, pero no cobra por ticket procesado.

## Seguridad y costo

- El bucket bloquea acceso público, cifra objetos y exige HTTPS. Las URL prefirmadas caducan y están asociadas al usuario autenticado.
- CORS permite el sitio CloudFront y `http://127.0.0.1:5173` para pruebas desde Vite local. El permiso de CORS solo permite al navegador leer la respuesta; la carga sigue necesitando una URL prefirmada emitida tras validar el JWT.
- El navegador procesa la foto localmente; solo la carga a S3 cuando la persona agrega el ticket como adjunto.
- No hay una acción de Textract ni una ruta `/receipts/analyze` en la nueva versión. El rol Lambda solo conserva permisos necesarios para transacciones y objetos `receipts/*`.
- Tesseract.js y el modelo son software/datos abiertos. El OCR no tiene costo por llamada. El sitio, la carga y almacenamiento de tickets siguen usando AWS y pueden generar cargos si se exceden créditos o cuotas gratuitas; no se puede prometer que todo AWS sea gratuito de forma ilimitada.

## Verificación pendiente de usuario real

Las pruebas de parser cubren total explícito, IVA, fechas, formatos numéricos, moneda extranjera y fechas inválidas. Las pruebas de backend cubren carga firmada, aislamiento por usuario y asociación del adjunto.

Queda como comprobación manual de integración iniciar sesión con una cuenta Cognito de prueba, fotografiar un ticket real y guardar/abrir el movimiento desde el navegador. También queda probar Web Share Target desde un teléfono con la PWA instalada; cámara y selector de archivos son la alternativa en otros navegadores.

## Atribución

- Tesseract.js y Tesseract.js-core, versión 7.0.0, licencia Apache-2.0. Se distribuyen sus avisos de licencia junto con los recursos OCR.
- `@tesseract.js-data/spa` 1.0.0 distribuye el modelo español `4.0.0_best_int`; el paquete declara MIT y los datos upstream de Tesseract se publican bajo Apache-2.0. Consulte [el repositorio oficial de datos](https://github.com/tesseract-ocr/tessdata_best) y [su licencia](https://github.com/tesseract-ocr/tessdata_best/blob/main/LICENSE).
