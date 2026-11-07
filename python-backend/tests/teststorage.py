from contextlib import contextmanager
from uuid import uuid4

import settings
from services.storage.s3 import client


@contextmanager
def test_bucket():
    # Throwaway bucket so tests never touch real files; settings.S3_BUCKET points at it inside the block
    # Needs MinIO running (docker compose --env-file .env up -d minio)
    real = settings.S3_BUCKET
    settings.S3_BUCKET = f"rin-test-{uuid4().hex[:8]}"
    client().make_bucket(settings.S3_BUCKET)
    try:
        yield
    finally:
        for item in client().list_objects(settings.S3_BUCKET, recursive=True):
            client().remove_object(settings.S3_BUCKET, item.object_name or "")
        client().remove_bucket(settings.S3_BUCKET)
        settings.S3_BUCKET = real


def object_names() -> list[str]:
    return sorted(item.object_name or "" for item in client().list_objects(settings.S3_BUCKET, recursive=True))
