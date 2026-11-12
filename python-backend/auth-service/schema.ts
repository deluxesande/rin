import { pool } from "./auth";

// 1. Only the compose setup step creates the namespace; the CLI owns its tables.
try {
    await pool.query("CREATE SCHEMA IF NOT EXISTS auth");
} finally {
    await pool.end();
}
