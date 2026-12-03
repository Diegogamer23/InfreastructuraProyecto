import base64
import json
import logging
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from aurora_db import db_connection, ensure_user, json_default, row_dict


logger = logging.getLogger()
logger.setLevel(logging.INFO)
ALLOWED_CATEGORIES = {
    "comida", "vivienda", "transporte", "servicios", "salud",
    "escuela", "ropa", "entretenimiento", "ahorro", "otros",
}
BUDGET_COLUMNS = """
    user_id AS "userId", budget_key AS "budgetKey", month, category,
    limit_amount AS "limitAmount", updated_at AS "updatedAt"
"""
BUDGET_AGGREGATE_COLUMNS = """
    b.user_id AS "userId", b.budget_key AS "budgetKey", b.month, b.category,
    b.limit_amount AS "limitAmount", b.updated_at AS "updatedAt"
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


def validate_month(value):
    month = str(value or "").strip()
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise ValueError("month debe tener formato YYYY-MM.")
    datetime.strptime(month, "%Y-%m")
    return month


def list_budgets(user_id, month):
    with db_connection() as connection:
        cursor = connection.cursor()
        try:
            if month:
                cursor.execute(
                    f"""
                    SELECT {BUDGET_AGGREGATE_COLUMNS}, COALESCE(SUM(t.amount), 0) AS "spentAmount"
                    FROM finance.budgets b
                    LEFT JOIN finance.transactions t
                      ON t.user_id = b.user_id
                     AND t.budget_key = b.budget_key
                     AND t.transaction_type = 'expense'
                     AND t.status = 'actual'
                     AND t.transaction_date >= to_date(b.month, 'YYYY-MM')
                     AND t.transaction_date < (to_date(b.month, 'YYYY-MM') + INTERVAL '1 month')
                    WHERE b.user_id = %s AND b.month = %s
                    GROUP BY b.user_id, b.budget_key, b.month, b.category, b.limit_amount, b.updated_at
                    ORDER BY b.category LIMIT 100
                    """,
                    (user_id, month),
                )
            else:
                cursor.execute(
                    f"""
                    SELECT {BUDGET_AGGREGATE_COLUMNS}, COALESCE(SUM(t.amount), 0) AS "spentAmount"
                    FROM finance.budgets b
                    LEFT JOIN finance.transactions t
                      ON t.user_id = b.user_id
                     AND t.budget_key = b.budget_key
                     AND t.transaction_type = 'expense'
                     AND t.status = 'actual'
                     AND t.transaction_date >= to_date(b.month, 'YYYY-MM')
                     AND t.transaction_date < (to_date(b.month, 'YYYY-MM') + INTERVAL '1 month')
                    WHERE b.user_id = %s
                    GROUP BY b.user_id, b.budget_key, b.month, b.category, b.limit_amount, b.updated_at
                    ORDER BY b.month DESC, b.category LIMIT 100
                    """,
                    (user_id,),
                )
            budgets = [row_dict(cursor, row) for row in cursor.fetchall()]
        finally:
            cursor.close()
    return response(200, {"count": len(budgets), "budgets": budgets})


def save_budget(payload, user_id):
    month = validate_month(payload.get("month"))
    category = str(payload.get("category", "")).strip().lower()
    if category not in ALLOWED_CATEGORIES:
        return response(400, {"message": "category no es una categoría válida."})

    try:
        limit_amount = Decimal(str(payload["limitAmount"]))
    except (KeyError, InvalidOperation, TypeError, ValueError):
        return response(400, {"message": "limitAmount debe ser un número válido."})
    if not limit_amount.is_finite() or limit_amount <= 0:
        return response(400, {"message": "limitAmount debe ser mayor que cero."})

    budget_key = f"{month}#{category}"
    updated_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    with db_connection() as connection:
        cursor = connection.cursor()
        try:
            ensure_user(cursor, user_id)
            cursor.execute(
                f"""
                INSERT INTO finance.budgets
                    (user_id, budget_key, month, category, limit_amount, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, budget_key) DO UPDATE SET
                    month = EXCLUDED.month,
                    category = EXCLUDED.category,
                    limit_amount = EXCLUDED.limit_amount,
                    updated_at = EXCLUDED.updated_at
                RETURNING {BUDGET_COLUMNS}
                """,
                (user_id, budget_key, month, category, limit_amount, updated_at),
            )
            budget = row_dict(cursor, cursor.fetchone())
            cursor.execute(
                """
                UPDATE finance.transactions
                SET budget_key = %s
                WHERE user_id = %s
                  AND transaction_type = 'expense'
                  AND transaction_date >= to_date(%s, 'YYYY-MM')
                  AND transaction_date < (to_date(%s, 'YYYY-MM') + INTERVAL '1 month')
                  AND lower(category) = %s
                """,
                (budget_key, user_id, month, month, category),
            )
        finally:
            cursor.close()
    return response(201, {"message": "Presupuesto guardado.", "budget": budget})


def handler(event, context):
    try:
        user_id = authenticated_user_id(event)
        if not user_id:
            return response(401, {"message": "Se requiere iniciar sesión."})

        method = str(((event.get("requestContext") or {}).get("http") or {}).get("method", "")).upper()
        if method == "GET":
            query = event.get("queryStringParameters") or {}
            month = validate_month(query["month"]) if query.get("month") else ""
            return list_budgets(user_id, month)
        if method == "POST":
            return save_budget(parse_body(event), user_id)
        return response(405, {"message": "Método no permitido. Usa GET o POST."})
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:
        return response(400, {"message": str(error)})
    except Exception:
        logger.exception("Error procesando el presupuesto")
        return response(500, {"message": "Error interno. Revisa CloudWatch Logs."})
