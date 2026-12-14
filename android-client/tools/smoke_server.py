"""Emulator-only contract fixture; never accepts real credentials or binds beyond loopback."""

from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import time

TRANSCRIPT = "00000000-0000-4000-8000-000000000101"
JOB = "00000000-0000-4000-8000-000000000201"
UNIT = "BIO 101"
NOTES = """## How cells use energy

**ATP** powers *active transport*. <u>Remember ATP</u>.

- Cells store usable energy in ATP.
- See [the course reading](https://example.org).

| Molecule | Role |
| --- | --- |
| ATP | Energy transfer |

```text
ATP → ADP + phosphate
```
"""
state = {"created": False, "audio": b"", "confirmed": False, "finished": False, "retry": "--retry-notes" in sys.argv}


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body=None, headers=()):
        self.send_response(status)
        if body is not None:
            self.send_header("Content-Type", "application/json")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if body is not None:
            self.wfile.write(json.dumps(body).encode())

    def do_GET(self):
        if self.path == "/api/auth/token" and self.headers.get("Authorization") == "Bearer fixture-session":
            return self.reply(200, {"token": "fixture-jwt"})
        if self.headers.get("Authorization") != "Bearer fixture-jwt":
            return self.reply(401)
        match self.path:
            case "/me":
                self.reply(200, {"id": "fixture-student", "name": "Rin Demo"})
            case "/units":
                self.reply(200, [{"id": UNIT, "name": "Biology"}, {"id": "CSC 201", "name": "Data Structures"}])
            case path if path.split("?", 1)[0] == "/transcripts":
                status = "failed" if state["retry"] else "done"
                self.reply(200, [{"id": TRANSCRIPT, "status": status, "title": "Cellular energy",
                                  "preview": "Cells store usable energy in ATP."}] if state["finished"] else [])
            case path if path == f"/transcripts/{TRANSCRIPT}":
                self.reply(200, {"full_text": "Cells use the energy stored in ATP.", "segments": [{"status": "done"}]})
            case path if path == f"/transcripts/{TRANSCRIPT}/notes" and state["finished"]:
                if state["retry"]:
                    return self.reply(200, {"status": "failed"})
                self.reply(200, {"status": "done", "title": "Cellular energy", "notes": NOTES})
            case _:
                self.reply(404)

    def do_POST(self):
        payload = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if self.path == "/storage":
            if self.headers.get("Authorization") or not state["created"]:
                return self.reply(403)
            message = BytesParser(policy=policy.default).parsebytes(f"Content-Type: {self.headers['Content-Type']}\r\n\r\n".encode() + payload)
            parts = list(message.iter_parts())
            names = [part.get_param("name", header="Content-Disposition") for part in parts]
            if names != ["key", "policy", "file"]:
                return self.reply(400)
            data = parts[-1].get_payload(decode=True)
            if len(data) < 1000 or data[4:8] != b"ftyp":
                return self.reply(400)
            state["audio"] = data
            Path("/tmp/rin-android-smoke.m4a").write_bytes(data)
            return self.reply(204)
        try:
            data = json.loads(payload)
        except ValueError:
            return self.reply(400)
        if self.path == "/api/auth/sign-in/email":
            if data != {"email": "demo@example.test", "password": "fixture-only"}:
                return self.reply(401)
            return self.reply(200, {}, [("set-auth-token", "fixture-session")])
        if self.headers.get("Authorization") != "Bearer fixture-jwt":
            return self.reply(401)
        match self.path:
            case "/transcripts" if data == {"unit_id": UNIT}:
                state["created"] = True
                self.reply(201, {"id": TRANSCRIPT})
            case path if path == f"/transcripts/{TRANSCRIPT}/segments" and state["created"]:
                if data != {"seq": 0, "filename": "lecture.m4a"}:
                    return self.reply(400)
                form = None if state["confirmed"] else {"url": "http://10.0.2.2:18080/storage", "fields": {"key": "fixture", "policy": "fixture"}}
                self.reply(200, {"job_id": JOB, "upload": form})
            case path if path == f"/jobs/{JOB}/uploaded" and state["audio"]:
                state["confirmed"] = True
                self.reply(200, {"status": "queued"})
            case path if path == f"/transcripts/{TRANSCRIPT}/finish" and state["confirmed"] and data == {"expected_segments": 1}:
                if state["finished"] and state["retry"]:
                    # Let a stale poll observe the failure while the retry is in flight.
                    time.sleep(9)
                    state["retry"] = False
                state["finished"] = True
                self.reply(200, {"status": "none"})
            case _:
                self.reply(400)


if __name__ == "__main__":
    print("Emulator fixture: http://10.0.2.2:18080 for both API and auth", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 18080), Handler).serve_forever()
