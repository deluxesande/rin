import { Hono } from "hono";
import { bodyLimit } from "hono/body-limit";
import { secureHeaders } from "hono/secure-headers";
import { auth } from "./auth";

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
        // Only the socket peer may supply Better Auth's client address.
        const headers = new Headers(request.headers);
        headers.set("x-rin-client-ip", peer.address);
        return app.fetch(new Request(request, { headers }));
    },
};
