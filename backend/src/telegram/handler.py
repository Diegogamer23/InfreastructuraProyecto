import hashlib
import hmac
import json
import logging
import os
import re
import time
import uuid
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

import boto3
from boto3.dynamodb.conditions import Key
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

TABLE_NAME = os.environ.get("TELEGRAM_TABLE_NAME", "")
BUCKET_NAME = os.environ.get("RECEIPTS_BUCKET_NAME", "")
BOT_TOKEN_PARAMETER = os.environ.get("TELEGRAM_BOT_TOKEN_PARAMETER", "")
WEBHOOK_SECRET_PARAMETER = os.environ.get("TELEGRAM_WEBHOOK_SECRET_PARAMETER", "")
MAX_FILE_BYTES = 10 * 1024 * 1024
IMPORT_TTL_SECONDS = 30 * 24 * 60 * 60
PRESIGNED_URL_SECONDS = 300

dynamodb = boto3.resource("dynamodb")
ssm = boto3.client("ssm")
s3 = boto3.client("s3")
table = dynamodb.Table(TABLE_NAME) if TABLE_NAME else None
serializer = TypeSerializer()


def _ddb_item(item):
    return {key: serializer.serialize(value) for key, value in item.items()}


def response(status_code, payload):
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json; charset=utf-8"},
        "body": json.dumps(payload, ensure_ascii=False),
    }


def _parameter_value(name):
    if not name:
        return ""
    try:
        result = ssm.get_parameter(Name=name, WithDecryption=True)
    except ssm.exceptions.ParameterNotFound:
        return ""
    return str(result.get("Parameter", {}).get("Value", ""))


def _header(event, expected):
    headers = event.get("headers") or {}
    return next(
        (str(value) for key, value in headers.items() if key.lower() == expected.lower()),
        "",
    )


def _private_message(chat_id, text, bot_token):
    body = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
    request = Request(
        f"https://api.telegram.org/bot{bot_token}/sendMessage",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=7) as result:
            return result.status < 300
    except (HTTPError, URLError, TimeoutError):
        logger.warning("No se pudo responder al chat de Telegram.")
        return False


def _telegram_request(bot_token, method, payload=None):
    body = json.dumps(payload or {}).encode("utf-8")
    request = Request(
        f"https://api.telegram.org/bot{bot_token}/{method}",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=7) as result:
        response_body = json.loads(result.read().decode("utf-8"))
    if not response_body.get("ok"):
        raise RuntimeError("Telegram no pudo completar la operación solicitada.")
    return response_body.get("result") or {}


def _telegram_file(bot_token, file_id):
    details = _telegram_request(bot_token, "getFile", {"file_id": file_id})
    file_path = str(details.get("file_path", ""))
    file_size = int(details.get("file_size") or 0)
    if not file_path or file_size < 1 or file_size > MAX_FILE_BYTES:
        raise ValueError("El archivo debe pesar 10 MB o menos.")

    download_url = f"https://api.telegram.org/file/bot{bot_token}/{quote(file_path, safe='/')}"
    request = Request(download_url, method="GET")
    with urlopen(request, timeout=10) as result:
        data = result.read(MAX_FILE_BYTES + 1)
    if not data or len(data) > MAX_FILE_BYTES:
        raise ValueError("El archivo debe pesar 10 MB o menos.")
    return data


def _safe_file_name(value):
    name = str(value or "ticket").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[^A-Za-z0-9._ -]+", "_", name).strip(" .")[:120]
    return name or "ticket"


def _get_document(message):
    document = message.get("document")
    if document:
        mime_type = str(document.get("mime_type", "")).lower()
        file_name = _safe_file_name(document.get("file_name"))
        extension = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
        extension_types = {
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
            "png": "image/png",
            "pdf": "application/pdf",
        }
        mime_type = mime_type if mime_type in extension_types.values() else extension_types.get(extension, "")
        if mime_type not in ("image/jpeg", "image/png", "application/pdf"):
            raise ValueError("Envía una foto JPG o PNG, o un PDF.")
        file_id = str(document.get("file_id", ""))
        if int(document.get("file_size") or 0) > MAX_FILE_BYTES:
            raise ValueError("El archivo debe pesar 10 MB o menos.")
        return file_id, mime_type, file_name

    photos = message.get("photo") or []
    if photos:
        photo = max(photos, key=lambda item: int(item.get("file_size") or 0))
        if int(photo.get("file_size") or 0) > MAX_FILE_BYTES:
            raise ValueError("La foto debe pesar 10 MB o menos.")
        return str(photo.get("file_id", "")), "image/jpeg", f"ticket-{uuid.uuid4().hex[:8]}.jpg"

    raise ValueError("Adjunta una foto o un PDF del ticket.")


