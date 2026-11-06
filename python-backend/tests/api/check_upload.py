import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

import main
import settings
from tests.testdb import test_db

settings.UPLOAD_DIR = Path(tempfile.mkdtemp()) / "uploads"
settings.MAX_UPLOAD_BYTES = 1024

with test_db(), TestClient(main.app) as client:  # the with-block runs startup (uploads/ and the jobs table)
    ok = client.post("/upload", files={"file": ("../evil.m4a", b"x" * 1000)})
    assert ok.status_code == 200
    saved = list(settings.UPLOAD_DIR.iterdir())
    assert len(saved) == 1 and saved[0].suffix == ".m4a"  # traversal name ignored

    status = client.get(f"/jobs/{ok.json()['id']}")
    assert status.json() == {"status": "queued", "chunks": 0}
    assert client.get("/jobs/nope").status_code == 404

    big = client.post("/upload", files={"file": ("a.m4a", b"x" * 2000)})
    assert big.status_code == 413

    bad = client.post("/upload", files={"file": ("a.exe", b"x")})
    assert bad.status_code == 400

    assert len(list(settings.UPLOAD_DIR.iterdir())) == 1  # only the valid file was saved
print("ok")
