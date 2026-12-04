import base64
import json
import logging
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from aurora_db import db_connection, ensure_user, json_default, row_dict


logger = logging.getLogger()
logger.setLevel(logging.INFO)
MAX_AMOUNT = Decimal("999999999.99")
CARD_COLUMNS = """
    user_id AS "userId", card_id AS "cardId", name, issuer,
    card_type AS type, active, current_balance AS "currentBalance",
    credit_limit AS "creditLimit", cutoff_day AS "cutoffDay",
    payment_due_day AS "paymentDueDay", created_at AS "createdAt",
    updated_at AS "updatedAt"
"""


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
    claims = ((event.get("requestContext") or {}).get("authorizer") or {}).get("jwt", {}).get("claims") or {}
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
    with db_connection() as connection:
        cursor = connection.cursor()
        try:
            cursor.execute(
                f"SELECT {CARD_COLUMNS} FROM finance.cards WHERE user_id = %s ORDER BY created_at DESC LIMIT 100",
                (user_id,),
            )
            cards = [row_dict(cursor, row) for row in cursor.fetchall()]
        finally:
            cursor.close()
    return response(200, {"count": len(cards), "cards": cards})


def save_card(payload, user_id):
    supplied_card_id = str(payload.get("cardId", "")).strip()
    if supplied_card_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", supplied_card_id):
        raise ValueError("cardId tiene un formato no válido.")
    card_id = supplied_card_id or uuid.uuid4().hex

    with db_connection() as connection:
        cursor = connection.cursor()
        try:
            cursor.execute(
                f"SELECT {CARD_COLUMNS} FROM finance.cards WHERE user_id = %s AND card_id = %s",
                (user_id, card_id),
            )
            existing = row_dict(cursor, cursor.fetchone())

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

            credit_limit = cutoff_day = payment_due_day = None
            if card_type == "credit":
                credit_limit = parse_amount(payload.get("creditLimit"), "creditLimit", False)
                cutoff_day = parse_day(payload.get("cutoffDay"), "cutoffDay")
                payment_due_day = parse_day(payload.get("paymentDueDay"), "paymentDueDay")

            now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            created_at = (existing or {}).get("createdAt", now)
            ensure_user(cursor, user_id)
            cursor.execute(
                f"""
                INSERT INTO finance.cards
                    (user_id, card_id, name, issuer, card_type, active,
                     current_balance, credit_limit, cutoff_day, payment_due_day,
                     created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, card_id) DO UPDATE SET
                    name = EXCLUDED.name,
                    issuer = EXCLUDED.issuer,
                    card_type = EXCLUDED.card_type,
                    active = EXCLUDED.active,
                    current_balance = EXCLUDED.current_balance,
                    credit_limit = EXCLUDED.credit_limit,
                    cutoff_day = EXCLUDED.cutoff_day,
                    payment_due_day = EXCLUDED.payment_due_day,
                    updated_at = EXCLUDED.updated_at
                RETURNING {CARD_COLUMNS}
                """,
                (
                    user_id, card_id, name, issuer, card_type, active,
                    current_balance, credit_limit, cutoff_day, payment_due_day,
                    created_at, now,
                ),
            )
            card = row_dict(cursor, cursor.fetchone())
        finally:
            cursor.close()

    status_code = 200 if existing else 201
    message = "Tarjeta actualizada." if existing else "Tarjeta guardada."
    return response(status_code, {"message": message, "card": card})


def set_card_active(user_id, card_id, payload):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", card_id):
        return response(400, {"message": "cardId tiene un formato no válido."})
    active = payload.get("active")
    if not isinstance(active, bool):
        return response(400, {"message": "active debe ser verdadero o falso."})

    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    with db_connection() as connection:
        cursor = connection.cursor()
        try:
            cursor.execute(
                f"""
                UPDATE finance.cards
                SET active = %s, updated_at = %s
                WHERE user_id = %s AND card_id = %s
                RETURNING {CARD_COLUMNS}
                """,
                (active, now, user_id, card_id),
            )
            card = row_dict(cursor, cursor.fetchone())
        finally:
            cursor.close()
    if not card:
        return response(404, {"message": "No se encontró esa tarjeta en esta cuenta."})
    return response(200, {"message": "Estado de la tarjeta actualizado.", "card": card})


def handler(event, context):
    try:
        user_id = authenticated_user_id(event)
        if not user_id:
            return response(401, {"message": "Se requiere iniciar sesión."})

        method = str(((event.get("requestContext") or {}).get("http") or {}).get("method", "")).upper()
        if method == "GET":
            return list_cards(user_id)
        if method == "POST":
            return save_card(parse_body(event), user_id)
        if method == "PATCH":
            path = event.get("pathParameters") or {}
            return set_card_active(user_id, str(path.get("cardId", "")).strip(), parse_body(event))
        return response(405, {"message": "Método no permitido. Usa GET, POST o PATCH."})
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:
        return response(400, {"message": str(error)})
    except Exception:
        logger.exception("Error procesando la tarjeta")
        return response(500, {"message": "Error interno. Revisa CloudWatch Logs."})