def _is_expected_file(data, content_type):
    if content_type == "application/pdf":
        return data.startswith(b"%PDF-")
    if content_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    return False


def _send_link_instructions(chat_id, bot_token):
    _private_message(
        chat_id,
        "Para recibir tickets, primero vincula tu cuenta desde Finanzas Claras. "
        "En Movimientos elige Conectar Telegram y envíame el código con /link CODIGO. "
        "Solo aceptaré archivos de la cuenta vinculada.",
        bot_token,
    )


def _link_telegram_account(chat_id, telegram_user_id, code, bot_token):
    normalized_code = re.sub(r"\s+", "", code).upper()
    code_digest = hashlib.sha256(normalized_code.encode("utf-8")).hexdigest()
    code_key = {"pk": f"CODE#{code_digest}", "sk": "LINK"}
    code_record = table.get_item(Key=code_key, ConsistentRead=True).get("Item")
    if not code_record or int(code_record.get("expiresAt", 0)) <= int(time.time()):
        _private_message(chat_id, "Ese código no es válido o ya venció. Genera uno nuevo en Finanzas Claras.", bot_token)
        return

    owner_id = str(code_record.get("userId", ""))
    telegram_key = {"pk": f"TG#{telegram_user_id}", "sk": "LINK"}
    user_link_key = {"pk": f"USER#{owner_id}", "sk": "LINK"}
    current = table.get_item(Key=telegram_key, ConsistentRead=True).get("Item")
    current_user_link = table.get_item(Key=user_link_key, ConsistentRead=True).get("Item")
    if current and current.get("userId") != owner_id:
        _private_message(chat_id, "Esta cuenta de Telegram ya está vinculada a otra cuenta de Finanzas Claras.", bot_token)
        return
    if current_user_link and current_user_link.get("telegramUserId") != str(telegram_user_id):
        _private_message(chat_id, "Esta cuenta de Finanzas Claras ya está vinculada a otro usuario de Telegram.", bot_token)
        return

    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    link_item = {
        **telegram_key,
        "userId": owner_id,
        "chatId": str(chat_id),
        "telegramUserId": str(telegram_user_id),
        "createdAt": created_at,
    }
    user_link_item = {
        **user_link_key,
        "userId": owner_id,
        "chatId": str(chat_id),
        "telegramUserId": str(telegram_user_id),
        "createdAt": created_at,
    }
    try:
        dynamodb.meta.client.transact_write_items(
            TransactItems=[
                {
                    "Delete": {
                        "TableName": TABLE_NAME,
                        "Key": _ddb_item(code_key),
                        "ConditionExpression": "attribute_exists(pk) AND expiresAt > :now",
                        "ExpressionAttributeValues": {":now": serializer.serialize(int(time.time()))},
                    }
                },
                {
                    "Put": {
                        "TableName": TABLE_NAME,
                        "Item": _ddb_item(link_item),
                        "ConditionExpression": "attribute_not_exists(pk) OR userId = :owner",
                        "ExpressionAttributeValues": {":owner": serializer.serialize(owner_id)},
                    }
                },
                {
                    "Put": {
                        "TableName": TABLE_NAME,
                        "Item": _ddb_item(user_link_item),
                        "ConditionExpression": "attribute_not_exists(pk) OR telegramUserId = :telegramUserId",
                        "ExpressionAttributeValues": {":telegramUserId": serializer.serialize(str(telegram_user_id))},
                    }
                },
            ]
        )
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "TransactionCanceledException":
            _private_message(
                chat_id,
                "Ese código ya venció o esta cuenta de Telegram ya está vinculada. Genera otro código en Finanzas Claras.",
                bot_token,
            )
            return
        raise
    _private_message(chat_id, "Cuenta vinculada. Ya puedes enviarme tickets en este chat privado.", bot_token)


def _unlink_telegram_account(chat_id, telegram_user_id, bot_token):
    telegram_key = {"pk": f"TG#{telegram_user_id}", "sk": "LINK"}
    link = table.get_item(Key=telegram_key, ConsistentRead=True).get("Item")
    if link:
        user_key = {"pk": f"USER#{link['userId']}", "sk": "LINK"}
        dynamodb.meta.client.transact_write_items(
            TransactItems=[
                {"Delete": {"TableName": TABLE_NAME, "Key": _ddb_item(telegram_key)}},
                {"Delete": {"TableName": TABLE_NAME, "Key": _ddb_item(user_key)}},
            ]
        )
    _private_message(chat_id, "La cuenta de Telegram quedó desvinculada.", bot_token)


