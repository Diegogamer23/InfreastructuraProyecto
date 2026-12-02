import os
import uuid

import boto3
from botocore.exceptions import ClientError

BUCKET_NAME = os.environ.get("RECEIPTS_BUCKET_NAME", "")
MAX_RECEIPT_BYTES = 10 * 1024 * 1024
PRESIGNED_URL_SECONDS = 300
ALLOWED_CONTENT_TYPES = {
    "image/jpeg",
    "image/png",
    "application/pdf",
}

s3 = boto3.client("s3")


class ReceiptServiceError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code


def normalize_receipt_id(value):
    try:
        return str(uuid.UUID(value))
    except (TypeError, ValueError, AttributeError):
        raise ReceiptServiceError(400, "El identificador del ticket no es válido.")


def receipt_key(user_id, receipt_id):
    return f"receipts/{user_id}/{normalize_receipt_id(receipt_id)}"


def require_bucket():
    if not BUCKET_NAME:
        raise RuntimeError("Falta configurar RECEIPTS_BUCKET_NAME.")


def create_upload(user_id, payload):
    require_bucket()
    content_type = str(payload.get("contentType", "")).strip().lower()
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise ReceiptServiceError(
            400,
            "Elige una imagen JPG o PNG, o un PDF de una página.",
        )

    receipt_id = str(uuid.uuid4())
    key = receipt_key(user_id, receipt_id)
    upload = s3.generate_presigned_post(
        Bucket=BUCKET_NAME,
        Key=key,
        Fields={"Content-Type": content_type},
        Conditions=[
            {"Content-Type": content_type},
            ["content-length-range", 1, MAX_RECEIPT_BYTES],
        ],
        ExpiresIn=PRESIGNED_URL_SECONDS,
    )
    return {
        "receiptId": receipt_id,
        "uploadUrl": upload["url"],
        "fields": upload["fields"],
        "expiresInSeconds": PRESIGNED_URL_SECONDS,
    }


def head_receipt(user_id, receipt_id):
    require_bucket()
    key = receipt_key(user_id, receipt_id)
    try:
        metadata = s3.head_object(Bucket=BUCKET_NAME, Key=key)
    except ClientError as error:
        error_code = error.response.get("Error", {}).get("Code", "")
        status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if error_code in ("403", "404", "AccessDenied", "NoSuchKey", "NotFound") or status in (403, 404):
            raise ReceiptServiceError(404, "No encontré ese ticket. Súbelo otra vez.")
        raise

    if metadata.get("ContentLength", 0) < 1 or metadata.get("ContentLength", 0) > MAX_RECEIPT_BYTES:
        raise ReceiptServiceError(400, "El archivo debe pesar 10 MB o menos.")
    if metadata.get("ContentType", "").lower() not in ALLOWED_CONTENT_TYPES:
        raise ReceiptServiceError(400, "El formato del ticket no es compatible.")
    return key, metadata


def ensure_receipt_exists(user_id, receipt_id):
    head_receipt(user_id, receipt_id)


def get_receipt_url(user_id, receipt_id):
    key, _ = head_receipt(user_id, receipt_id)
    url = s3.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": BUCKET_NAME,
            "Key": key,
            "ResponseContentDisposition": "inline",
        },
        ExpiresIn=PRESIGNED_URL_SECONDS,
    )
    return {"url": url, "expiresInSeconds": PRESIGNED_URL_SECONDS}
