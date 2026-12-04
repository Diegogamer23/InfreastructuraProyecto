"""Shared Aurora PostgreSQL access and schema helpers.

Connections use short-lived IAM database tokens and verified TLS. No database
password is stored in Lambda configuration or in this repository.
"""

from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
import os
import ssl

import boto3
import certifi
import pg8000.dbapi


SCHEMA = "finance"
_RDS = None


def _settings(db_user=None):
    host = os.environ.get("AURORA_HOST", "").strip()
    if not host:
        raise RuntimeError("Aurora endpoint is not configured.")
    return {
        "host": host,
        "port": int(os.environ.get("AURORA_PORT", "5432")),
        "database": os.environ.get("AURORA_DATABASE", "postgres"),
        "user": db_user or os.environ.get("AURORA_APP_USER", "finanzas_app"),
        "region": os.environ.get("AWS_REGION", os.environ.get("AWS_DEFAULT_REGION", "us-east-1")),
    }


def connect(db_user=None):
    """Open one TLS-verified PostgreSQL connection authenticated with IAM."""
    global _RDS
    settings = _settings(db_user)
    if _RDS is None:
        _RDS = boto3.client("rds", region_name=settings["region"])
    token = _RDS.generate_db_auth_token(
        DBHostname=settings["host"],
        Port=settings["port"],
        DBUsername=settings["user"],
        Region=settings["region"],
    )
    tls = ssl.create_default_context(cafile=certifi.where())
    # Retry only opening a connection, before any SQL or write has been sent.
    # The gateway can close the first connection while resuming from zero ACU.
    for attempt, timeout in enumerate((20, 5)):
        try:
            return pg8000.dbapi.connect(
                host=settings["host"], port=settings["port"],
                database=settings["database"], user=settings["user"],
                password=token, ssl_context=tls, timeout=timeout,
                tcp_keepalive=True, application_name="finanzas-claras",
            )
        except pg8000.dbapi.InterfaceError as error:
            if attempt or str(error) != "network error":
                raise


@contextmanager
def db_connection(db_user=None):
    connection = connect(db_user)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def ensure_user(cursor, user_id):
    cursor.execute(
        "INSERT INTO finance.app_users (user_id) VALUES (%s) ON CONFLICT (user_id) DO NOTHING",
        (user_id,),
    )


def apply_schema(connection):
    """Create the normalized schema using the administrator IAM database user."""
    statements = [
        "CREATE SCHEMA IF NOT EXISTS finance",
        """
        CREATE TABLE IF NOT EXISTS finance.app_users (
            user_id TEXT PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS finance.cards (
            user_id TEXT NOT NULL REFERENCES finance.app_users(user_id),
            card_id TEXT NOT NULL,
            name VARCHAR(80) NOT NULL,
            issuer VARCHAR(60) NOT NULL,
            card_type VARCHAR(8) NOT NULL CHECK (card_type IN ('credit', 'debit')),
            active BOOLEAN NOT NULL DEFAULT TRUE,
            current_balance NUMERIC(14, 2) NOT NULL DEFAULT 0 CHECK (current_balance >= 0),
            credit_limit NUMERIC(14, 2),
            cutoff_day SMALLINT,
            payment_due_day SMALLINT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, card_id),
            CHECK (
                (card_type = 'debit' AND credit_limit IS NULL AND cutoff_day IS NULL AND payment_due_day IS NULL)
                OR
                card_type = 'credit'
            )
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS finance.transactions (
            user_id TEXT NOT NULL REFERENCES finance.app_users(user_id),
            transaction_id TEXT NOT NULL,
            transaction_type VARCHAR(8) NOT NULL CHECK (transaction_type IN ('expense', 'income')),
            status VARCHAR(8) NOT NULL CHECK (status IN ('actual', 'planned')),
            amount NUMERIC(16, 2) NOT NULL CHECK (amount > 0),
            tax NUMERIC(16, 2) CHECK (tax IS NULL OR tax >= 0),
            category VARCHAR(60) NOT NULL,
            description VARCHAR(200) NOT NULL DEFAULT '',
            transaction_date DATE,
            payment_method VARCHAR(10) NOT NULL CHECK (payment_method IN ('cash', 'debit', 'credit', 'transfer')),
            created_at TEXT NOT NULL,
            card_id TEXT,
            budget_key VARCHAR(80),
            planned_date DATE,
            executed_at TEXT,
            receipt_id TEXT,
            receipt_type VARCHAR(8),
            receipt_file_name VARCHAR(255),
            PRIMARY KEY (user_id, transaction_id),
            FOREIGN KEY (user_id, card_id) REFERENCES finance.cards(user_id, card_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS finance.budgets (
            user_id TEXT NOT NULL REFERENCES finance.app_users(user_id),
            budget_key VARCHAR(80) NOT NULL,
            month CHAR(7) NOT NULL,
            category VARCHAR(60) NOT NULL,
            limit_amount NUMERIC(16, 2) NOT NULL CHECK (limit_amount > 0),
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, budget_key),
            UNIQUE (user_id, month, category)
        )
        """,
        # Also upgrades an existing partial schema; null means no matching
        # category/month budget exists for this expense.
        "ALTER TABLE finance.transactions ADD COLUMN IF NOT EXISTS budget_key VARCHAR(80)",
        # Preserve legacy undated movements without inventing financial dates.
        "ALTER TABLE finance.transactions ALTER COLUMN transaction_date DROP NOT NULL",
        "ALTER TABLE finance.transactions ALTER COLUMN created_at DROP NOT NULL",
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'transactions_budget_fk'
                  AND conrelid = 'finance.transactions'::regclass
            ) THEN
                ALTER TABLE finance.transactions
                    ADD CONSTRAINT transactions_budget_fk
                    FOREIGN KEY (user_id, budget_key)
                    REFERENCES finance.budgets(user_id, budget_key);
            END IF;
        END $$
        """,
        "CREATE INDEX IF NOT EXISTS transactions_by_user_date ON finance.transactions (user_id, transaction_date DESC, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS transactions_by_user_card_date ON finance.transactions (user_id, card_id, transaction_date DESC) WHERE card_id IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS transactions_by_user_budget ON finance.transactions (user_id, budget_key, transaction_date DESC) WHERE budget_key IS NOT NULL",
    ]
    cursor = connection.cursor()
    try:
        for statement in statements:
            cursor.execute(statement)
    finally:
        cursor.close()


def ensure_application_role(connection):
    """Create the restricted app role and allow token-based DB authentication."""
    cursor = connection.cursor()
    try:
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", ("finanzas_app",))
        if cursor.fetchone() is None:
            cursor.execute("CREATE ROLE finanzas_app LOGIN")
        cursor.execute("GRANT rds_iam TO finanzas_app")
        cursor.execute("GRANT USAGE ON SCHEMA finance TO finanzas_app")
        cursor.execute(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA finance TO finanzas_app"
        )
        cursor.execute(
            "ALTER DEFAULT PRIVILEGES IN SCHEMA finance "
            "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO finanzas_app"
        )
    finally:
        cursor.close()


def row_dict(cursor, row):
    if row is None:
        return None
    return {description[0]: value for description, value in zip(cursor.description, row)}


def json_default(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        result = value.isoformat()
        return result.replace("+00:00", "Z")
    raise TypeError(f"Tipo no serializable: {type(value).__name__}")
