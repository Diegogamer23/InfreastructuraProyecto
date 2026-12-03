import base64
import hashlib
import json
import logging
import os
import re
import secrets
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

import boto3
from boto3.dynamodb.conditions import Attr, Key
from boto3.dynamodb.types import TypeSerializer
from receipt_service import (
    ReceiptServiceError,
    create_upload,
    delete_receipt,
    find_attachment,
    get_receipt_url,
    normalize_receipt_id,
    promote_attachment,
    sanitize_file_name,
)

logger = logging.getLogger()
logger.setLevel(logging.INFO)
table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
CARDS_TABLE_NAME = os.environ.get("CARDS_TABLE_NAME", "")
cards_table = (
    boto3.resource("dynamodb").Table(CARDS_TABLE_NAME)
    if CARDS_TABLE_NAME
    else None
)
TELEGRAM_TABLE_NAME = os.environ.get("TELEGRAM_TABLE_NAME", "")
TELEGRAM_BOT_USERNAME = os.environ.get("TELEGRAM_BOT_USERNAME", "").strip().lstrip("@")
telegram_table = (
    boto3.resource("dynamodb").Table(TELEGRAM_TABLE_NAME)
    if TELEGRAM_TABLE_NAME
    else None
)
telegram_serializer = TypeSerializer()
s3 = boto3.client("s3")
DEMO_USER_ID = "demo-user"


def json_default(value):
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f"Tipo no serializable: {type(value).__name__}")


def response(status_code, payload):
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json; charset=utf-8"},
        "body": json.dumps(payload, default=json_default, ensure_ascii=False),
    }


def parse_body(event):
    raw = event.get("body")
    if raw is None:
        return {}
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError("El cuerpo debe ser un objeto JSON.")
    return payload


def authenticated_user_id(event):
    request_context = event.get("requestContext") or {}
    authorizer = request_context.get("authorizer") or {}
    jwt = authorizer.get("jwt") or {}
    claims = jwt.get("claims") or {}
    return str(claims.get("sub", "")).strip()


def create_transaction(payload, user_id):
    try:
        amount = Decimal(str(payload["amount"]))
    except (KeyError, InvalidOperation, TypeError, ValueError):
        return response(400, {"message": "amount debe ser un numero valido."})

    if not amount.is_finite() or amount <= 0:
        return response(400, {"message": "amount debe ser mayor que cero."})

    tax_value = payload.get("tax")
    tax = None
    if tax_value is not None and str(tax_value).strip() != "":
        try:
            tax = Decimal(str(tax_value))
        except (InvalidOperation, TypeError, ValueError):
            return response(400, {"message": "tax debe ser un numero valido."})
        if not tax.is_finite() or tax < 0:
            return response(400, {"message": "tax no puede ser negativo."})

    category = str(payload.get("category", "")).strip()
    if not category:
        return response(400, {"message": "category es obligatorio."})

    transaction_type = str(payload.get("type", "expense")).strip().lower()
    if transaction_type not in ("expense", "income"):
        return response(400, {"message": "type debe ser expense o income."})

    status = str(payload.get("status", "actual")).strip().lower()
    if status not in ("actual", "planned"):
        return response(400, {"message": "status debe ser actual o planned."})

    transaction_date = str(
        payload.get("date", datetime.now(timezone.utc).date().isoformat())
    ).strip()
    try:
        date.fromisoformat(transaction_date)
    except ValueError:
        return response(400, {"message": "date debe tener formato YYYY-MM-DD."})

    payment_method = str(payload.get("paymentMethod", "cash")).strip().lower()
    if payment_method not in ("cash", "debit", "credit", "transfer"):
        return response(
            400,
            {"message": "paymentMethod debe ser cash, debit, credit o transfer."},
        )

    created_at = (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )
    transaction_id = f"{created_at}#{uuid.uuid4().hex}"

    item = {
        "userId": user_id,
        "transactionId": transaction_id,
        "type": transaction_type,
        "status": status,
        "amount": amount,
        "category": category[:60],
        "description": str(payload.get("description", "")).strip()[:200],
        "date": transaction_date,
        "paymentMethod": payment_method,
        "createdAt": created_at,
    }
    if tax is not None:
        item["tax"] = tax

    card_id = str(payload.get("cardId", "")).strip()
    if card_id:
        if cards_table is None:
            return response(503, {"message": "La asociación de tarjetas aún no está disponible."})
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", card_id):
            return response(400, {"message": "cardId tiene un formato no válido."})
        card = cards_table.get_item(
            Key={"userId": user_id, "cardId": card_id},
            ProjectionExpression="#cardId, #active",
            ExpressionAttributeNames={"#cardId": "cardId", "#active": "active"},
        ).get("Item")
        if not card:
            return response(400, {"message": "La tarjeta seleccionada no existe en esta cuenta."})
        if card.get("active", True) is not True:
            return response(400, {"message": "La tarjeta seleccionada está desactivada."})
        item["cardId"] = card_id

    receipt_id = str(payload.get("receiptId", "")).strip()
    if receipt_id:
        try:
            receipt_id = normalize_receipt_id(receipt_id)
            attachment_key, _, _ = find_attachment(
                user_id,
                receipt_id,
                include_pending=True,
            )
            if not attachment_key.startswith(f"pending-attachments/{user_id}/"):
                return response(409, {"message": "Este comprobante ya está asociado a un movimiento."})
        except ReceiptServiceError as error:
            return response(error.status_code, {"message": str(error)})
        item["receiptId"] = receipt_id
        item["receiptType"] = transaction_type
        item["receiptFileName"] = sanitize_file_name(
            payload.get("receiptFileName") or receipt_id
        )

    table.put_item(Item=item)
    if receipt_id:
        try:
            promote_attachment(user_id, receipt_id, transaction_type)
        except Exception:
            table.delete_item(
                Key={"userId": user_id, "transactionId": transaction_id}
            )
            raise
    logger.info("Movimiento guardado: transactionId=%s", transaction_id)
    return response(
        201,
        {"message": "Movimiento guardado.", "transaction": item},
    )


