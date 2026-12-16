# Rin auth

Bun + Hono + Better Auth. Start it as part of the [local backend stack](../../README.md#getting-started).
`auth-setup` creates the `auth` schema and runs the pinned Better Auth CLI migration before `auth` starts on port 3000.
Accounts, sessions and signing keys stay in `auth`; the backend's Alembic tables stay in `public`.

Set `BETTER_AUTH_SECRET` to a random secret of at least 32 characters and `BETTER_AUTH_URL` to the URL clients use
(e.g. `http://192.168.100.5:3000` on the LAN). Existing `.env` values are never changed by setup.
Compose supplies the same issuer/audience to the backend and fetches JWKS through `http://auth:3000/api/auth/jwks`.
Use HTTPS outside local development and turn off `AUTH_ALLOW_INSECURE_DEV` before exposing the API to untrusted clients.

The client makes these three calls (JSON bodies, `Content-Type: application/json`):

1. `POST http://<host>:3000/api/auth/sign-up/email` with
   `{"name":"Student","email":"student@example.com","password":"a-long-unique-password"}` to register.
2. `POST http://<host>:3000/api/auth/sign-in/email` with
   `{"email":"student@example.com","password":"a-long-unique-password"}`. Save the `set-auth-token` response header
   as the session bearer token; no cookies are needed.
3. `GET http://<host>:3000/api/auth/token` with `Authorization: Bearer <session token>` returns `{"token":"<JWT>"}`.
   Send `Authorization: Bearer <JWT>` to the Python API, including `GET http://<host>:8000/me`.

The JWT has a UUID `sub`, `name`, and `email`; its issuer and audience are `BETTER_AUTH_URL`. It expires after 15 minutes; repeat call 3 with a valid session to obtain another. Signing keys are public at
`GET /api/auth/jwks`. Signing out invalidates the session, but an already issued JWT remains valid until it expires.
Auth validation uses Better Auth's native error format; the Python API uses `{"error":"..."}`.
Email verification and password recovery delivery are not configured.

Rate limiting and session IP tracking use only Bun's socket peer (`server.requestIP`) by default. The entrypoint
replaces `x-rin-client-ip` on every request; Better Auth ignores client-supplied forwarded-IP headers. Requests without
a socket peer receive 503. Run the Bun entrypoint, not a direct Hono/Better Auth handler, to preserve this boundary.
When deployed behind Caddy (`compose.caddy.yaml`), set `TRUSTED_PROXY_SECRET` (at least 32 characters) in both Caddy
and `auth` so only Caddy's `X-Rin-Client-IP` (`{remote_host}`) is accepted for per-client rate limiting while internal
calls without the secret (such as `api` fetching `/api/auth/jwks`) continue using the socket peer.

Development: `bun install --frozen-lockfile`, `bun run check`. The lockfile pins both the service and migration CLI.
Live end-to-end check from `python-backend/`: `uv run --env-file .env python -m tests.api.check_auth_live`.
It registers a unique test account in the running service and checks JWT verification through the running API.

References: [Hono integration](https://better-auth.com/docs/integrations/hono),
[bearer sessions](https://better-auth.com/docs/plugins/bearer), [JWT](https://better-auth.com/docs/plugins/jwt),
[Postgres schemas](https://better-auth.com/docs/adapters/postgresql), [CLI migrations](https://better-auth.com/docs/concepts/cli).
