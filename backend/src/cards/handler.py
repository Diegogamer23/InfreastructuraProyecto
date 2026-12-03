import base64
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

import boto3
from boto3.dynamodb.conditions import Attr, Key

logger = logging.getLogger()
logger.setLevel(logging.INFO)
table = boto3.resource("dynamodb").Table(os.environ["CARDS_TABLE_NAME"])
MAX_AMOUNT = Decimal("999999999.99")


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
    if isinstance(raw, dict):
        return raw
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


def parse_amount(value, field, allow_zero):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{field} debe ser un monto válido.") from None

    if not amount.is_finite() or amount < 0 or (not allow_zero and amount == 0):
        comparator = "no puede ser negativo" if allow_zero else "debe ser mayor que cero"
        raise ValueError(f"{field} {comparator}.")
    if amount > MAX_AMOUNT:
        raise ValueError(f"{field} supera el máximo permitido.")
    if amount.as_tuple().exponent < -2:
        raise ValueError(f"{field} admite hasta dos decimales.")
    return amount


def parse_day(value, field):
    try:
        day = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} debe ser un día entre 1 y 31.") from None
    if isinstance(value, bool) or str(day) != str(value).strip() or not 1 <= day <= 31:
        raise ValueError(f"{field} debe ser un día entre 1 y 31.")
    return day


def list_cards(user_id):
    result = table.query(
        KeyConditionExpression=Key("userId").eq(user_id),
        ScanIndexForward=False,
        Limit=100,
    )
    cards = [
        {**card, "type": card.get("type", "credit"), "active": card.get("active", True)}
        for card in result.get("Items", [])
    ]
    return response(200, {"count": len(cards), "cards": cards})


def save_card(payload, user_id):
    supplied_card_id = str(payload.get("cardId", "")).strip()
    if supplied_card_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", supplied_card_id):
        raise ValueError("cardId tiene un formato no válido.")
    card_id = supplied_card_id or uuid.uuid4().hex
    existing = table.get_item(Key={"userId": user_id, "cardId": card_id}).get("Item")

    name = str(payload.get("name", "")).strip()
    issuer = str(payload.get("issuer", "")).strip()
    if not name or len(name) > 80:
        raise ValueError("name es obligatorio y debe tener hasta 80 caracteres.")
    if not issuer or len(issuer) > 60:
        raise ValueError("issuer es obligatorio y debe tener hasta 60 caracteres.")

    card_type = str(payload.get("type", (existing or {}).get("type", "credit"))).strip().lower()
    if card_type not in ("credit", "debit"):
        raise ValueError("type debe ser credit o debit.")

    current_balance = parse_amount(payload.get("currentBalance", "0"), "currentBalance", True)
    active = payload.get("active", (existing or {}).get("active", True))
    if not isinstance(active, bool):
        raise ValueError("active debe ser verdadero o falso.")

    credit_limit = None
    cutoff_day = None
    payment_due_day = None
    if card_type == "credit":
        credit_limit = parse_amount(payload.get("creditLimit"), "creditLimit", False)
        cutoff_day = parse_day(payload.get("cutoffDay"), "cutoffDay")
        payment_due_day = parse_day(payload.get("paymentDueDay"), "paymentDueDay")

    now = (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )
    item = {
        "userId": user_id,
        "cardId": card_id,
        "name": name,
        "issuer": issuer,
        "type": card_type,
        "active": active,
        "currentBalance": current_balance,
        "createdAt": existing.get("createdAt", now) if existing else now,
        "updatedAt": now,
    }
    if card_type == "credit":
        item.update({
            "creditLimit": credit_limit,
            "cutoffDay": cutoff_day,
            "paymentDueDay": payment_due_day,
        })
    table.put_item(Item=item)
    logger.info("Tarjeta guardada: cardId=%s", card_id)
    status_code = 200 if existing else 201
    message = "Tarjeta actualizada." if existing else "Tarjeta guardada."
    return response(status_code, {"message": message, "card": item})


def set_card_active(user_id, card_id, payload):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", card_id):
        return response(400, {"message": "cardId tiene un formato no válido."})
    active = payload.get("active")
    if not isinstance(active, bool):
        return response(400, {"message": "active debe ser verdadero o falso."})

    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    try:
        result = table.update_item(
            Key={"userId": user_id, "cardId": card_id},
            UpdateExpression="SET #active = :active, updatedAt = :updatedAt",
            ConditionExpression=Attr("cardId").exists(),
            ExpressionAttributeNames={"#active": "active"},
            ExpressionAttributeValues={":active": active, ":updatedAt": now},
            ReturnValues="ALL_NEW",
        )
    except Exception as error:
        if getattr(error, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return response(404, {"message": "No se encontró esa tarjeta en esta cuenta."})
        raise

    return response(200, {"message": "Estado de la tarjeta actualizado.", "card": result.get("Attributes", {})})


def handler(event, context):
    request_context = event.get("requestContext") or {}
    http_context = request_context.get("http") or {}
    method = str(http_context.get("method", "")).upper()
    if not method:
        method = str(event.get("routeKey", "")).split(" ", 1)[0].upper()
    if os.environ.get("PAUSE_WRITES", "false").strip().lower() == "true" and method in {
        "POST", "PUT", "PATCH", "DELETE"
    }:
        return response(503, {"message": "El servicio está en pausa de escritura por mantenimiento. Intenta más tarde."})

    if os.environ.get("DATABASE_MODE", "DYNAMODB").strip().upper() == "AURORA":
        from aurora_cards import handler as aurora_handler

        return aurora_handler(event, context)

    try:
        user_id = authenticated_user_id(event)
        if not user_id:
            return response(401, {"message": "Se requiere iniciar sesión."})

        request_context = event.get("requestContext") or {}
        http_context = request_context.get("http") or {}
        method = str(http_context.get("method", "")).upper()

        if method == "GET":
            return list_cards(user_id)
        if method == "POST":
            return save_card(parse_body(event), user_id)
        if method == "PATCH":
            path_parameters = event.get("pathParameters") or {}
            return set_card_active(
                user_id,
                str(path_parameters.get("cardId", "")).strip(),
                parse_body(event),
            )
        return response(405, {"message": "Método no permitido. Usa GET, POST o PATCH."})
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:
        return response(400, {"message": str(error)})
    except Exception:
        logger.exception("Error procesando la tarjeta")
        return response(500, {"message": "Error interno. Revisa CloudWatch Logs."})
