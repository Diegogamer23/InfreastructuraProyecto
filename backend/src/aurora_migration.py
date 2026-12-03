"""One-time, non-public DynamoDB to Aurora migration Lambda.

Invoke directly through AWS with {"action":"migrate","confirm":"MIGRAR",
"writesPaused":true} while the app is still configured to read/write DynamoDB
and writes are paused for the migration window. It returns only row counts,
never financial values or user identifiers. Writes use upserts so a retry is
safe before the application cutover.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
import json
import logging
import os

import boto3

from aurora_db import apply_schema, db_connection, ensure_application_role, ensure_user


logger = logging.getLogger()
logger.setLevel(logging.INFO)
dynamodb = boto3.resource("dynamodb")
transactions_table = dynamodb.Table(os.environ["TRANSACTIONS_TABLE_NAME"])
cards_table = dynamodb.Table(os.environ["CARDS_TABLE_NAME"])
budgets_table = dynamodb.Table(os.environ["BUDGETS_TABLE_NAME"])
ADMIN_USER = os.environ.get("AURORA_ADMIN_USER", "postgres")


def scan_all(table):
    items = []
    options = {"ConsistentRead": True}
    while True:
        result = table.scan(**options)
        items.extend(result.get("Items", []))
        last_key = result.get("LastEvaluatedKey")
        if not last_key:
            break
        options["ExclusiveStartKey"] = last_key
    return items


def required_text(item, key, fallback=None):
    value = item.get(key, fallback)
    if value is None:
        return None
    return str(value)


def numeric(value, fallback=None):
    if value is None or str(value).strip() == "":
        return fallback
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def iso_timestamp(value, fallback):
    if value:
        return str(value)
    return fallback


def date_value(value, fallback=None):
    if value in (None, ""):
        return fallback
    return date.fromisoformat(str(value)[:10])


def budget_key_for_transaction(item, budget_keys):
    """Return the matching user's monthly category budget for an expense."""
    if str(item.get("type", "expense")).strip().lower() != "expense":
        return None
    transaction_date = date_value(item.get("date"))
    user_id = required_text(item, "userId", "")
    category = str(item.get("category", "otros")).strip().lower()
    return budget_keys.get((user_id, transaction_date.strftime("%Y-%m"), category))


def migrate_cards(connection, items):
    inserted = 0
    cursor = connection.cursor()
    try:
        for item in items:
            user_id = required_text(item, "userId")
            card_id = required_text(item, "cardId")
            if not user_id or not card_id:
                raise ValueError("Hay una tarjeta sin clave de usuario o de tarjeta.")
            ensure_user(cursor, user_id)
            card_type = str(item.get("type", "credit")).strip().lower()
            if card_type not in ("credit", "debit"):
                raise ValueError("Hay una tarjeta con tipo no reconocido.")
            credit_limit = numeric(item.get("creditLimit")) if card_type == "credit" else None
            cutoff_day = int(item["cutoffDay"]) if card_type == "credit" and item.get("cutoffDay") is not None else None
            payment_due_day = int(item["paymentDueDay"]) if card_type == "credit" and item.get("paymentDueDay") is not None else None
            now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            cursor.execute(
                """
                INSERT INTO finance.cards
                    (user_id, card_id, name, issuer, card_type, active, current_balance,
                     credit_limit, cutoff_day, payment_due_day, created_at, updated_at)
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
                """,
                (
                    user_id,
                    card_id,
                    str(item.get("name", "Tarjeta"))[:80],
                    str(item.get("issuer", "Sin emisor"))[:60],
                    card_type,
                    item.get("active", True) is not False,
                    numeric(item.get("currentBalance"), Decimal("0")),
                    credit_limit,
                    cutoff_day,
                    payment_due_day,
                    iso_timestamp(item.get("createdAt"), now),
                    iso_timestamp(item.get("updatedAt"), now),
                ),
            )
            inserted += 1
    finally:
        cursor.close()
    return inserted


