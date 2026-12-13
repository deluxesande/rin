import json
import secrets
import os
from pathlib import Path
import subprocess
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import jwt
from jwt.algorithms import OKPAlgorithm
from cryptography.hazmat.primitives.asymmetric import ed25519

import settings
from services.auth import verify

ROOT = Path(__file__).resolve().parents[2]


class AuthFindings(unittest.TestCase):
    def test_s01_forwarded_rate_buckets(self):
        script = r'''
import service from "./index.ts";
import { pool } from "./auth.ts";
async function attempt(peer, forged) {
    const req = new Request("http://test.invalid/api/auth/sign-in/email", {
        method: "POST", body: "{}", headers: {
            "content-type": "application/json", "x-forwarded-for": forged,
            "x-real-ip": forged, "forwarded": `for=${forged}`,
            "cf-connecting-ip": forged, "x-rin-client-ip": forged,
        },
    });
    const response = await service.fetch(req, {requestIP(original) {
        if (original !== req) throw new Error("Socket lookup must use the original request");
        return peer ? {address: peer, family: "IPv4", port: 12345} : null;
    }});
    await response.text();
    return response.status;
}
const fixed = [];
const run = process.env.RUN;
for (let i = 0; i < 5; i++) fixed.push(await attempt(`192.0.2.${run}`, "198.51.100.1"));
const rotated = [];
for (let i = 2; i < 7; i++) rotated.push(await attempt(`192.0.2.${run}`, `198.51.100.${i}`));
const distinct = [];
for (let i = 0; i < 5; i++) distinct.push(await attempt(`203.0.113.${run}`, "198.51.100.1"));
const missing = await attempt(null, "198.51.100.99");
await pool.end();
console.log(JSON.stringify({fixed, rotated, distinct, missing}));
'''
        # Bun receives no inherited application secrets and does not load dotenv files.
        run = str(secrets.randbelow(250) + 1)
        result = subprocess.run(["bun", "--no-env-file", "--eval", script], cwd=ROOT / "auth-service",
                                env={"PATH": os.environ["PATH"], "HOME": "/tmp", "RUN": run,
                                     # Real Compose Postgres (auth schema): Better Auth reads it even for invalid sign-ins
                                     "DATABASE_URL": os.environ["DATABASE_URL"],
                                     "BETTER_AUTH_URL": "http://test.invalid",
                                     "BETTER_AUTH_SECRET": "isolated-rate-limit-check-secret-0123456789"},
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, "Isolated limiter probe must execute successfully")
        observed = json.loads(result.stdout)
        self.assertIn(429, observed["fixed"], "Control: fixed-IP bucket must actually throttle")
        self.assertEqual(observed["fixed"][:3], [400] * 3, "Invalid bodies must reach real auth validation")
        self.assertTrue(all(code == 429 for code in observed["rotated"]),
                        f"S-01: forged forwarded addresses bypass exhausted bucket: {observed}")
        self.assertEqual(observed["distinct"][:3], [400] * 3, "Distinct socket peers need separate buckets")
        self.assertIn(429, observed["distinct"], "The second peer must also be throttled")
        self.assertEqual(observed["missing"], 503, "Missing peer must not fall back to client headers")

    def test_trusted_proxy_rate_buckets(self):
        script = r'''
import service from "./index.ts";
import { pool } from "./auth.ts";
async function attempt(clientIp, proxySecret) {
    const headers = {"content-type": "application/json"};
    if (clientIp !== null) headers["x-rin-client-ip"] = clientIp;
    if (proxySecret !== null) headers["x-rin-proxy-secret"] = proxySecret;
    const req = new Request("http://test.invalid/api/auth/sign-in/email", {method: "POST", body: "{}", headers});
    const response = await service.fetch(req, {requestIP() {
        return {address: "172.18.0.2", family: "IPv4", port: 12345};
    }});
    await response.text();
    return response.status;
}
const secret = process.env.TRUSTED_PROXY_SECRET;
const clientA = [];
for (let i = 0; i < 5; i++) clientA.push(await attempt("198.51.100.10", secret));
const clientB = [];
for (let i = 0; i < 5; i++) clientB.push(await attempt("198.51.100.11", secret));
const unauth = [];
for (let i = 0; i < 5; i++) unauth.push(await attempt(`198.51.100.${20 + i}`, "wrong-proxy-secret-012345678901234567"));
const badIp = await attempt("not-an-ip", secret);
await pool.end();
console.log(JSON.stringify({clientA, clientB, unauth, badIp}));
'''
        result = subprocess.run(["bun", "--no-env-file", "--eval", script], cwd=ROOT / "auth-service",
                                env={"PATH": os.environ["PATH"], "HOME": "/tmp",
                                     "DATABASE_URL": os.environ["DATABASE_URL"],
                                     "BETTER_AUTH_URL": "http://test.invalid",
                                     "BETTER_AUTH_SECRET": "isolated-rate-limit-check-secret-0123456789",
                                     "TRUSTED_PROXY_SECRET": "trusted-caddy-proxy-secret-0123456789abcdef"},
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, f"Trusted proxy probe failed: {result.stderr}")
        observed = json.loads(result.stdout)
        self.assertEqual(observed["clientA"][:3], [400] * 3)
        self.assertIn(429, observed["clientA"], "First proxied client must be throttled")
        self.assertEqual(observed["clientB"][:3], [400] * 3, "Second proxied client must get its own bucket")
        self.assertIn(429, observed["clientB"], "Second proxied client must also be throttled")
        self.assertEqual(observed["unauth"][:3], [400] * 3)
        self.assertIn(429, observed["unauth"], "Wrong proxy secret must fall back to proxy peer bucket")
        self.assertEqual(observed["badIp"], 429, "Malformed forwarded IP must fall back to exhausted proxy peer bucket")

    def test_s08_removed_signing_key(self):
        key = ed25519.Ed25519PrivateKey.generate()
        replacement = ed25519.Ed25519PrivateKey.generate()
        def public(private, kid):
            value = json.loads(OKPAlgorithm.to_jwk(private.public_key()))
            return {**value, "kid": kid, "use": "sig", "alg": "EdDSA"}
        keys = {"keys": [public(key, "old")]}
        verify.jwks.cache_clear()
        self.addCleanup(verify.jwks.cache_clear)
        with patch.object(settings, "AUTH_JWKS_URL", "https://test.invalid/jwks"), patch.object(settings, "AUTH_ISSUER", "test-issuer"), patch.object(settings, "AUTH_AUDIENCE", "test-audience"):
            client = verify.jwks()
            def fetch():
                if client.jwk_set_cache is not None:
                    client.jwk_set_cache.put(keys)
                return keys
            def token():
                return jwt.encode({"sub": str(uuid4()), "exp": int(time.time()) + 600, "iss": "test-issuer", "aud": "test-audience"}, key, algorithm="EdDSA", headers={"kid": "old"})
            with patch.object(client, "fetch_data", side_effect=fetch):
                self.assertIsNotNone(verify.verify_token(token()), "Control: original key must validate")
                keys = {"keys": [public(replacement, "replacement")]}
                if client.jwk_set_cache is not None:
                    client.jwk_set_cache.put(None)
                client.get_jwk_set(refresh=True)
                self.assertIsNone(verify.verify_token(token()), "S-08: freshly minted token accepted after old key removed and JWKS refreshed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
