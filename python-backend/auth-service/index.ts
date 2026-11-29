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
export default { port: 3000, hostname: "0.0.0.0", fetch: app.fetch };