def migrate_budgets(connection, items):
    inserted = 0
    cursor = connection.cursor()
    try:
        for item in items:
            user_id = required_text(item, "userId")
            budget_key = required_text(item, "budgetKey")
            month = required_text(item, "month")
            category = str(item.get("category", "")).strip().lower()
            if not user_id or not budget_key or not month or not category:
                raise ValueError("Hay un presupuesto sin sus claves obligatorias.")
            ensure_user(cursor, user_id)
            cursor.execute(
                """
                INSERT INTO finance.budgets
                    (user_id, budget_key, month, category, limit_amount, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, budget_key) DO UPDATE SET
                    month = EXCLUDED.month,
                    category = EXCLUDED.category,
                    limit_amount = EXCLUDED.limit_amount,
                    updated_at = EXCLUDED.updated_at
                """,
                (
                    user_id,
                    budget_key,
                    month,
                    category,
                    numeric(item.get("limitAmount")),
                    iso_timestamp(item.get("updatedAt"), datetime.now(timezone.utc).isoformat()),
                ),
            )
            inserted += 1
    finally:
        cursor.close()
    return inserted


def migrate_transactions(connection, items, cards, budgets):
    card_keys = {
        (str(card.get("userId", "")), str(card.get("cardId", "")))
        for card in cards
    }
    missing_card_references = sum(
        1
        for item in items
        if item.get("cardId")
        and (str(item.get("userId", "")), str(item.get("cardId", ""))) not in card_keys
    )
    if missing_card_references:
        raise ValueError(
            f"Migración detenida: {missing_card_references} movimientos apuntan a una tarjeta que no existe."
        )

    budget_keys = {
        (
            str(budget.get("userId", "")),
            str(budget.get("month", "")),
            str(budget.get("category", "")).strip().lower(),
        ): str(budget.get("budgetKey", ""))
        for budget in budgets
    }

    inserted = 0
    cursor = connection.cursor()
    try:
        for item in items:
            user_id = required_text(item, "userId")
            transaction_id = required_text(item, "transactionId")
            transaction_type = str(item.get("type", "expense")).strip().lower()
            status = str(item.get("status", "actual")).strip().lower()
            transaction_date = date_value(item.get("date"))
            if not user_id or not transaction_id or not transaction_date:
                raise ValueError("Hay un movimiento sin clave o fecha válida.")
            if transaction_type not in ("expense", "income") or status not in ("actual", "planned"):
                raise ValueError("Hay un movimiento con tipo o estado no reconocido.")
            payment_method = str(item.get("paymentMethod", "cash")).strip().lower()
            if payment_method not in ("cash", "debit", "credit", "transfer"):
                raise ValueError("Hay un movimiento con forma de pago no reconocida.")
            amount = numeric(item.get("amount"))
            tax = numeric(item.get("tax"))
            if amount is None or amount <= 0 or (tax is not None and tax < 0):
                raise ValueError("Hay un movimiento con un monto no válido.")
            category = str(item.get("category", "otros"))[:60]
            budget_key = budget_key_for_transaction(item, budget_keys)
            ensure_user(cursor, user_id)
            cursor.execute(
                """
                INSERT INTO finance.transactions
                    (user_id, transaction_id, transaction_type, status, amount, tax,
                     category, description, transaction_date, payment_method, created_at,
                     card_id, budget_key, planned_date, executed_at, receipt_id, receipt_type, receipt_file_name)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, transaction_id) DO UPDATE SET
                    transaction_type = EXCLUDED.transaction_type,
                    status = EXCLUDED.status,
                    amount = EXCLUDED.amount,
                    tax = EXCLUDED.tax,
                    category = EXCLUDED.category,
                    description = EXCLUDED.description,
                    transaction_date = EXCLUDED.transaction_date,
                    payment_method = EXCLUDED.payment_method,
                    card_id = EXCLUDED.card_id,
                    budget_key = EXCLUDED.budget_key,
                    planned_date = EXCLUDED.planned_date,
                    executed_at = EXCLUDED.executed_at,
                    receipt_id = EXCLUDED.receipt_id,
                    receipt_type = EXCLUDED.receipt_type,
                    receipt_file_name = EXCLUDED.receipt_file_name
                """,
                (
                    user_id,
                    transaction_id,
                    transaction_type,
                    status,
                    amount,
                    tax,
                    category,
                    str(item.get("description", ""))[:200],
                    transaction_date,
                    payment_method,
                    iso_timestamp(item.get("createdAt"), datetime.now(timezone.utc).isoformat()),
                    required_text(item, "cardId"),
                    budget_key,
                    date_value(item.get("plannedDate")),
                    required_text(item, "executedAt"),
                    required_text(item, "receiptId"),
                    required_text(item, "receiptType"),
                    required_text(item, "receiptFileName"),
                ),
            )
            inserted += 1
    finally:
        cursor.close()
    return inserted


