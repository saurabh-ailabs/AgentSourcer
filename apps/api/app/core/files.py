"""Uploaded files (core.files) and object storage (S3 API: R2 in production, SeaweedFS locally).

The browser uploads straight to storage with a signed URL; the API never streams file bytes
in. Object keys start with tenants/<tenant_id>/ (CLAUDE.md). Functions that take a Session run
in the caller's tenant transaction.
"""

import hashlib
from dataclasses import dataclass
from functools import cache
from typing import Literal
from uuid import UUID

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from mypy_boto3_s3 import S3Client
from sqlalchemy import text
from sqlalchemy.orm import Session
from uuid_utils.compat import uuid7

from app.core.config import settings

Purpose = Literal["resume", "jd", "import", "export", "logo", "attachment", "report"]
URL_TTL = 900  # seconds a signed upload or download link stays valid

RESUME_TYPES = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "image/jpeg": "image",
    "image/png": "image",
    "image/webp": "image",
}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# Browsers label .csv files differently (Windows often says vnd.ms-excel); the content decides.
IMPORT_TYPES = {XLSX, "text/csv", "application/vnd.ms-excel", "text/plain"}
MAX_BYTES: dict[str, int] = {"resume": 10 * 1024 * 1024, "import": 25 * 1024 * 1024}  # Arch §10


class UploadMissing(Exception):
    """The object isn't in storage, or its size differs from what the browser declared."""


@dataclass
class StoredFile:
    id: UUID
    filename: str
    mime_type: str
    size_bytes: int
    sha256: bytes
    storage_key: str
    uploaded: bool


@cache
def _s3() -> S3Client:
    return boto3.client(
        "s3", endpoint_url=settings.s3_endpoint, region_name=settings.s3_region,
        aws_access_key_id=settings.s3_access_key, aws_secret_access_key=settings.s3_secret_key,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def ensure_bucket() -> None:
    """Local and test setup; the production R2 bucket gets the same CORS rule once, by hand."""
    try:
        _s3().head_bucket(Bucket=settings.s3_bucket)
    except ClientError:
        _s3().create_bucket(Bucket=settings.s3_bucket)
    # Browsers may upload and download only from the web app's origin.
    _s3().put_bucket_cors(Bucket=settings.s3_bucket, CORSConfiguration={"CORSRules": [{
        "AllowedOrigins": [settings.web_url], "AllowedMethods": ["PUT", "GET"],
        "AllowedHeaders": ["content-type"], "MaxAgeSeconds": 3600}]})


def create(s: Session, tenant_id: UUID, user_id: UUID, filename: str, mime_type: str,
           size_bytes: int, sha256: bytes, purpose: Purpose) -> tuple[UUID, str]:
    """Record a file the browser is about to upload; returns its id and a signed PUT URL."""
    file_id = uuid7()
    key = f"tenants/{tenant_id}/files/{file_id}"
    s.execute(text("""
        INSERT INTO core.files (id, tenant_id, storage_key, filename, mime_type, size_bytes,
          sha256, purpose, uploaded_by)
        VALUES (:id, :t, :k, :fn, :m, :sz, :h, :p, :u)"""),
        {"id": file_id, "t": tenant_id, "k": key, "fn": filename, "m": mime_type,
         "sz": size_bytes, "h": sha256, "p": purpose, "u": user_id})
    url = _s3().generate_presigned_url(
        "put_object", ExpiresIn=URL_TTL,
        Params={"Bucket": settings.s3_bucket, "Key": key, "ContentType": mime_type})
    return file_id, url


def put(s: Session, tenant_id: UUID, user_id: UUID | None, filename: str, mime_type: str,
        data: bytes, purpose: Purpose) -> UUID:
    """Store a file the server made or received (an export, an applicant's resume)."""
    file_id = uuid7()
    key = f"tenants/{tenant_id}/files/{file_id}"
    _s3().put_object(Bucket=settings.s3_bucket, Key=key, Body=data, ContentType=mime_type)
    s.execute(text("""
        INSERT INTO core.files (id, tenant_id, storage_key, filename, mime_type, size_bytes,
          sha256, purpose, uploaded_by, uploaded_at)
        VALUES (:id, :t, :k, :fn, :m, :sz, :h, :p, :u, now())"""),
        {"id": file_id, "t": tenant_id, "k": key, "fn": filename, "m": mime_type,
         "sz": len(data), "h": hashlib.sha256(data).digest(), "p": purpose, "u": user_id})
    return file_id


def get(s: Session, file_id: UUID) -> StoredFile | None:
    row = s.execute(text("""
        SELECT id, filename, mime_type, size_bytes, sha256, storage_key,
          uploaded_at IS NOT NULL AS uploaded
        FROM core.files WHERE id = :id"""), {"id": file_id}).mappings().first()
    return StoredFile(**row) if row else None


def confirm(s: Session, f: StoredFile) -> None:
    """Mark the upload done once storage holds an object of the declared size."""
    try:
        head = _s3().head_object(Bucket=settings.s3_bucket, Key=f.storage_key)
    except ClientError as e:
        raise UploadMissing from e
    if head["ContentLength"] != f.size_bytes:
        raise UploadMissing
    s.execute(text("UPDATE core.files SET uploaded_at = now() WHERE id = :id"), {"id": f.id})


def read(f: StoredFile) -> bytes:
    return _s3().get_object(Bucket=settings.s3_bucket, Key=f.storage_key)["Body"].read()


def download_url(f: StoredFile, inline: bool = False) -> str:
    """inline: the browser shows it (a PDF opens in a tab) instead of saving it."""
    # shortcut: local SeaweedFS ignores the filename override (saves under the id); R2 honours it.
    name = f.filename.replace('"', "")
    return _s3().generate_presigned_url(
        "get_object", ExpiresIn=URL_TTL,
        Params={"Bucket": settings.s3_bucket, "Key": f.storage_key,
                "ResponseContentDisposition":
                    f'{"inline" if inline else "attachment"}; filename="{name}"'})


def delete(s: Session, file_ids: list[UUID]) -> None:
    """Remove the rows, then the objects (a privacy delete). Callers drop the rows that
    point at these files first."""
    keys = list(s.execute(text("DELETE FROM core.files WHERE id = ANY(:ids) RETURNING storage_key"),
                          {"ids": file_ids}).scalars())
    for key in keys:
        _s3().delete_object(Bucket=settings.s3_bucket, Key=key)
