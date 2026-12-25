import "./load-root-env";

import { betterAuth } from "better-auth";
import { nextCookies } from "better-auth/next-js";
import { jwt } from "better-auth/plugins";
import { Pool } from "pg";

const globalForPg = globalThis as typeof globalThis & {
  __caliberAuthPool?: Pool;
};

function createAuthPool(): Pool {
  const connectionString = process.env.DATABASE_URL;
  if (!connectionString) {
    throw new Error(
      "DATABASE_URL is not set. Copy .env.example to .env and configure PostgreSQL.",
    );
  }
  const pool = new Pool({ connectionString });
  pool.on("error", (err) => {
    console.error("Unexpected PostgreSQL pool error:", err);
  });
  return pool;
}

const pool = globalForPg.__caliberAuthPool ?? createAuthPool();

if (process.env.NODE_ENV !== "production") {
  globalForPg.__caliberAuthPool = pool;
}

export const auth = betterAuth({
  baseURL: process.env.BETTER_AUTH_URL,
  secret: process.env.BETTER_AUTH_SECRET,
  database: pool,
  emailAndPassword: {
    enabled: true,
  },
  // nextCookies() must stay last so Better Auth sets cookies in Server Actions/handlers.
  plugins: [jwt(), nextCookies()],
});