def list_transactions(user_id):
    result = table.query(
        KeyConditionExpression=Key("userId").eq(user_id),
        ScanIndexForward=False,
        Limit=100,
    )
    return response(
        200,
        {
            "count": result.get("Count", 0),
            "transactions": result.get("Items", []),
        },
    )


def create_telegram_link_code(user_id):
    if telegram_table is None:
        return response(503, {"message": "La conexión con Telegram todavía no está desplegada."})
    code = secrets.token_hex(16).upper()
    digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
    telegram_table.put_item(
        Item={
            "pk": f"CODE#{digest}",
            "sk": "LINK",
            "userId": user_id,
            "expiresAt": int(time.time()) + 600,
        }
    )
    return response(
        200,
        {
            "code": code,
            "expiresInSeconds": 600,
            "botUsername": TELEGRAM_BOT_USERNAME,
        },
    )


def list_telegram_imports(user_id):
    if telegram_table is None:
        return response(200, {"imports": [], "configured": False})
    result = telegram_table.query(
        KeyConditionExpression=Key("pk").eq(f"USER#{user_id}")
        & Key("sk").begins_with("IMPORT#"),
        FilterExpression=Attr("expiresAt").gt(int(time.time())),
        ScanIndexForward=False,
        Limit=20,
    )
    imports = []
    for item in result.get("Items", []):
        url = s3.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": os.environ["RECEIPTS_BUCKET_NAME"],
                "Key": item["s3Key"],
                "ResponseContentDisposition": f'inline; filename="{sanitize_file_name(item.get("fileName"))}"',
                "ResponseContentType": item.get("contentType", "application/octet-stream"),
            },
            ExpiresIn=300,
        )
        imports.append(
            {
                "importId": item["importId"],
                "fileName": item.get("fileName", "ticket"),
                "contentType": item.get("contentType", "application/octet-stream"),
                "createdAt": item.get("createdAt", ""),
                "fileUrl": url,
                "expiresAt": item.get("expiresAt"),
            }
        )
    return response(200, {"imports": imports, "configured": True})


def delete_telegram_import(user_id, import_id):
    if telegram_table is None:
        return response(503, {"message": "La conexión con Telegram todavía no está desplegada."})
    result = telegram_table.query(
        KeyConditionExpression=Key("pk").eq(f"USER#{user_id}")
        & Key("sk").begins_with("IMPORT#"),
        ScanIndexForward=False,
        Limit=20,
    )
    item = next(
        (candidate for candidate in result.get("Items", []) if candidate.get("importId") == import_id),
        None,
    )
    if not item:
        return response(404, {"message": "No encontré ese ticket de Telegram."})
    telegram_table.delete_item(Key={"pk": item["pk"], "sk": item["sk"]})
    s3.delete_object(Bucket=os.environ["RECEIPTS_BUCKET_NAME"], Key=item["s3Key"])
    return response(200, {"message": "Ticket importado."})


def unlink_telegram_account(user_id):
    if telegram_table is None:
        return response(200, {"message": "Telegram no está conectado."})
    link = telegram_table.get_item(
        Key={"pk": f"USER#{user_id}", "sk": "LINK"},
        ConsistentRead=True,
    ).get("Item")
    if link:
        keys = [
            {"pk": f"USER#{user_id}", "sk": "LINK"},
            {"pk": f"TG#{link['telegramUserId']}", "sk": "LINK"},
        ]
        telegram_table.meta.client.transact_write_items(
            TransactItems=[
                {
                    "Delete": {
                        "TableName": TELEGRAM_TABLE_NAME,
                        "Key": {
                            key: telegram_serializer.serialize(value)
                            for key, value in item_key.items()
                        },
                    }
                }
                for item_key in keys
            ]
        )
    return response(200, {"message": "Telegram quedó desvinculado."})


def telegram_status(user_id):
    if telegram_table is None:
        return response(200, {"connected": False, "configured": False})
    link = telegram_table.get_item(
        Key={"pk": f"USER#{user_id}", "sk": "LINK"},
        ConsistentRead=True,
    ).get("Item")
    return response(
        200,
        {
            "connected": bool(link),
            "configured": bool(TELEGRAM_BOT_USERNAME),
            "botUsername": TELEGRAM_BOT_USERNAME,
            "linkedAt": (link or {}).get("createdAt", ""),
        },
    )


