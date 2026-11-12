import unittest
from unittest.mock import patch
from urllib.parse import quote

from tests.security.edge_support import EdgeCase


class Inputs(EdgeCase):
    def test_malformed_and_huge_ids(self):
        for value in ("invalid", "x" * 10000, "讲义", "\x00"):
            for path in ("/jobs/{}", "/transcripts/{}", "/topics/{}", "/transcripts/{}/notes"):
                with self.subTest(value_length=len(value), path=path):
                    response = self.client.get(path.format(quote(value, safe="")))
                    self.assertIn(response.status_code, (400, 404, 422), "Malformed id must fail with a client error")

    def test_malformed_bodies(self):
        for path in ("/units", "/papers", "/transcripts", "/ask"):
            for body in ("{", "[]", "null", '{"unexpected":true}'):
                with self.subTest(path=path, body=body):
                    response = self.client.post(path, content=body, headers={"Content-Type": "application/json"})
                    self.assertEqual(response.status_code, 422)

    def test_huge_bodies(self):
        for path, body in (("/units", {"id": "x" * 1000000, "name": "Huge"}),
                           ("/transcripts", {"unit_id": "x" * 1000000}),
                           ("/papers", {"unit_id": self.unit, "year": 2025, "filename": "x" * 1000000}),
                           ("/ask", {"question": "x" * 1000000})):
            with self.subTest(path=path):
                self.assertIn(self.client.post(path, json=body).status_code, (400, 404, 413, 422))

    def test_unicode(self):
        response = self.client.post("/units", json={"id": "数学-Δ", "name": "讲义 📚 café"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["name"], "讲义 📚 café")

    def test_nul_in_unit(self):
        for body in ({"id": "bad\x00code", "name": "Title"}, {"id": "NULNAME", "name": "bad\x00name"}):
            with self.subTest(field="id" if "\x00" in body["id"] else "name"):
                response = self.client.post("/units", json=body)
                self.assertIn(response.status_code, (400, 422), f"NUL unit input must be rejected, got {response.status_code}")

    def test_nul_in_transcript_unit(self):
        response = self.client.post("/transcripts", json={"unit_id": "bad\x00unit"})
        self.assertIn(response.status_code, (400, 404, 422), f"NUL unit lookup must not produce {response.status_code}")

    def test_nul_rejected_before_resource_work(self):
        cases = (
            ("POST", "/units", "api.units.add", {"id": "bad\x00code", "name": "Title"}),
            ("POST", "/units", "api.units.add", {"id": "NULNAME", "name": "bad\x00name"}),
            ("POST", "/transcripts", "api.transcripts.add", {"unit_id": "bad\x00unit"}),
            ("POST", "/papers", "api.papers.add", {"unit_id": "bad\x00unit", "year": 2025, "filename": "exam.pdf"}),
            ("GET", "/papers", "api.papers.get", {"unit_id": "bad\x00unit"}),
            ("GET", "/topics", "api.topics.get", {"unit_id": "bad\x00unit"}),
            ("POST", "/ask", "api.ask.add", {"unit_id": "bad\x00unit", "question": "Trees?"}),
        )
        for method, path, module, values in cases:
            with self.subTest(method=method, path=path, values=values), patch(f"{module}.run_in_threadpool") as work:
                response = (self.client.get(path, params=values) if method == "GET"
                            else self.client.post(path, json=values))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {"error": "Unit codes and names must not contain NUL characters"})
                work.assert_not_called()

    def test_seq_bounds(self):
        transcript = self.transcript()
        for seq in (-1, -(10 ** 100), 10 ** 100):
            with self.subTest(seq=seq):
                response = self.client.post(f"/transcripts/{transcript}/segments", json={"seq": seq, "filename": "x.wav"})
                self.assertIn(response.status_code, (400, 422))

    def test_year_bounds(self):
        for year in (-1, -(10 ** 100), 10 ** 100):
            with self.subTest(year=year):
                response = self.client.post("/papers", json={"unit_id": self.unit, "year": year, "filename": "x.pdf"})
                self.assertIn(response.status_code, (400, 422))

    def test_nul_pdf_filename(self):
        response = self.client.post("/papers", json={"unit_id": self.unit, "year": 2025, "filename": "x\x00.pdf"})
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
