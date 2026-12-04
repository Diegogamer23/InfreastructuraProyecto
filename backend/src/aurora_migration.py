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
from migration_audit import compare_rows, normalize_source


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
    if transaction_date is None:
        return None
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
            if not user_id or not transaction_id:
                raise ValueError("Hay un movimiento sin clave válida.")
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
                    created_at = EXCLUDED.created_at,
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
                    required_text(item, "createdAt"),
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


def read_aurora_data(connection):
    """Read complete rows internally; callers return only aggregate evidence."""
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
                      created_at AS "createdAt", card_id AS "cardId", budget_key AS "budgetKey",
                      planned_date AS "plannedDate", executed_at AS "executedAt",
                      receipt_id AS "receiptId", receipt_type AS "receiptType",
                      receipt_file_name AS "receiptFileName" FROM finance.transactions''',
        ),
    }
    return rows


def read_dynamodb_data():
    return {"cards": scan_all(cards_table), "budgets": scan_all(budgets_table),
            "transactions": scan_all(transactions_table)}


def relational_audit(connection):
    cursor = connection.cursor()
    try:
        cursor.execute('''SELECT COUNT(*) FROM finance.transactions t
            LEFT JOIN finance.cards c ON c.user_id=t.user_id AND c.card_id=t.card_id
            WHERE t.card_id IS NOT NULL AND c.card_id IS NULL''')
        cards = int(cursor.fetchone()[0])
        cursor.execute('''SELECT COUNT(*) FROM finance.transactions t
            LEFT JOIN finance.budgets b ON b.user_id=t.user_id
              AND b.month=to_char(t.transaction_date, 'YYYY-MM')
              AND b.category=lower(trim(t.category)) AND t.transaction_type='expense'
            WHERE t.budget_key IS DISTINCT FROM b.budget_key''')
        budgets = int(cursor.fetchone()[0])
        cursor.execute("SELECT pg_database_size(current_database())")
        size = int(cursor.fetchone()[0])
        cursor.execute("SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()")
        tls = cursor.fetchone()[0] is True
    finally:
        cursor.close()
    return {"invalidCardLinks": cards, "invalidBudgetLinks": budgets,
            "databaseBytes": size, "tls": tls,
            "verified": cards == 0 and budgets == 0 and tls and size < 1024**3}


def verify_copy(connection, source):
    target = read_aurora_data(connection)
    report = compare_rows(source, target)
    report["relations"] = relational_audit(connection)
    report["verified"] &= report["relations"]["verified"]
    # Also exercise the exact DynamoDB serializer without modifying the source.
    roundtrip = {name: [dynamodb_item(row) for row in rows] for name, rows in target.items()}
    report["rollbackSerialization"] = compare_rows(target, roundtrip)
    report["verified"] &= report["rollbackSerialization"]["verified"]
    return report


def restore_dynamodb_from_aurora(connection):
    """Upsert current Aurora values, then compare every value and natural key."""
    rows = read_aurora_data(connection)
    target_tables = {
        "cards": cards_table,
        "budgets": budgets_table,
        "transactions": transactions_table,
    }
    for name, target_table in target_tables.items():
        for item in rows[name]:
            target_table.put_item(Item=dynamodb_item(item))
    return compare_rows(rows, read_dynamodb_data())


def migrate_to_aurora():
    source = normalize_source(read_dynamodb_data(), datetime.now(timezone.utc).isoformat())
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
        report = verify_copy(connection, source)
        if not report["verified"]:
            connection.rollback()
        report["upsertedCounts"] = {"cards": card_count, "budgets": budget_count, "transactions": transaction_count}
    return report


def handler(event, context):
    if event.get("action") == "preflight":
        with db_connection(ADMIN_USER) as connection:
            cursor = connection.cursor()
            try:
                cursor.execute("SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()")
                tls = cursor.fetchone()[0] is True
            finally:
                cursor.close()
        return {"statusCode": 200, "body": json.dumps({"connected": True, "tls": tls})}
    expected_confirmation = {"migrate": "MIGRAR", "rollback": "RESTAURAR", "verify": "VERIFICAR", "rollback-check": "VERIFICAR"}
    if (
        event.get("action") not in expected_confirmation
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
        elif event["action"] == "rollback":
            with db_connection(ADMIN_USER) as connection:
                result = restore_dynamodb_from_aurora(connection)
        else:
            with db_connection(ADMIN_USER) as connection:
                if event["action"] == "verify":
                    source = normalize_source(read_dynamodb_data(), datetime.now(timezone.utc).isoformat())
                    result = verify_copy(connection, source)
                else:
                    rows = read_aurora_data(connection)
                    converted = {name: [dynamodb_item(r) for r in items] for name, items in rows.items()}
                    result = compare_rows(rows, converted)
                    result["relations"] = relational_audit(connection)
                    result["verified"] &= result["relations"]["verified"]
        return {
            "statusCode": 200 if result["verified"] else 409,
            "body": json.dumps(result),
        }
    except Exception as error:
        # PostgreSQL exception details can contain financial values. Never log them.
        logger.error("Migration action failed; action=%s; errorType=%s", event.get("action"), type(error).__name__)
        return {
            "statusCode": 500,
            "body": json.dumps({"message": "La operación falló; no cambies la base activa. Una restauración puede requerir reintento.", "errorType": type(error).__name__}),
        }
