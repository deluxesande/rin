from datetime import datetime, timedelta, timezone
from functools import cache
from itertools import chain
from pathlib import Path

from minio import Minio
from minio.datatypes import PostPolicy
from minio.error import S3Error
from minio.deleteobjects import DeleteObject
from urllib3 import PoolManager, Timeout

import settings

# Fixed region so presigning never makes a network call to look it up
REGION = "us-east-1"


def check_config() -> None:
    # Fail at startup, not on the first upload
    missing = [name for name in ("S3_ENDPOINT", "S3_PUBLIC_ENDPOINT", "S3_ACCESS_KEY", "S3_SECRET_KEY")
               if not getattr(settings, name)]  # fmt: skip
    if missing:
        raise RuntimeError(f"Set {', '.join(missing)} in .env")


@cache
def client() -> Minio:
    # How this process reaches MinIO (inside Compose: minio:9000)
    return Minio(settings.S3_ENDPOINT, settings.S3_ACCESS_KEY, settings.S3_SECRET_KEY,
                 secure=settings.S3_SECURE, region=REGION)  # fmt: skip


@cache
def public_client() -> Minio:
    # Signs URLs for the address clients use (a phone can't resolve "minio"); only used for presigning
    return Minio(settings.S3_PUBLIC_ENDPOINT, settings.S3_ACCESS_KEY, settings.S3_SECRET_KEY,
                 secure=settings.S3_SECURE, region=REGION)  # fmt: skip


def ensure_bucket() -> None:
    # Setup step (python -m services.storage), never at import or request time
    if not client().bucket_exists(settings.S3_BUCKET):
        client().make_bucket(settings.S3_BUCKET)


def presign_upload(key: str, max_bytes: int = settings.MAX_UPLOAD_BYTES) -> dict:
    # A browser-style POST upload: MinIO itself refuses a file over MAX_UPLOAD_BYTES or under 1 byte
    policy = PostPolicy(settings.S3_BUCKET, datetime.now(timezone.utc) + timedelta(minutes=settings.UPLOAD_URL_MINUTES))
    policy.add_equals_condition("key", key)
    policy.add_content_length_range_condition(1, max_bytes)
    fields = public_client().presigned_post_policy(policy)
    scheme = "https" if settings.S3_SECURE else "http"
    # The client sends these fields first, then the file as the last field named "file"
    return {"url": f"{scheme}://{settings.S3_PUBLIC_ENDPOINT}/{settings.S3_BUCKET}", "fields": {"key": key, **fields}}


def presign_download(key: str) -> str:
    return public_client().presigned_get_object(
        settings.S3_BUCKET, key, expires=timedelta(minutes=settings.DOWNLOAD_URL_MINUTES)
    )


def get_size(key: str) -> int | None:
    # None means the object isn't there (the client never finished its upload)
    try:
        return client().stat_object(settings.S3_BUCKET, key).size
    except S3Error as error:
        if error.code in ("NoSuchKey", "NoSuchObject"):
            return None
        raise


def download(key: str, dest: Path) -> None:
    client().fget_object(settings.S3_BUCKET, key, str(dest))


@cache
def preview_client() -> Minio:
    return Minio(settings.S3_ENDPOINT, settings.S3_ACCESS_KEY, settings.S3_SECRET_KEY,
                 secure=settings.S3_SECURE, region=REGION,
                 http_client=PoolManager(timeout=Timeout(connect=3, read=8), retries=False))


def download_preview_source(key: str, dest: Path, max_bytes: int) -> bool:
    try:
        source = preview_client().get_object(settings.S3_BUCKET, key, length=max_bytes + 1)
    except S3Error as error:
        if error.code in ("NoSuchKey", "NoSuchObject", "InvalidRange"):
            return False
        raise
    try:
        data = source.read(max_bytes + 1)
    finally:
        source.close()
        source.release_conn()
    if len(data) > max_bytes or not data.startswith(b"%PDF-"):
        return False
    dest.write_bytes(data)
    return True


def upload(src: Path, key: str, content_type: str) -> None:
    client().fput_object(settings.S3_BUCKET, key, str(src), content_type=content_type)


def delete(key: str) -> None:
    # Deleting a missing object is not an error in S3
    client().remove_object(settings.S3_BUCKET, key)


def delete_transcript_objects(prefix: str, upload_keys: list[str]) -> None:
    storage = client()
    chunks = (item.object_name for item in storage.list_objects(settings.S3_BUCKET, prefix=prefix, recursive=True))
    objects = (DeleteObject(key) for key in chain(upload_keys, chunks) if key)
    errors = list(storage.remove_objects(settings.S3_BUCKET, objects))
    if errors:
        raise RuntimeError(f"Transcript storage cleanup could not delete {len(errors)} objects")


def folder_url(prefix: str) -> str:
    return f"s3://{settings.S3_BUCKET}/{prefix}"