def execute_planned_transaction(user_id, transaction_id):
    if not transaction_id or len(transaction_id) > 120:
        return response(400, {"message": "El identificador del movimiento no es válido."})

    key = {"userId": user_id, "transactionId": transaction_id}
    existing = table.get_item(Key=key, ProjectionExpression="#status", ExpressionAttributeNames={"#status": "status"}).get("Item")
    if not existing:
        return response(404, {"message": "No se encontró ese movimiento en esta cuenta."})
    if existing.get("status") != "planned":
        return response(409, {"message": "Este movimiento ya está marcado como realizado."})

    executed_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    local_date = datetime.now(timezone(timedelta(hours=-5))).date().isoformat()
    try:
        result = table.update_item(
            Key=key,
            UpdateExpression="SET #status = :actual, plannedDate = if_not_exists(plannedDate, #date), #date = :today, executedAt = :executedAt",
            ConditionExpression=Attr("status").eq("planned"),
            ExpressionAttributeNames={"#status": "status", "#date": "date"},
            ExpressionAttributeValues={
                ":actual": "actual",
                ":today": local_date,
                ":executedAt": executed_at,
            },
            ReturnValues="ALL_NEW",
        )
    except Exception as error:
        if getattr(error, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return response(409, {"message": "Este movimiento ya está marcado como realizado."})
        raise

    return response(200, {"message": "Movimiento marcado como realizado.", "transaction": result.get("Attributes", {})})


def handler(event, context):
    try:
        if event.get("action") == "save-demo":
            return create_transaction(
                {
                    "amount": "150.00",
                    "category": "comida",
                    "description": "Gasto de demostracion",
                    "type": "expense",
                    "status": "actual",
                },
                DEMO_USER_ID,
            )

        user_id = authenticated_user_id(event)
        if not user_id:
            return response(401, {"message": "Se requiere iniciar sesion."})

        route_key = str(event.get("routeKey", ""))
        if route_key == "POST /receipts/upload-url":
            return response(200, create_upload(user_id, parse_body(event)))
        if route_key == "PATCH /transactions/{transactionId}":
            path_parameters = event.get("pathParameters") or {}
            return execute_planned_transaction(
                user_id,
                str(path_parameters.get("transactionId", "")).strip(),
            )
        if route_key == "GET /receipts/{receiptId}":
            path_parameters = event.get("pathParameters") or {}
            receipt_id = normalize_receipt_id(str(path_parameters.get("receiptId", "")))
            query = event.get("queryStringParameters") or {}
            return response(
                200,
                get_receipt_url(
                    user_id,
                    receipt_id,
                    download=str(query.get("download", "")).lower() in ("1", "true", "yes"),
                    file_name=query.get("fileName", "comprobante"),
                    document_type=query.get("type") or None,
                ),
            )
        if route_key == "DELETE /receipts/{receiptId}":
            path_parameters = event.get("pathParameters") or {}
            receipt_id = normalize_receipt_id(str(path_parameters.get("receiptId", "")))
            query = event.get("queryStringParameters") or {}
            document_type = query.get("type") or None
            page = table.query(
                KeyConditionExpression=Key("userId").eq(user_id),
                ScanIndexForward=False,
                Limit=100,
                ProjectionExpression="userId, transactionId, receiptId",
            )
            transaction = next(
                (
                    row
                    for row in page.get("Items", [])
                    if row.get("receiptId") == receipt_id
                ),
                None,
            )
            if transaction:
                table.update_item(
                    Key={
                        "userId": transaction["userId"],
                        "transactionId": transaction["transactionId"],
                    },
                    UpdateExpression="REMOVE receiptId, receiptType, receiptFileName",
                )
            delete_receipt(user_id, receipt_id, document_type)
            return response(200, {"message": "Comprobante eliminado."})
        if route_key == "POST /telegram/link-code":
            return create_telegram_link_code(user_id)
        if route_key == "GET /telegram/status":
            return telegram_status(user_id)
        if route_key == "GET /telegram/imports":
            return list_telegram_imports(user_id)
        if route_key == "DELETE /telegram/imports/{importId}":
            path_parameters = event.get("pathParameters") or {}
            import_id = str(path_parameters.get("importId", ""))
            return delete_telegram_import(user_id, import_id)
        if route_key == "DELETE /telegram/link":
            return unlink_telegram_account(user_id)

        request_context = event.get("requestContext") or {}
        http_context = request_context.get("http") or {}
        method = str(http_context.get("method", "")).upper()

        if method == "POST":
            return create_transaction(parse_body(event), user_id)
        if method == "GET":
            return list_transactions(user_id)

        return response(
            405,
            {"message": "Metodo no permitido. Usa GET, POST o PATCH."},
        )
    except ReceiptServiceError as error:
        return response(error.status_code, {"message": str(error)})
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:
        return response(400, {"message": str(error)})
    except Exception:
        logger.exception("Error procesando la solicitud")
        return response(
            500,
            {"message": "Error interno. Revisa CloudWatch Logs."},
        )

