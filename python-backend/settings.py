import os
from pathlib import Path

# Shared paths and limits: one place, so no module keeps its own copy
MODEL_DIR = Path("models")
ALLOWED_SUFFIXES = {".aac", ".m4a", ".mp3", ".ogg", ".opus", ".wav"}
# Vosk model folder inside MODEL_DIR. Small English: fast and light, weaker on jargon. Bigger models are more accurate but need GBs of RAM per worker.
VOSK_MODEL = os.environ.get("VOSK_MODEL", "vosk-model-small-en-us-0.15")
# Per-segment cap: the client uploads 5-10 min AAC segments (~5-10 MB each). MinIO enforces it through the upload policy.
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_SEGMENT_SECONDS = 30 * 60  # Decoded audio cap; normal uploads are 5-10 minutes.
# A 3 hour lecture in 5 minute segments is 36, so this is generous but bounded
MAX_SEGMENTS = 500

PAPER_SUFFIXES = {".pdf"}
MAX_PAPER_QUESTIONS = 500  # checked after Gemini answers: a bound in the schema it sees is rejected
MAX_PAPER_BYTES = 20 * 1024 * 1024  # a scanned 10 page paper is a few MB; Gemini takes inline PDFs up to 20 MB
PAPER_OCR_ENABLED = os.environ.get("PAPER_OCR_ENABLED", "false") == "true"
# Routing: a paper is sent as its text layer only when it is mostly digital (see services/papers/detect.py).
# Rollout step 1 keeps this false: the route is recorded but Gemini still gets the PDF. Turn it on once recorded routes look right.
PAPER_TEXT_ENABLED = os.environ.get("PAPER_TEXT_ENABLED", "false") == "true"
TEXT_PAGE_SHARE = float(os.environ.get("TEXT_PAGE_SHARE", "0.8"))  # share of pages with text
TEXT_MIN_CHARS = int(os.environ.get("TEXT_MIN_CHARS", "200"))  # average characters per page
# A page counts as text above this many characters: scans carry footers, so "any text" is not enough (PR #21).
TEXT_PAGE_MIN_CHARS = int(os.environ.get("TEXT_PAGE_MIN_CHARS", "50"))
TEXT_MAX_PAGES = int(os.environ.get("TEXT_MAX_PAGES", "30"))  # longer papers keep the inline PDF, so the prompt stays bounded

# --- AUTH (Better Auth in auth-service/, this API only verifies its JWTs) ---
# JWKS of the auth service (inside Compose: http://auth:3000/api/auth/jwks). Issuer and audience are its BETTER_AUTH_URL.
AUTH_JWKS_URL = os.environ.get("AUTH_JWKS_URL", "")
AUTH_ISSUER = os.environ.get("AUTH_ISSUER", "")
AUTH_AUDIENCE = os.environ.get("AUTH_AUDIENCE", "")
# Dev only, default off: lets tests and curl send "Authorization: Dev <student uuid>" instead of a JWT
AUTH_ALLOW_INSECURE_DEV = os.environ.get("AUTH_ALLOW_INSECURE_DEV", "false") == "true"

# --- AI (Gemini) ---
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")  # papers and answers: needs reasoning
GEMINI_FAST_MODEL = os.environ.get("GEMINI_FAST_MODEL", "gemini-2.5-flash-lite")  # notes cleanup and tagging: cheap
EMBED_MODEL = os.environ.get("EMBED_MODEL", "gemini-embedding-001")
EMBED_DIM = 768  # changing it needs a migration (vector columns are sized)
GEMINI_TIMEOUT_SECONDS = 120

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

# Shortcut: the seeded dev student (migration a1f3c9d2e7b4) still owns transcripts until the auth leg wires current_student everywhere
DEV_STUDENT_ID = "00000000-0000-0000-0000-000000000001"