def count_rows(connection, table_name):
    cursor = connection.cursor()
    try:
        cursor.execute(f"SELECT COUNT(*) FROM finance.{table_name}")
        return int(cursor.fetchone()[0])
    finally:
        cursor.close()


def read_key_set(connection, table_name):
    """Read only natural keys for exact migration verification."""
    key_columns = {
        "cards": "card_id",
        "transactions": "transaction_id",
        "budgets": "budget_key",
    }
    key_column = key_columns[table_name]
    cursor = connection.cursor()
    try:
        cursor.execute(f"SELECT user_id, {key_column} FROM finance.{table_name}")
        return {(str(user_id), str(item_key)) for user_id, item_key in cursor.fetchall()}
    finally:
        cursor.close()


def fetch_aurora_rows(connection, statement):
    cursor = connection.cursor()
    try:
        cursor.execute(statement)
        return [
            {description[0]: value for description, value in zip(cursor.description, row)}
            for row in cursor.fetchall()
        ]
    finally:
        cursor.close()


def dynamodb_item(item):
    """Map nullable PostgreSQL rows to safe DynamoDB resource values."""
    return {
        key: value.isoformat() if isinstance(value, (date, datetime)) else value
        for key, value in item.items()
        if value is not None
    }


def restore_dynamodb_from_aurora(connection):
    """Copy Aurora rows back before a rollback; never delete older DynamoDB rows."""
    rows = {
        "cards": fetch_aurora_rows(
            connection,
            '''SELECT user_id AS "userId", card_id AS "cardId", name, issuer,
                      card_type AS "type", active, current_balance AS "currentBalance",
                      credit_limit AS "creditLimit", cutoff_day AS "cutoffDay",
                      payment_due_day AS "paymentDueDay", created_at AS "createdAt",
                      updated_at AS "updatedAt" FROM finance.cards''',
        ),
        "budgets": fetch_aurora_rows(
            connection,
            '''SELECT user_id AS "userId", budget_key AS "budgetKey", month,
                      category, limit_amount AS "limitAmount", updated_at AS "updatedAt"
               FROM finance.budgets''',
        ),
        "transactions": fetch_aurora_rows(
            connection,
            '''SELECT user_id AS "userId", transaction_id AS "transactionId",
                      transaction_type AS type, status, amount, tax, category, description,
                      transaction_date AS date, payment_method AS "paymentMethod",
                      created_at AS "createdAt", card_id AS "cardId",
                      planned_date AS "plannedDate", executed_at AS "executedAt",
                      receipt_id AS "receiptId", receipt_type AS "receiptType",
                      receipt_file_name AS "receiptFileName" FROM finance.transactions''',
        ),
    }
    target_tables = {
        "cards": cards_table,
        "budgets": budgets_table,
        "transactions": transactions_table,
    }
    key_fields = {
        "cards": ("userId", "cardId"),
        "budgets": ("userId", "budgetKey"),
        "transactions": ("userId", "transactionId"),
    }
    restored_counts = {}
    verified_counts = {}
    for name, target_table in target_tables.items():
        source_rows = rows[name]
        for item in source_rows:
            target_table.put_item(Item=dynamodb_item(item))
        target_keys = {
            tuple(str(item[field]) for field in key_fields[name])
            for item in scan_all(target_table)
        }
        expected_keys = {
            tuple(str(item[field]) for field in key_fields[name])
            for item in source_rows
        }
        restored_counts[name] = len(source_rows)
        verified_counts[name] = len(target_keys)
        if not expected_keys.issubset(target_keys):
            raise RuntimeError(f"No se verificó la restauración de la tabla {name}.")
    return restored_counts, verified_counts


