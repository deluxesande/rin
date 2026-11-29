import { betterAuth } from "better-auth";
import { bearer, jwt } from "better-auth/plugins";
import { Pool } from "pg";

// 1. Fail at startup when account or database configuration is missing.
const { DATABASE_URL, BETTER_AUTH_SECRET, BETTER_AUTH_URL } = process.env;
if (!DATABASE_URL || !BETTER_AUTH_URL || !BETTER_AUTH_SECRET || BETTER_AUTH_SECRET.length < 32) {
    throw new Error("Set DATABASE_URL, BETTER_AUTH_URL and a BETTER_AUTH_SECRET of at least 32 characters");
}
const databaseURL = new URL(DATABASE_URL);
databaseURL.searchParams.set("options", "-c search_path=auth");
export const pool = new Pool({ connectionString: databaseURL.toString() });

// 2. Keep account tables separate from the API's Alembic-managed tables.
export const auth = betterAuth({
    database: pool,
    baseURL: BETTER_AUTH_URL,
    secret: BETTER_AUTH_SECRET,
    emailAndPassword: { enabled: true },
    advanced: {
        database: { generateId: "uuid" },
        ipAddress: { ipAddressHeaders: ["x-rin-client-ip"] },
    },
    rateLimit: { enabled: true },
    plugins: [
        bearer(),
        jwt({
            jwt: {
                issuer: BETTER_AUTH_URL,
                audience: BETTER_AUTH_URL,
                expirationTime: "15m",
                definePayload: ({ user }) => ({ name: user.name, email: user.email }),
            },
        }),
    ],
});
