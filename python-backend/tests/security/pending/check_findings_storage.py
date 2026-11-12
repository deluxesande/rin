import unittest

import httpx

import settings
from services.storage.s3 import client as storage
from tests.security.edge_support import EdgeCase


class StorageFindings(EdgeCase):
    def test_s06_replay_after_confirmation(self):
        response = self.client.post("/papers", json={"unit_id": self.unit, "year": 2025, "filename": "exam.pdf"})
        self.assertEqual(response.status_code, 201)
        job = response.json()
        form = job["upload"]["fields"]
        scheme = "https" if settings.S3_SECURE else "http"
        url = f"{scheme}://{settings.S3_ENDPOINT}/{settings.S3_BUCKET}"
        original, replacement = b"%PDF-1.7\noriginal", b"%PDF-1.7\nreplacement"
        # POST policies are not host-bound; use the host-accessible storage endpoint.
        with httpx.Client(timeout=15, trust_env=False) as client:
            first = client.post(url, data=form, files={"file": ("exam.pdf", original, "application/pdf")})
            self.assertIn(first.status_code, (200, 201, 204), "Control: signed POST must upload original bytes")
            self.assertEqual(self.client.post(f"/jobs/{job['job_id']}/uploaded").status_code, 200)
            replay = client.post(url, data=form, files={"file": ("exam.pdf", replacement, "application/pdf")})
        obj = storage().get_object(settings.S3_BUCKET, form["key"])
        try:
            stored = obj.read()
        finally:
            obj.close()
            obj.release_conn()
        self.assertEqual(stored, original, f"S-06: accepted bytes overwritten by replayed form (HTTP {replay.status_code})")


if __name__ == "__main__":
    unittest.main(verbosity=2)
