import base64
import json
import logging
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from aurora_db import db_connection, ensure_user, json_default, row_dict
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
TRANSACTION_COLUMNS = """
    user_id AS "userId", transaction_id AS "transactionId",
    transaction_type AS type, status, amount, tax, category, description,
    transaction_date AS date, payment_method AS "paymentMethod",
    created_at AS "createdAt", card_id AS "cardId",
    budget_key AS "budgetKey",
    planned_date AS "plannedDate", executed_at AS "executedAt",
    receipt_id AS "receiptId", receipt_type AS "receiptType",
    receipt_file_name AS "receiptFileName"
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
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError("El cuerpo debe ser un objeto JSON.")
    return payload


def authenticated_user_id(event):
    claims = ((event.get("requestContext") or {}).get("authorizer") or {}).get("jwt", {}).get("claims") or {}
    return str(claims.get("sub", "")).strip()


def create_transaction(payload, user_id):
    try:
        amount = Decimal(str(payload["amount"]))
    except (KeyError, InvalidOperation, TypeError, ValueError):
        return response(400, {"message": "amount debe ser un número válido."})
    if not amount.is_finite() or amount <= 0:
        return response(400, {"message": "amount debe ser mayor que cero."})

    tax_value = payload.get("tax")
    tax = None
    if tax_value is not None and str(tax_value).strip() != "":
        try:
            tax = Decimal(str(tax_value))
        except (InvalidOperation, TypeError, ValueError):
            return response(400, {"message": "tax debe ser un número válido."})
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

    transaction_date = str(payload.get("date", datetime.now(timezone.utc).date().isoformat())).strip()
    try:
        date.fromisoformat(transaction_date)
    except ValueError:
        return response(400, {"message": "date debe tener formato YYYY-MM-DD."})

    payment_method = str(payload.get("paymentMethod", "cash")).strip().lower()
    if payment_method not in ("cash", "debit", "credit", "transfer"):
        return response(400, {"message": "paymentMethod debe ser cash, debit, credit o transfer."})

    created_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    transaction_id = f"{created_at}#{uuid.uuid4().hex}"
    card_id = str(payload.get("cardId", "")).strip()
    if card_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", card_id):
        return response(400, {"message": "cardId tiene un formato no válido."})

    receipt_id = str(payload.get("receiptId", "")).strip()
    receipt_file_name = None
    if receipt_id:
        try:
            receipt_id = normalize_receipt_id(receipt_id)
            attachment_key, _, _ = find_attachment(user_id, receipt_id, include_pending=True)
            if not attachment_key.startswith(f"pending-attachments/{user_id}/"):
                return response(409, {"message": "Este comprobante ya está asociado a un movimiento."})
        except ReceiptServiceError as error:
            return response(error.status_code, {"message": str(error)})
        receipt_file_name = sanitize_file_name(payload.get("receiptFileName") or receipt_id)

    transaction = {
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
        transaction["tax"] = tax
    if card_id:
        transaction["cardId"] = card_id
    if receipt_id:
        transaction.update({
            "receiptId": receipt_id,
            "receiptType": transaction_type,
            "receiptFileName": receipt_file_name,
        })

    try:
        with db_connection() as connection:
            cursor = connection.cursor()
            try:
                ensure_user(cursor, user_id)
                if card_id:
                    cursor.execute(
                        "SELECT active FROM finance.cards WHERE user_id = %s AND card_id = %s",
                        (user_id, card_id),
                    )
                    card = cursor.fetchone()
                    if not card:
                        return response(400, {"message": "La tarjeta seleccionada no existe en esta cuenta."})
                    if card[0] is not True:
                        return response(400, {"message": "La tarjeta seleccionada está desactivada."})

                budget_key = None
                if transaction_type == "expense":
                    cursor.execute(
                        """
                        SELECT budget_key FROM finance.budgets
                        WHERE user_id = %s AND month = %s AND category = %s
                        """,
                        (user_id, transaction_date[:7], transaction["category"].lower()),
                    )
                    matching_budget = cursor.fetchone()
                    if matching_budget:
                        budget_key = matching_budget[0]

                cursor.execute(
                    """
                    INSERT INTO finance.transactions
                        (user_id, transaction_id, transaction_type, status, amount, tax,
                         category, description, transaction_date, payment_method, created_at,
                         card_id, budget_key, receipt_id, receipt_type, receipt_file_name)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        user_id, transaction_id, transaction_type, status, amount, tax,
                        transaction["category"], transaction["description"], transaction_date,
                        payment_method, created_at, card_id or None, budget_key, receipt_id or None,
                        transaction_type if receipt_id else None, receipt_file_name,
                    ),
                )
                if budget_key:
                    transaction["budgetKey"] = budget_key
            finally:
                cursor.close()
        if receipt_id:
            try:
                promote_attachment(user_id, receipt_id, transaction_type)
            except Exception:
                with db_connection() as connection:
                    cursor = connection.cursor()
                    try:
                        cursor.execute(
                            "DELETE FROM finance.transactions WHERE user_id = %s AND transaction_id = %s",
                            (user_id, transaction_id),
                        )
                    finally:
                        cursor.close()
                raise
    except Exception:
        logger.exception("No se pudo guardar un movimiento en la base relacional")
        raise

    logger.info("Movimiento guardado en base relacional; type=%s status=%s", transaction_type, status)
    return response(201, {"message": "Movimiento guardado.", "transaction": transaction})


