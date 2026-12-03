import importlib
import importlib.util
import json
import os
import sys
import unittest
from botocore.exceptions import ClientError
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4

SOURCE_DIR = Path(__file__).resolve().parents[1] / "src" / "transactions"
sys.path.insert(0, str(SOURCE_DIR))
os.environ.setdefault("AWS_ACCESS_KEY_ID", "test-access-key")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test-secret-key")
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("RECEIPTS_BUCKET_NAME", "test-receipts-bucket")
os.environ.setdefault("TABLE_NAME", "test-transactions-table")
os.environ.setdefault("TELEGRAM_TABLE_NAME", "test-telegram-table")

import receipt_service

handler_module = importlib.import_module("handler")
TELEGRAM_SOURCE_DIR = Path(__file__).resolve().parents[1] / "src" / "telegram" / "handler.py"
telegram_spec = importlib.util.spec_from_file_location("telegram_webhook_handler", TELEGRAM_SOURCE_DIR)
telegram_module = importlib.util.module_from_spec(telegram_spec)
telegram_spec.loader.exec_module(telegram_module)


def api_event(route_key, method, body=None, user_id="user-test-1", path_parameters=None):
    return {
        "routeKey": route_key,
        "body": json.dumps(body or {}),
        "requestContext": {
            "authorizer": {"jwt": {"claims": {"sub": user_id}}},
            "http": {"method": method},
        },
        "pathParameters": path_parameters or {},
    }


class ReceiptServiceTests(unittest.TestCase):
    def test_upload_url_is_scoped_to_user_and_limited(self):
        signed_post = {"url": "https://s3.example/upload", "fields": {"key": "receipt"}}
        with patch.object(receipt_service.s3, "generate_presigned_post", return_value=signed_post) as create_post:
            result = receipt_service.create_upload("user-42", {"contentType": "image/jpeg"})

        self.assertEqual(result["uploadUrl"], signed_post["url"])
        self.assertEqual(result["expiresInSeconds"], 300)
        args = create_post.call_args.kwargs
        self.assertTrue(args["Key"].startswith("pending-attachments/user-42/"))
        self.assertIn(["content-length-range", 1, 10 * 1024 * 1024], args["Conditions"])

    def test_read_url_checks_receipt_under_authenticated_user_prefix(self):
        receipt_id = str(uuid4())
        with patch.object(receipt_service, "find_attachment", return_value=("receipts/user-42/id", {}, "expense")) as find, patch.object(
            receipt_service.s3, "generate_presigned_url", return_value="https://s3.example/read"
        ) as sign_url:
            result = receipt_service.get_receipt_url("user-42", receipt_id)

        self.assertEqual(result["url"], "https://s3.example/read")
        self.assertEqual(result["expiresInSeconds"], 300)
        find.assert_called_once_with("user-42", receipt_id, None)
        self.assertEqual(sign_url.call_args.args[0], "get_object")

    def test_receipt_outside_user_prefix_returns_not_found(self):
        receipt_id = str(uuid4())
        denied = ClientError(
            {"Error": {"Code": "AccessDenied", "Message": "Access denied"}, "ResponseMetadata": {"HTTPStatusCode": 403}},
            "HeadObject",
        )
        with patch.object(receipt_service.s3, "head_object", side_effect=denied):
            with self.assertRaises(receipt_service.ReceiptServiceError) as error:
                receipt_service.get_receipt_url("another-user", receipt_id)

        self.assertEqual(error.exception.status_code, 404)

    def test_promote_moves_pending_upload_to_expense_prefix(self):
        receipt_id = str(uuid4())
        metadata = {"ContentType": "application/pdf", "ContentLength": 1200}
        with patch.object(
            receipt_service,
            "find_attachment",
            side_effect=[
                receipt_service.ReceiptServiceError(404, "missing"),
                (f"pending-attachments/user-42/{receipt_id}", metadata, None),
            ],
        ), patch.object(receipt_service.s3, "copy_object") as copy, patch.object(
            receipt_service.s3, "delete_object"
        ) as delete:
            result = receipt_service.promote_attachment("user-42", receipt_id, "income")

        self.assertEqual(result[0], f"income-documents/user-42/{receipt_id}")
        self.assertEqual(result[2], "income")
        copy.assert_called_once()
        delete.assert_called_once_with(
            Bucket=receipt_service.BUCKET_NAME,
            Key=f"pending-attachments/user-42/{receipt_id}",
        )

    def test_rejects_unsupported_upload_type(self):
        with self.assertRaises(receipt_service.ReceiptServiceError) as error:
            receipt_service.create_upload("user-42", {"contentType": "text/plain"})
        self.assertEqual(error.exception.status_code, 400)


