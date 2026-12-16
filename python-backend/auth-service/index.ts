import { createHash, timingSafeEqual } from "node:crypto";
import { isIP } from "node:net";
import { Hono } from "hono";
import { bodyLimit } from "hono/body-limit";
import { secureHeaders } from "hono/secure-headers";
import { auth } from "./auth";

const { TRUSTED_PROXY_SECRET } = process.env;
if (TRUSTED_PROXY_SECRET && TRUSTED_PROXY_SECRET.length < 32) {
    throw new Error("Set TRUSTED_PROXY_SECRET to at least 32 characters");
}
const proxySecretDigest = TRUSTED_PROXY_SECRET
    ? createHash("sha256").update(TRUSTED_PROXY_SECRET).digest()
    : null;

function resolveClientIP(request: Request, peerAddress: string): string {
    if (!proxySecretDigest) return peerAddress;
    const presented = request.headers.get("x-rin-proxy-secret");
    if (!presented) return peerAddress;
    const presentedDigest = createHash("sha256").update(presented).digest();
    if (!timingSafeEqual(presentedDigest, proxySecretDigest)) return peerAddress;
    const forwarded = request.headers.get("x-rin-client-ip")?.trim();
    return forwarded && isIP(forwarded) !== 0 ? forwarded : peerAddress;
}

const app = new Hono();
app.use("*", secureHeaders());
app.use("*", bodyLimit({ maxSize: 64 * 1024 }));
app.use("*", async (c, next) => {
    c.header("Cache-Control", "no-store");
    await next();
});
app.all("/api/auth/*", (c) => auth.handler(c.req.raw));
app.onError(() => new Response(JSON.stringify({ error: "Authentication service unavailable" }), {
    status: 500,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
}));
export default {
    port: 3000,
    hostname: "0.0.0.0",
    fetch(request: Request, server: Bun.Server<undefined>) {
        const peer = server.requestIP(request);
        if (!peer) return Response.json({ error: "Client address unavailable" }, {
            status: 503, headers: { "Cache-Control": "no-store" },
        });
        // Only the socket peer, or an authenticated reverse proxy, may supply Better Auth's client address.
        const headers = new Headers(request.headers);
        headers.set("x-rin-client-ip", resolveClientIP(request, peer.address));
        headers.delete("x-rin-proxy-secret");
        return app.fetch(new Request(request, { headers }));
    },
};
