import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


class DeployFindings(unittest.TestCase):
    # S-09 (conditional): fails by design on the LAN dev topology; becomes a real gate once a deploy target exists
    def test_s09_direct_lan_transport(self):
        compose = (ROOT / "compose.yaml").read_text()
        auth = (ROOT / "auth-service/index.ts").read_text()
        exposed = re.findall(r'^\s*- "((?:3000|8000|9000):(?:3000|8000|9000))"', compose, re.MULTILINE)
        api_plaintext = "fastapi dev main.py --host 0.0.0.0 --port 8000" in compose and "--ssl-certfile" not in compose
        auth_plaintext = "hostname: \"0.0.0.0\"" in auth and "tls:" not in auth
        self.assertFalse(bool(exposed) and (api_plaintext or auth_plaintext),
                         "S-09: checked-in LAN topology publishes plaintext auth/API/storage ports; external protection unverified")


if __name__ == "__main__":
    unittest.main(verbosity=2)
