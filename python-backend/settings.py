from pathlib import Path

# Shared paths and limits: one place, so no module keeps its own copy
UPLOAD_DIR = Path("uploads")
PROCESSED_DIR = Path("processed")
MODEL_DIR = Path("models")
ALLOWED_SUFFIXES = {".aac", ".m4a", ".mp3", ".ogg", ".opus", ".wav"}
# Per-segment cap: the client uploads 5-10 min AAC segments (~5-10 MB each)
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
# A 3 hour lecture in 5 minute segments is 36, so this is generous but bounded
MAX_SEGMENTS = 500
