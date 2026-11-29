import os
import secrets
from uuid import UUID, uuid4

import httpx

# 1. Exercise the running compose services, with no cookies or dev bypass.
auth_url = os.environ["BETTER_AUTH_URL"].rstrip("/")
api_url = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")
email = f"auth-check-{uuid4().hex}@example.com"
password = secrets.token_urlsafe(32)
with httpx.Client(timeout=30) as client:
    signup = client.post(f"{auth_url}/api/auth/sign-up/email", json={
        "name": "Auth Check", "email": email, "password": password,
    })
    assert signup.status_code == 200, f"Signup returned {signup.status_code}"
    student_id = signup.json()["user"]["id"]
    UUID(student_id)
    client.cookies.clear()
    signin = client.post(f"{auth_url}/api/auth/sign-in/email", json={"email": email, "password": password})
    assert signin.status_code == 200
    session = signin.headers["set-auth-token"]
    client.cookies.clear()
    token = client.get(f"{auth_url}/api/auth/token", headers={"Authorization": f"Bearer {session}"})
    assert token.status_code == 200
    jwt = token.json()["token"]
    me = client.get(f"{api_url}/me", headers={"Authorization": f"Bearer {jwt}"})
    assert me.status_code == 200, f"JWT verification returned {me.status_code}"
    assert me.json() == {"id": student_id, "name": "Auth Check"}
    assert client.get(f"{api_url}/me").status_code == 401
    assert client.get(f"{api_url}/me", headers={"Authorization": f"Bearer {session}"}).status_code == 401
    assert client.get(f"{api_url}/me", headers={"Authorization": f"Bearer {jwt}tampered"}).status_code == 401
    assert client.get(f"{auth_url}/api/auth/token").status_code == 401
    assert client.get(f"{auth_url}/api/auth/jwks").json()["keys"]
print("ok: compose signup -> signin -> bearer -> JWT -> /me; invalid tokens refused")
