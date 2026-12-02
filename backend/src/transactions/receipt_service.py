import os
import re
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
PREFIX_BY_TYPE = {
    "expense": "receipts",
    "income": "income-documents",
}
PENDING_PREFIX = "pending-attachments"

s3 = boto3.client("s3")


class ReceiptServiceError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code


def normalize_receipt_id(value):
    try:
        return str(uuid.UUID(value))
    except (TypeError, ValueError, AttributeError):
        raise ReceiptServiceError(400, "El identificador del comprobante no es válido.")


def normalize_document_type(value):
    document_type = str(value or "expense").strip().lower()
    if document_type not in PREFIX_BY_TYPE:
        raise ReceiptServiceError(400, "El tipo de comprobante debe ser expense o income.")
    return document_type


def sanitize_file_name(value):
    name = str(value or "comprobante").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f\";]+", "_", name)
    name = re.sub(r"[^A-Za-z0-9._ -]+", "_", name).strip(" .")
    return name[:120] or "comprobante"


def receipt_key(user_id, receipt_id, document_type="expense"):
    prefix = PREFIX_BY_TYPE[normalize_document_type(document_type)]
    return f"{prefix}/{user_id}/{normalize_receipt_id(receipt_id)}"


def pending_attachment_key(user_id, receipt_id):
    return f"{PENDING_PREFIX}/{user_id}/{normalize_receipt_id(receipt_id)}"


def require_bucket():
    if not BUCKET_NAME:
        raise RuntimeError("Falta configurar RECEIPTS_BUCKET_NAME.")


def create_upload(user_id, payload):
    require_bucket()
    content_type = str(payload.get("contentType", "")).strip().lower()
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise ReceiptServiceError(
            400,
            "Elige una imagen JPG o PNG, o un PDF.",
        )

    document_type = normalize_document_type(payload.get("type", "expense"))
    file_name = sanitize_file_name(payload.get("fileName"))
    content_disposition = f'attachment; filename="{file_name}"'
    receipt_id = str(uuid.uuid4())
    key = pending_attachment_key(user_id, receipt_id)
    upload = s3.generate_presigned_post(
        Bucket=BUCKET_NAME,
        Key=key,
        Fields={
            "Content-Type": content_type,
            "Content-Disposition": content_disposition,
        },
        Conditions=[
            {"Content-Type": content_type},
            {"Content-Disposition": content_disposition},
            ["content-length-range", 1, MAX_RECEIPT_BYTES],
        ],
        ExpiresIn=PRESIGNED_URL_SECONDS,
    )
    return {
        "receiptId": receipt_id,
        "fileName": file_name,
        "type": document_type,
        "uploadUrl": upload["url"],
        "fields": upload["fields"],
        "expiresInSeconds": PRESIGNED_URL_SECONDS,
    }


def _head_key(key):
    try:
        metadata = s3.head_object(Bucket=BUCKET_NAME, Key=key)
    except ClientError as error:
        error_code = error.response.get("Error", {}).get("Code", "")
        status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if error_code in ("403", "404", "AccessDenied", "NoSuchKey", "NotFound") or status in (403, 404):
            return None
        raise

    if metadata.get("ContentLength", 0) < 1 or metadata.get("ContentLength", 0) > MAX_RECEIPT_BYTES:
        raise ReceiptServiceError(400, "El archivo debe pesar 10 MB o menos.")
    if metadata.get("ContentType", "").lower() not in ALLOWED_CONTENT_TYPES:
        raise ReceiptServiceError(400, "El formato del comprobante no es compatible.")
    return metadata


def find_attachment(user_id, receipt_id, document_type=None, include_pending=False):
    require_bucket()
    normalized_id = normalize_receipt_id(receipt_id)
    types = [normalize_document_type(document_type)] if document_type else ["expense", "income"]
    for candidate_type in types:
        key = receipt_key(user_id, normalized_id, candidate_type)
        metadata = _head_key(key)
        if metadata:
            return key, metadata, candidate_type

    if include_pending:
        key = pending_attachment_key(user_id, normalized_id)
        metadata = _head_key(key)
        if metadata:
            return key, metadata, None

    raise ReceiptServiceError(404, "No encontré ese comprobante. Súbelo otra vez.")


def promote_attachment(user_id, receipt_id, document_type):
    normalized_id = normalize_receipt_id(receipt_id)
    document_type = normalize_document_type(document_type)
    try:
        return find_attachment(user_id, normalized_id, document_type)
    except ReceiptServiceError as error:
        if error.status_code != 404:
            raise

    pending_key, metadata, _ = find_attachment(
        user_id,
        normalized_id,
        include_pending=True,
    )
    destination_key = receipt_key(user_id, normalized_id, document_type)
    s3.copy_object(
        Bucket=BUCKET_NAME,
        Key=destination_key,
        CopySource={"Bucket": BUCKET_NAME, "Key": pending_key},
        MetadataDirective="COPY",
        ServerSideEncryption="AES256",
    )
    try:
        s3.delete_object(Bucket=BUCKET_NAME, Key=pending_key)
    except ClientError:
        # Keep the final copy usable; the pending prefix has a 30-day lifecycle.
        pass
    return destination_key, metadata, document_type


def get_receipt_url(user_id, receipt_id, download=False, file_name="", document_type=None):
    key, metadata, _ = find_attachment(user_id, receipt_id, document_type)
    safe_name = sanitize_file_name(file_name)
    disposition_type = "attachment" if download else "inline"
    response_disposition = f'{disposition_type}; filename="{safe_name}"'
    url = s3.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": BUCKET_NAME,
            "Key": key,
            "ResponseContentDisposition": response_disposition,
            "ResponseContentType": metadata.get("ContentType", "application/octet-stream"),
        },
        ExpiresIn=PRESIGNED_URL_SECONDS,
    )
    return {"url": url, "expiresInSeconds": PRESIGNED_URL_SECONDS}


def delete_receipt(user_id, receipt_id, document_type=None):
    normalized_id = normalize_receipt_id(receipt_id)
    keys = [
        receipt_key(user_id, normalized_id, candidate_type)
        for candidate_type in ([normalize_document_type(document_type)] if document_type else ["expense", "income"])
    ]
    keys.append(pending_attachment_key(user_id, normalized_id))
    existing = []
    for key in keys:
        if _head_key(key):
            existing.append(key)
    if not existing:
        raise ReceiptServiceError(404, "No encontré ese comprobante.")
    for key in existing:
        s3.delete_object(Bucket=BUCKET_NAME, Key=key)
