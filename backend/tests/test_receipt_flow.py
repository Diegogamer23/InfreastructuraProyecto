import importlib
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

import receipt_service

handler_module = importlib.import_module("handler")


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
        self.assertTrue(args["Key"].startswith("receipts/user-42/"))
        self.assertIn(["content-length-range", 1, 10 * 1024 * 1024], args["Conditions"])

    def test_read_url_checks_receipt_under_authenticated_user_prefix(self):
        receipt_id = str(uuid4())
        with patch.object(receipt_service, "head_receipt", return_value=("receipts/user-42/id", {})) as head, patch.object(
            receipt_service.s3, "generate_presigned_url", return_value="https://s3.example/read"
        ) as sign_url:
            result = receipt_service.get_receipt_url("user-42", receipt_id)

        self.assertEqual(result["url"], "https://s3.example/read")
        self.assertEqual(result["expiresInSeconds"], 300)
        head.assert_called_once_with("user-42", receipt_id)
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

    def test_rejects_unsupported_upload_type(self):
        with self.assertRaises(receipt_service.ReceiptServiceError) as error:
            receipt_service.create_upload("user-42", {"contentType": "text/plain"})
        self.assertEqual(error.exception.status_code, 400)


class ReceiptApiFlowTests(unittest.TestCase):
    def setUp(self):
        self.table = MagicMock()
        self.table.put_item.return_value = {}
        self.original_table = handler_module.table
        handler_module.table = self.table

    def tearDown(self):
        handler_module.table = self.original_table

    def test_upload_and_save_receipt_on_expense(self):
        receipt_id = str(uuid4())
        with patch.object(handler_module, "create_upload", return_value={"receiptId": receipt_id, "uploadUrl": "https://s3.example/upload"}), patch.object(
            handler_module, "ensure_receipt_exists"
        ) as check_owner:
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
        check_owner.assert_called_once_with("user-test-1", receipt_id)

    def test_receipt_routes_require_a_validated_cognito_user(self):
        event = api_event("POST /receipts/upload-url", "POST", {"contentType": "image/jpeg"}, user_id="")
        result = handler_module.handler(event, None)
        self.assertEqual(result["statusCode"], 401)


if __name__ == "__main__":
    unittest.main()