def list_transactions(user_id):
    with db_connection() as connection:
        cursor = connection.cursor()
        try:
            cursor.execute(
                f"""
                SELECT {TRANSACTION_COLUMNS}
                FROM finance.transactions
                WHERE user_id = %s
                ORDER BY created_at DESC
                LIMIT 100
                """,
                (user_id,),
            )
            transactions = [row_dict(cursor, row) for row in cursor.fetchall()]
        finally:
            cursor.close()
    return response(200, {"count": len(transactions), "transactions": transactions})


def execute_planned_transaction(user_id, transaction_id):
    if not transaction_id or len(transaction_id) > 120:
        return response(400, {"message": "El identificador del movimiento no es válido."})

    now = datetime.now(timezone.utc)
    executed_at = now.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    local_date = datetime.now(timezone(timedelta(hours=-5))).date().isoformat()
    with db_connection() as connection:
        cursor = connection.cursor()
        try:
            cursor.execute(
                f"""
                UPDATE finance.transactions
                SET status = 'actual',
                    planned_date = COALESCE(planned_date, transaction_date),
                    transaction_date = %s,
                    executed_at = %s,
                    budget_key = CASE
                        WHEN transaction_type = 'expense' THEN (
                            SELECT budget_key FROM finance.budgets b
                            WHERE b.user_id = finance.transactions.user_id
                              AND b.month = to_char(%s::date, 'YYYY-MM')
                              AND b.category = lower(finance.transactions.category)
                        )
                        ELSE NULL
                    END
                WHERE user_id = %s AND transaction_id = %s AND status = 'planned'
                RETURNING {TRANSACTION_COLUMNS}
                """,
                (local_date, executed_at, local_date, user_id, transaction_id),
            )
            transaction = row_dict(cursor, cursor.fetchone())
            if transaction:
                return response(200, {
                    "message": "Movimiento marcado como realizado.",
                    "transaction": transaction,
                })

            cursor.execute(
                "SELECT status FROM finance.transactions WHERE user_id = %s AND transaction_id = %s",
                (user_id, transaction_id),
            )
            existing = cursor.fetchone()
        finally:
            cursor.close()
    if not existing:
        return response(404, {"message": "No se encontró ese movimiento en esta cuenta."})
    return response(409, {"message": "Este movimiento ya está marcado como realizado."})


def delete_user_receipt(user_id, receipt_id, document_type):
    with db_connection() as connection:
        cursor = connection.cursor()
        try:
            cursor.execute(
                """
                UPDATE finance.transactions
                SET receipt_id = NULL, receipt_type = NULL, receipt_file_name = NULL
                WHERE user_id = %s AND receipt_id = %s
                """,
                (user_id, receipt_id),
            )
        finally:
            cursor.close()
    delete_receipt(user_id, receipt_id, document_type)
    return response(200, {"message": "Comprobante eliminado."})


def handler(event, context):
    try:
        user_id = authenticated_user_id(event)
        if not user_id:
            return response(401, {"message": "Se requiere iniciar sesión."})

        route_key = str(event.get("routeKey", ""))
        if route_key == "POST /receipts/upload-url":
            return response(200, create_upload(user_id, parse_body(event)))
        if route_key == "PATCH /transactions/{transactionId}":
            path = event.get("pathParameters") or {}
            return execute_planned_transaction(
                user_id,
                str(path.get("transactionId", "")).strip(),
            )
        if route_key == "GET /receipts/{receiptId}":
            path = event.get("pathParameters") or {}
            receipt_id = normalize_receipt_id(str(path.get("receiptId", "")))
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
            path = event.get("pathParameters") or {}
            receipt_id = normalize_receipt_id(str(path.get("receiptId", "")))
            query = event.get("queryStringParameters") or {}
            return delete_user_receipt(user_id, receipt_id, query.get("type") or None)

        method = str(((event.get("requestContext") or {}).get("http") or {}).get("method", "")).upper()
        if method == "POST":
            return create_transaction(parse_body(event), user_id)
        if method == "GET":
            return list_transactions(user_id)
        return response(405, {"message": "Método no permitido. Usa GET, POST o PATCH."})
    except ReceiptServiceError as error:
        return response(error.status_code, {"message": str(error)})
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:
        return response(400, {"message": str(error)})
    except Exception:
        logger.exception("Error procesando la solicitud con la base relacional")
        return response(500, {"message": "Error interno. Revisa CloudWatch Logs."})