class ReceiptApiFlowTests(unittest.TestCase):
    def setUp(self):
        self.table = MagicMock()
        self.table.put_item.return_value = {}
        self.original_table = handler_module.table
        self.cards_table = MagicMock()
        self.original_cards_table = handler_module.cards_table
        handler_module.table = self.table
        handler_module.cards_table = self.cards_table

    def tearDown(self):
        handler_module.table = self.original_table
        handler_module.cards_table = self.original_cards_table

    def test_card_selection_must_belong_to_authenticated_user(self):
        self.cards_table.get_item.return_value = {}
        saved = handler_module.handler(api_event(
            "POST /transactions",
            "POST",
            {"amount": "125.00", "category": "comida", "cardId": "someone-elses-card"},
        ), None)

        self.assertEqual(saved["statusCode"], 400)
        self.table.put_item.assert_not_called()
        self.cards_table.get_item.assert_called_once_with(
            Key={"userId": "user-test-1", "cardId": "someone-elses-card"},
            ProjectionExpression="#cardId, #active",
            ExpressionAttributeNames={"#cardId": "cardId", "#active": "active"},
        )

    def test_inactive_card_cannot_be_associated_with_a_new_movement(self):
        self.cards_table.get_item.return_value = {"Item": {"cardId": "old-card", "active": False}}
        saved = handler_module.handler(api_event(
            "POST /transactions",
            "POST",
            {"amount": "125.00", "category": "comida", "cardId": "old-card"},
        ), None)

        self.assertEqual(saved["statusCode"], 400)
        self.table.put_item.assert_not_called()

    def test_planned_movement_can_be_marked_as_executed_only_once(self):
        self.table.get_item.return_value = {"Item": {"status": "planned"}}
        self.table.update_item.return_value = {"Attributes": {"status": "actual"}}
        event = api_event(
            "PATCH /transactions/{transactionId}",
            "PATCH",
            path_parameters={"transactionId": "2026-11-30T10:00:00Z#abc123"},
        )

        result = handler_module.handler(event, None)

        self.assertEqual(result["statusCode"], 200)
        update = self.table.update_item.call_args.kwargs
        self.assertEqual(update["Key"], {"userId": "user-test-1", "transactionId": "2026-11-30T10:00:00Z#abc123"})
        self.assertIn("if_not_exists(plannedDate, #date)", update["UpdateExpression"])
        self.assertEqual(update["ExpressionAttributeValues"][":actual"], "actual")
        self.assertEqual(update["ReturnValues"], "ALL_NEW")

    def test_upload_and_save_receipt_on_expense(self):
        receipt_id = str(uuid4())
        with patch.object(handler_module, "create_upload", return_value={"receiptId": receipt_id, "uploadUrl": "https://s3.example/upload"}), patch.object(
            handler_module, "find_attachment", return_value=("pending-attachments/user-test-1/id", {}, None)
        ) as check_owner, patch.object(
            handler_module, "promote_attachment", return_value=("receipts/user-test-1/id", {}, "expense")
        ) as promote:
            upload = handler_module.handler(api_event("POST /receipts/upload-url", "POST", {"contentType": "image/jpeg"}), None)
            saved = handler_module.handler(api_event(
                "POST /transactions",
                "POST",
                {"amount": "249.50", "tax": "23.76", "category": "otros", "description": "Tienda de prueba", "date": "2026-11-20", "receiptId": receipt_id},
            ), None)

        self.assertEqual(upload["statusCode"], 200)
        self.assertEqual(saved["statusCode"], 201)
        self.assertEqual(self.table.put_item.call_args.kwargs["Item"]["receiptId"], receipt_id)
        self.assertEqual(str(self.table.put_item.call_args.kwargs["Item"]["tax"]), "23.76")
        check_owner.assert_called_once_with("user-test-1", receipt_id, include_pending=True)
        promote.assert_called_once_with("user-test-1", receipt_id, "expense")

    def test_receipt_routes_require_a_validated_cognito_user(self):
        event = api_event("POST /receipts/upload-url", "POST", {"contentType": "image/jpeg"}, user_id="")
        result = handler_module.handler(event, None)
        self.assertEqual(result["statusCode"], 401)

    def test_income_saves_and_promotes_its_own_document(self):
        receipt_id = str(uuid4())
        with patch.object(
            handler_module,
            "find_attachment",
            return_value=("pending-attachments/user-test-1/id", {}, None),
        ), patch.object(
            handler_module,
            "promote_attachment",
            return_value=("income-documents/user-test-1/id", {}, "income"),
        ) as promote:
            saved = handler_module.handler(api_event(
                "POST /transactions",
                "POST",
                {
                    "type": "income",
                    "amount": "18000.00",
                    "category": "nomina",
                    "date": "2026-11-30",
                    "paymentMethod": "transfer",
                    "receiptId": receipt_id,
                    "receiptFileName": "nomina.pdf",
                },
            ), None)

        self.assertEqual(saved["statusCode"], 201)
        item = self.table.put_item.call_args.kwargs["Item"]
        self.assertEqual(item["type"], "income")
        self.assertEqual(item["receiptType"], "income")
        self.assertEqual(item["receiptFileName"], "nomina.pdf")
        promote.assert_called_once_with("user-test-1", receipt_id, "income")

    def test_failed_attachment_promotion_rolls_back_new_transaction(self):
        receipt_id = str(uuid4())
        with self.assertLogs(handler_module.logger, level="ERROR"), patch.object(
            handler_module,
            "find_attachment",
            return_value=("pending-attachments/user-test-1/id", {}, None),
        ), patch.object(
            handler_module,
            "promote_attachment",
            side_effect=RuntimeError("copy failed"),
        ):
            saved = handler_module.handler(api_event(
                "POST /transactions",
                "POST",
                {
                    "amount": "500.00",
                    "category": "comida",
                    "receiptId": receipt_id,
                },
            ), None)

        self.assertEqual(saved["statusCode"], 500)
        self.table.delete_item.assert_called_once()

    def test_cannot_reuse_an_already_attached_file(self):
        receipt_id = str(uuid4())
        with patch.object(
            handler_module,
            "find_attachment",
            return_value=(f"receipts/user-test-1/{receipt_id}", {}, "expense"),
        ):
            saved = handler_module.handler(api_event(
                "POST /transactions",
                "POST",
                {"amount": "500.00", "category": "comida", "receiptId": receipt_id},
            ), None)

        self.assertEqual(saved["statusCode"], 409)
        self.table.put_item.assert_not_called()


class TelegramLinkTests(unittest.TestCase):
    def test_link_code_is_consumed_atomically_with_telegram_link(self):
        code = "A" * 32
        telegram_module.table = MagicMock()
        telegram_module.table.get_item.side_effect = [
            {"Item": {"userId": "cognito-user-1", "expiresAt": 4_000_000_000}},
            {},
            {},
        ]
        telegram_module.dynamodb = MagicMock()
        telegram_module.dynamodb.meta.client.transact_write_items.return_value = {}

        with patch.object(telegram_module, "_private_message", return_value=True):
            telegram_module._link_telegram_account("chat-1", "telegram-user-1", code, "test-token")

        transaction = telegram_module.dynamodb.meta.client.transact_write_items.call_args.kwargs["TransactItems"]
        self.assertEqual(len(transaction), 3)
        self.assertIn("ConditionExpression", transaction[0]["Delete"])
        self.assertEqual(transaction[1]["Put"]["Item"]["userId"], {"S": "cognito-user-1"})
        self.assertEqual(transaction[2]["Put"]["Item"]["pk"], {"S": "USER#cognito-user-1"})
        self.assertNotIn(code, transaction[0]["Delete"]["Key"]["pk"]["S"])


if __name__ == "__main__":
    unittest.main()
