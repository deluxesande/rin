from functools import cache

import jwt

import settings
from services.db.ids import valid_uuid


def check_config() -> None:
    # Fail at startup: without these every request would be refused anyway
    missing = [name for name in ("AUTH_JWKS_URL", "AUTH_ISSUER", "AUTH_AUDIENCE") if not getattr(settings, name)]
    if missing:
        raise RuntimeError(f"Set {', '.join(missing)} in .env")


@cache
def jwks() -> jwt.PyJWKClient:
    # Keys are fetched once and cached; a new kid (key rotation) triggers one refetch
    return jwt.PyJWKClient(settings.AUTH_JWKS_URL, cache_keys=True, lifespan=3600, timeout=5)


def verify_token(token: str) -> dict | None:
    # The Better Auth JWT's claims, or None when it is invalid, expired or not ours. Never raises for a bad token.
    try:
        key = jwks().get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key,
            algorithms=["EdDSA", "ES256", "RS256"],  # Better Auth's JWT plugin signs with EdDSA by default
            issuer=settings.AUTH_ISSUER,
            audience=settings.AUTH_AUDIENCE,
            options={"require": ["sub", "exp"]},
        )
    except jwt.PyJWTError:
        return None
    # Student ids are UUIDs (the auth service is configured to generate them)
    return claims if valid_uuid(claims["sub"]) else None