def migrate_to_aurora():
    source = {
        "cards": scan_all(cards_table),
        "transactions": scan_all(transactions_table),
        "budgets": scan_all(budgets_table),
    }
    with db_connection(ADMIN_USER) as connection:
        apply_schema(connection)
        ensure_application_role(connection)
        card_count = migrate_cards(connection, source["cards"])
        budget_count = migrate_budgets(connection, source["budgets"])
        transaction_count = migrate_transactions(
            connection,
            source["transactions"],
            source["cards"],
            source["budgets"],
        )
        target_counts = {
            "cards": count_rows(connection, "cards"),
            "transactions": count_rows(connection, "transactions"),
            "budgets": count_rows(connection, "budgets"),
        }
        source_counts = {key: len(value) for key, value in source.items()}
        source_key_fields = {
            "cards": "cardId",
            "transactions": "transactionId",
            "budgets": "budgetKey",
        }
        key_mismatches = {}
        for table_name, item_key in source_key_fields.items():
            source_keys = {
                (str(item.get("userId", "")), str(item.get(item_key, "")))
                for item in source[table_name]
            }
            target_keys = read_key_set(connection, table_name)
            key_mismatches[table_name] = {
                "missing": len(source_keys - target_keys),
                "extra": len(target_keys - source_keys),
            }
    verified = all(
        source_counts[key] == target_counts[key]
        and key_mismatches[key]["missing"] == 0
        and key_mismatches[key]["extra"] == 0
        for key in source_counts
    )
    logger.info(
        "Relational backfill completed; source counts=%s; target counts=%s; key mismatches=%s; verified=%s",
        source_counts,
        target_counts,
        key_mismatches,
        verified,
    )
    return {
        "verified": verified,
        "sourceCounts": source_counts,
        "targetCounts": target_counts,
        "keyMismatches": key_mismatches,
        "upsertedCounts": {
            "cards": card_count,
            "transactions": transaction_count,
            "budgets": budget_count,
        },
    }


def handler(event, context):
    expected_confirmation = {"migrate": "MIGRAR", "rollback": "RESTAURAR"}
    if (
        event.get("action") not in ("migrate", "rollback")
        or event.get("confirm") != expected_confirmation.get(event.get("action"))
        or event.get("writesPaused") is not True
        or os.environ.get("PAUSE_WRITES", "false").strip().lower() != "true"
    ):
        return {
            "statusCode": 400,
            "body": '{"message":"Pausa PauseWrites en CloudFormation y confirma action, confirmación y writesPaused=true."}',
        }

    try:
        if event["action"] == "migrate":
            result = migrate_to_aurora()
        else:
            with db_connection(ADMIN_USER) as connection:
                apply_schema(connection)
                source_counts, target_counts = restore_dynamodb_from_aurora(connection)
            verified = all(source_counts[key] <= target_counts[key] for key in source_counts)
            logger.info(
                "DynamoDB rollback copy completed; source counts=%s; target counts=%s; verified=%s",
                source_counts,
                target_counts,
                verified,
            )
            result = {
                "verified": verified,
                "sourceCounts": source_counts,
                "targetCounts": target_counts,
            }
        return {
            "statusCode": 200 if result["verified"] else 409,
            "body": json.dumps(result),
        }
    except Exception:
        logger.exception("Falló la migración; las tablas DynamoDB no fueron modificadas.")
        return {
            "statusCode": 500,
            "body": '{"message":"La migración falló. DynamoDB sigue intacto; revisa los logs sin compartir datos financieros."}',
        }
