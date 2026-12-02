# Importación de tickets desde Telegram

## Recorrido del ticket

1. La persona inicia sesión en Finanzas Claras y genera un código de vínculo de un solo uso. Dura 10 minutos.
2. En el chat privado del bot envía `/link CODIGO`. El código se guarda como hash y vincula el identificador de Telegram con el `sub` Cognito.
3. Envía una foto o PDF. El webhook HTTPS valida el secreto de Telegram, revisa que el chat sea privado y que la cuenta esté vinculada, limita el archivo a JPG/PNG/PDF de 10 MB y lo guarda cifrado en `telegram-inbox/`.
4. La app muestra el ticket pendiente. Al elegir **Revisar ticket**, el navegador descarga el archivo desde S3 y usa el OCR local existente.
5. La persona corrige el borrador y guarda el gasto. La API mueve el adjunto a `receipts/`, lo liga al movimiento y borra la copia pendiente. Si no se importa, S3 y DynamoDB la eliminan después de 30 días.

La nómina no se acepta por Telegram. Los comprobantes de ingreso se cargan directamente en Finanzas Claras.

## Recursos AWS

- API Gateway HTTP: ruta pública `POST /telegram/webhook`; rutas Cognito protegidas para vínculo, estado, bandeja y eliminación.
- Lambda `TelegramWebhookFunction`: descarga el archivo de Telegram, lo valida, registra el ticket y responde en el chat.
- DynamoDB `TelegramImportsTable`: vínculo de chat, código temporal, deduplicación de updates y bandeja por usuario; modo bajo demanda y TTL.
- S3: bandeja temporal cifrada y privada, con vencimiento de 30 días.
- SSM Parameter Store: token del bot y secreto del webhook en `SecureString`.

No se usa Textract ni Bedrock. El OCR corre en el navegador; la persona confirma todos los datos antes de crear un movimiento.

## Preparar el bot

1. Crea un bot en Telegram con BotFather y conserva el token fuera de Git y del frontend.
2. Despliega la pila con el parámetro `TelegramBotUsername` igual al nombre público del bot, sin `@`.
3. En SSM Parameter Store, región `us-east-1`, crea los dos parámetros siguientes como `SecureString`, usando la clave administrada `alias/aws/ssm`:
   - `/finanzasclaras/Proyectoinfrainicial/telegram/bot-token`
   - `/finanzasclaras/Proyectoinfrainicial/telegram/webhook-secret`
4. Usa un secreto de webhook aleatorio con letras, números, guion o guion bajo. No lo guardes en el repositorio.
5. Con AWS CLI autenticado, ejecuta `scripts/register-telegram-webhook.ps1`. El script obtiene la URL y secretos desde AWS y configura `setWebhook` sin imprimirlos.
6. Inicia sesión en la app, genera un código, manda `/link CODIGO` al bot y prueba primero con una imagen y un PDF.

El webhook no puede funcionar hasta que el bot de BotFather exista, se configuren sus dos secretos y se registre su URL. Sin esas piezas, las rutas web protegidas y la infraestructura pueden desplegarse, pero no hay una cuenta de Telegram que pueda enviar archivos.

## Límites y privacidad

- Solo recibe mensajes de chats privados y cuentas vinculadas. `/unlink` desvincula la cuenta desde Telegram; la app también ofrece **Desvincular**.
- Solo JPG, PNG y PDF de hasta 10 MB. El archivo pendiente vence en 30 días.
- Telegram es un servicio externo: el archivo pasa por Telegram antes de guardarse en S3. No mandes nóminas ni documentos bancarios al bot.
- Los importes no se guardan automáticamente. La persona abre la app y confirma el borrador.
- El identificador del mensaje evita procesar dos veces un mismo update.
- La ruta del webhook tiene un objetivo de throttling de 5 solicitudes por segundo y una ráfaga de 10. Ayuda a reducir abuso, pero AWS lo aplica como mejor esfuerzo; no es un tope de costo garantizado.