def _store_import(message, link, bot_token):
    file_id, content_type, file_name = _get_document(message)
    data = _telegram_file(bot_token, file_id)
    if not _is_expected_file(data, content_type):
        raise ValueError("El contenido del archivo no coincide con su formato.")

    user_id = str(link["userId"])
    import_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    sort_key = f"IMPORT#{created_at}#{import_id}"
    s3_key = f"telegram-inbox/{user_id}/{import_id}"
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=s3_key,
        Body=data,
        ContentType=content_type,
        ContentDisposition=f'attachment; filename="{file_name}"',
        ServerSideEncryption="AES256",
    )
    table.put_item(
        Item={
            "pk": f"USER#{user_id}",
            "sk": sort_key,
            "importId": import_id,
            "userId": user_id,
            "telegramUserId": str(link["telegramUserId"]),
            "s3Key": s3_key,
            "fileName": file_name,
            "contentType": content_type,
            "createdAt": created_at,
            "expiresAt": int(time.time()) + IMPORT_TTL_SECONDS,
        },
    )
    _private_message(
        link["chatId"],
        "Recibí tu ticket y lo guardé en privado. Abre Finanzas Claras, entra a Movimientos y elige Revisar ticket para completar los datos y confirmar el gasto.",
        bot_token,
    )


def handle_update(update, bot_token):
    message = update.get("message") or update.get("edited_message") or {}
    chat = message.get("chat") or {}
    sender = message.get("from") or {}
    chat_id = str(chat.get("id", ""))
    telegram_user_id = str(sender.get("id", ""))
    if not chat_id or not telegram_user_id:
        return
    if chat.get("type") != "private":
        return

    text = str(message.get("text", "")).strip()
    command = text.split(maxsplit=1)[0].split("@", 1)[0].lower() if text else ""
    if command in ("/start", "/help"):
        _send_link_instructions(chat_id, bot_token)
        return
    if command == "/link":
        parts = text.split(maxsplit=1)
        if len(parts) != 2:
            _send_link_instructions(chat_id, bot_token)
            return
        _link_telegram_account(chat_id, telegram_user_id, parts[1], bot_token)
        return
    if command == "/unlink":
        _unlink_telegram_account(chat_id, telegram_user_id, bot_token)
        return

    link = table.get_item(
        Key={"pk": f"TG#{telegram_user_id}", "sk": "LINK"},
        ConsistentRead=True,
    ).get("Item")
    if not link:
        _send_link_instructions(chat_id, bot_token)
        return
    try:
        _store_import(message, link, bot_token)
    except ValueError as error:
        _private_message(chat_id, str(error), bot_token)
    except (HTTPError, URLError, TimeoutError):
        logger.warning("No se pudo recuperar el archivo de Telegram.")
        _private_message(chat_id, "No pude descargar el archivo. Vuelve a enviarlo.", bot_token)


def handler(event, context):
    if not BUCKET_NAME or table is None:
        return response(503, {"message": "La recepción de Telegram todavía no está configurada."})

    try:
        expected_secret = _parameter_value(WEBHOOK_SECRET_PARAMETER)
        if not expected_secret or not hmac.compare_digest(
            _header(event, "X-Telegram-Bot-Api-Secret-Token"),
            expected_secret,
        ):
            return response(403, {"message": "Solicitud no autorizada."})

        bot_token = _parameter_value(BOT_TOKEN_PARAMETER)
        if not bot_token:
            return response(503, {"message": "El bot de Telegram todavía no está configurado."})

        raw_body = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            import base64

            raw_body = base64.b64decode(raw_body).decode("utf-8")
        update = json.loads(raw_body)
        update_id = str(update.get("update_id", ""))
        update_key = None
        if update_id:
            update_key = {"pk": f"UPDATE#{update_id}", "sk": "UPDATE"}
            try:
                table.put_item(
                    Item={
                        **update_key,
                        "expiresAt": int(time.time()) + 24 * 60 * 60,
                    },
                    ConditionExpression="attribute_not_exists(pk)",
                )
            except table.meta.client.exceptions.ConditionalCheckFailedException:
                return response(200, {"ok": True})

        try:
            handle_update(update, bot_token)
        except Exception:
            if update_key:
                table.delete_item(Key=update_key)
            raise
        return response(200, {"ok": True})
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:
        return response(400, {"message": str(error)})
    except ClientError:
        logger.exception("Fallo al procesar la solicitud del bot.")
        return response(500, {"message": "No se pudo procesar el mensaje. Revisa los registros de la función."})
    except Exception as error:
        # Network errors may include Telegram URLs whose path contains the bot token.
        logger.error("Fallo inesperado al procesar webhook; tipo=%s", type(error).__name__)
        return response(500, {"message": "No se pudo procesar el mensaje. Inténtalo de nuevo."})
