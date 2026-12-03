import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

SOURCE_FILE = Path(__file__).resolve().parents[1] / "src" / "cards" / "handler.py"
sys.path.insert(0, str(SOURCE_FILE.parent))
os.environ.setdefault("AWS_ACCESS_KEY_ID", "test-access-key")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test-secret-key")
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("CARDS_TABLE_NAME", "test-cards-table")

spec = importlib.util.spec_from_file_location("cards_handler", SOURCE_FILE)
cards_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cards_module)


def api_event(method, body=None, user_id="user-test-1", card_id=""):
    return {
        "routeKey": f"{method} /cards/{'{cardId}' if card_id else ''}".rstrip("/"),
        "body": json.dumps(body or {}),
        "requestContext": {
            "authorizer": {"jwt": {"claims": {"sub": user_id}}},
            "http": {"method": method},
        },
        "pathParameters": {"cardId": card_id} if card_id else {},
    }


class CardApiTests(unittest.TestCase):
    def setUp(self):
        self.original_table = cards_module.table
        self.table = MagicMock()
        cards_module.table = self.table

    def tearDown(self):
        cards_module.table = self.original_table

    def test_debit_card_does_not_need_credit_limit_or_due_dates(self):
        self.table.get_item.return_value = {}
        result = cards_module.handler(api_event("POST", {
            "type": "debit",
            "name": "Débito principal",
            "issuer": "Banco",
            "currentBalance": "3200.00",
        }), None)

        self.assertEqual(result["statusCode"], 201)
        item = self.table.put_item.call_args.kwargs["Item"]
        self.assertEqual(item["type"], "debit")
        self.assertTrue(item["active"])
        self.assertNotIn("creditLimit", item)
        self.assertNotIn("paymentDueDay", item)

    def test_old_cards_default_to_credit_and_active(self):
        self.table.query.return_value = {"Items": [{"cardId": "old-1", "name": "Anterior"}]}
        result = cards_module.handler(api_event("GET"), None)
        card = json.loads(result["body"])["cards"][0]

        self.assertEqual(card["type"], "credit")
        self.assertTrue(card["active"])

    def test_card_can_be_deactivated_without_deleting_its_history(self):
        self.table.update_item.return_value = {"Attributes": {"cardId": "card-1", "active": False}}
        result = cards_module.handler(api_event("PATCH", {"active": False}, card_id="card-1"), None)

        self.assertEqual(result["statusCode"], 200)
        update = self.table.update_item.call_args.kwargs
        self.assertEqual(update["Key"], {"userId": "user-test-1", "cardId": "card-1"})
        self.assertEqual(update["ExpressionAttributeValues"][":active"], False)
        self.assertEqual(update["ReturnValues"], "ALL_NEW")

    def test_write_pause_blocks_card_changes_during_database_migration(self):
        with unittest.mock.patch.dict(os.environ, {"PAUSE_WRITES": "true"}):
            result = cards_module.handler(api_event("POST", {
                "type": "debit",
                "name": "Tarjeta",
                "issuer": "Banco",
            }), None)

        self.assertEqual(result["statusCode"], 503)
        self.table.put_item.assert_not_called()


if __name__ == "__main__":
    unittest.main()
