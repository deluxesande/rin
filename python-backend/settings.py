import os
from pathlib import Path

# Shared paths and limits: one place, so no module keeps its own copy
UPLOAD_DIR = Path("uploads")
PROCESSED_DIR = Path("processed")
MODEL_DIR = Path("models")
ALLOWED_SUFFIXES = {".aac", ".m4a", ".mp3", ".ogg", ".opus", ".wav"}
# Vosk model folder inside MODEL_DIR. Small English: fast and light, weaker on jargon. Bigger models are more accurate but need GBs of RAM per worker.
VOSK_MODEL = os.environ.get("VOSK_MODEL", "vosk-model-small-en-us-0.15")
# Per-segment cap: the client uploads 5-10 min AAC segments (~5-10 MB each)
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
# A 3 hour lecture in 5 minute segments is 36, so this is generous but bounded
MAX_SEGMENTS = 500
