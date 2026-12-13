import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier

import httpx

import settings
from services.jobs.update import claim_job, finish_audio_job
from tests.security.edge_support import EdgeCase


class SegmentedDelivery(EdgeCase):
    def register(self, lecture: str, seq: int):
        return self.client.post(f"/transcripts/{lecture}/segments", json={"seq": seq, "filename": "segment.wav"})

    def accept(self, job: dict, seq: int, lecture: str):
        upload = job["upload"]
        response = httpx.post(upload["url"], data=upload["fields"], files={"file": ("segment.wav", BytesIO(b"test"), "audio/wav")})
        self.assertIn(response.status_code, {200, 201, 204})
        path = f"/jobs/{job['job_id']}/uploaded"
        self.assertEqual(self.client.post(path).json(), {"status": "queued"})
        self.assertEqual(self.client.post(path).json(), {"status": "queued"})
        claimed = claim_job()
        assert claimed is not None
        self.assertEqual(claimed["id"], job["job_id"])
        finish_audio_job(claimed["id"], lecture, seq, 1000, [{"idx": 0, "duration_ms": 900,
            "size_bytes": 4, "start_ms": 100, "transcript": f"Segment {seq}."}])

    def test_offline_tail_and_out_of_order_retries(self):
        lecture = self.transcript()
        finish = f"/transcripts/{lecture}/finish"
        notes = f"/transcripts/{lecture}/notes"
        first = self.register(lecture, 0)
        self.assertEqual(first.status_code, 200, first.text)
        self.accept(first.json(), 0, lecture)

        # The device knows the final count even though it hasn't registered both remaining segments.
        result = self.client.post(finish, json={"expected_segments": 3})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["status"], "none")
        self.assertEqual(self.client.post(finish, json={"expected_segments": 1}).status_code, 409)
        self.assertEqual(self.register(lecture, 3).status_code, 409)
        self.assertEqual(self.register(lecture, 0).json()["job_id"], first.json()["job_id"])

        # Replay the durable queue after reconnect, delivering the last segment first.
        last = self.register(lecture, 2)
        self.assertEqual(last.status_code, 200, last.text)
        self.assertEqual(self.register(lecture, 2).json()["job_id"], last.json()["job_id"])
        self.accept(last.json(), 2, lecture)
        self.assertEqual(self.client.get(notes).json()["status"], "none")
        middle = self.register(lecture, 1)
        self.assertEqual(middle.status_code, 200, middle.text)
        self.accept(middle.json(), 1, lecture)
        self.assertEqual(self.client.get(notes).json()["status"], "queued")
        self.assertEqual(self.client.post(finish, json={"expected_segments": 3}).json()["status"], "queued")
        self.assertEqual(self.client.get(f"/transcripts/{lecture}").json()["full_text"], "Segment 0. Segment 1. Segment 2.")

    def test_finish_and_out_of_range_registration_serialize(self):
        for _ in range(4):
            lecture = self.transcript()
            barrier = Barrier(2)

            def finish():
                barrier.wait(timeout=5)
                return self.client.post(f"/transcripts/{lecture}/finish", json={"expected_segments": 1})

            def register():
                barrier.wait(timeout=5)
                return self.register(lecture, 1)

            with ThreadPoolExecutor(max_workers=2) as pool:
                closing, adding = pool.submit(finish), pool.submit(register)
                self.assertEqual(sorted([closing.result().status_code, adding.result().status_code]), [200, 409])

    def test_invalid_counts_do_not_close_the_lecture(self):
        lecture = self.transcript()
        path = f"/transcripts/{lecture}/finish"
        self.assertEqual(self.register(lecture, 1).status_code, 200)
        for count in (-1, settings.MAX_SEGMENTS + 1, "2", True):
            self.assertEqual(self.client.post(path, json={"expected_segments": count}).status_code, 422)
        self.assertEqual(self.client.post(path, json={"expected_segments": 1}).status_code, 409)
        self.assertEqual(self.register(lecture, 2).status_code, 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
