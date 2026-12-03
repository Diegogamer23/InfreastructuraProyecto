import importlib.util
import json
import os
import sys
import types
import unittest
from pathlib import Path

SOURCE_DIR = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SOURCE_DIR))
os.environ["AWS_ACCESS_KEY_ID"] = "test-access-key"
os.environ["AWS_SECRET_ACCESS_KEY"] = "test-secret-key"
os.environ["AWS_DEFAULT_REGION"] = "us-east-1"
os.environ["TRANSACTIONS_TABLE_NAME"] = "test-transactions-table"
os.environ["CARDS_TABLE_NAME"] = "test-cards-table"
os.environ["BUDGETS_TABLE_NAME"] = "test-budgets-table"

# Schema tests only inspect SQL; the local test environment need not install
# the PostgreSQL driver that is packaged for the Lambda runtime.
pg8000_module = types.ModuleType("pg8000")
pg8000_dbapi_module = types.ModuleType("pg8000.dbapi")
pg8000_dbapi_module.connect = lambda **kwargs: None
pg8000_module.dbapi = pg8000_dbapi_module
sys.modules.setdefault("pg8000", pg8000_module)
sys.modules.setdefault("pg8000.dbapi", pg8000_dbapi_module)

from aurora_db import apply_schema  # noqa: E402
from aurora_migration import budget_key_for_transaction, handler as migration_handler, read_key_set  # noqa: E402


class RecordingCursor:
    def __init__(self):
        self.statements = []
        self.rows = []

    def execute(self, statement):
        self.statements.append(statement)

    def fetchall(self):
        return self.rows

    def close(self):
        pass


class RecordingConnection:
    def __init__(self):
        self.recording_cursor = RecordingCursor()

    def cursor(self):
        return self.recording_cursor


class RelationalBudgetLinkTests(unittest.TestCase):
    def test_expense_links_to_same_users_month_and_category_budget(self):
        item = {
            "userId": "cognito-user-a",
            "type": "expense",
            "date": "2026-12-02",
            "category": "Comida",
        }
        budget_keys = {("cognito-user-a", "2026-12", "comida"): "2026-12#comida"}

        self.assertEqual(budget_key_for_transaction(item, budget_keys), "2026-12#comida")

    def test_income_does_not_reduce_an_expense_budget(self):
        item = {
            "userId": "cognito-user-a",
            "type": "income",
            "date": "2026-12-02",
            "category": "Comida",
        }
        budget_keys = {("cognito-user-a", "2026-12", "comida"): "2026-12#comida"}

        self.assertIsNone(budget_key_for_transaction(item, budget_keys))

    def test_schema_enforces_card_and_budget_references(self):
        connection = RecordingConnection()

        apply_schema(connection)
        schema_sql = "\n".join(connection.recording_cursor.statements)

        self.assertIn("FOREIGN KEY (user_id, card_id)", schema_sql)
        self.assertIn("FOREIGN KEY (user_id, budget_key)", schema_sql)
        self.assertIn("ADD COLUMN IF NOT EXISTS budget_key", schema_sql)
        self.assertIn("transactions_by_user_budget", schema_sql)

    def test_migration_requires_pause_flag_from_cloudformation(self):
        with unittest.mock.patch.dict(os.environ, {"PAUSE_WRITES": "false"}):
            result = migration_handler({
                "action": "migrate",
                "confirm": "MIGRAR",
                "writesPaused": True,
            }, None)

        self.assertEqual(result["statusCode"], 400)

    def test_migration_returns_json_after_verified_copy(self):
        result_payload = {
            "verified": True,
            "sourceCounts": {"cards": 1, "transactions": 2, "budgets": 1},
            "targetCounts": {"cards": 1, "transactions": 2, "budgets": 1},
            "keyMismatches": {
                "cards": {"missing": 0, "extra": 0},
                "transactions": {"missing": 0, "extra": 0},
                "budgets": {"missing": 0, "extra": 0},
            },
        }
        event = {"action": "migrate", "confirm": "MIGRAR", "writesPaused": True}
        with unittest.mock.patch.dict(os.environ, {"PAUSE_WRITES": "true"}), \
                unittest.mock.patch("aurora_migration.migrate_to_aurora", return_value=result_payload):
            result = migration_handler(event, None)

        self.assertEqual(result["statusCode"], 200)
        self.assertEqual(json.loads(result["body"]), result_payload)

    def test_verification_reads_only_scoped_keys(self):
        connection = RecordingConnection()
        connection.recording_cursor.rows = [("user-1", "tx-1")]

        keys = read_key_set(connection, "transactions")

        self.assertEqual(keys, {("user-1", "tx-1")})
        self.assertIn("SELECT user_id, transaction_id FROM finance.transactions", connection.recording_cursor.statements[0])


if __name__ == "__main__":
    unittest.main()
