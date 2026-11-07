import os
from pathlib import Path

# Shared paths and limits: one place, so no module keeps its own copy
MODEL_DIR = Path("models")
ALLOWED_SUFFIXES = {".aac", ".m4a", ".mp3", ".ogg", ".opus", ".wav"}
# Vosk model folder inside MODEL_DIR. Small English: fast and light, weaker on jargon. Bigger models are more accurate but need GBs of RAM per worker.
VOSK_MODEL = os.environ.get("VOSK_MODEL", "vosk-model-small-en-us-0.15")
# Per-segment cap: the client uploads 5-10 min AAC segments (~5-10 MB each). MinIO enforces it through the upload policy.
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
# A 3 hour lecture in 5 minute segments is 36, so this is generous but bounded
MAX_SEGMENTS = 500

# Shortcut: no auth yet, so every transcript belongs to this student (seeded by migration a1f3c9d2e7b4). Replace with the session's student when auth lands.
DEV_STUDENT_ID = "00000000-0000-0000-0000-000000000001"

# --- STORAGE (MinIO, S3-compatible) ---
# S3_ENDPOINT is how this process reaches MinIO (minio:9000 inside Compose, localhost:9000 on the host).
# S3_PUBLIC_ENDPOINT is the address clients use, so presigned URLs are signed for it (the laptop's LAN IP for a phone).
S3_ENDPOINT = os.environ.get("S3_ENDPOINT", "")
S3_PUBLIC_ENDPOINT = os.environ.get("S3_PUBLIC_ENDPOINT", "")
S3_ACCESS_KEY = os.environ.get("S3_ACCESS_KEY", "")
S3_SECRET_KEY = os.environ.get("S3_SECRET_KEY", "")
S3_BUCKET = os.environ.get("S3_BUCKET", "rin")
S3_SECURE = os.environ.get("S3_SECURE", "false") == "true"  # https to MinIO; off on the LAN
UPLOAD_URL_MINUTES = 30  # a 50 MB segment on slow campus Wi-Fi fits in this
DOWNLOAD_URL_MINUTES = 60
ABANDONED_UPLOAD_HOURS = 24  # a segment registered but never uploaded is cleaned up after this
