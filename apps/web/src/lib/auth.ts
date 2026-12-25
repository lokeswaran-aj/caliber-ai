import "./load-root-env";

import { betterAuth } from "better-auth";
import { nextCookies } from "better-auth/next-js";
import { jwt } from "better-auth/plugins";
import { Pool } from "pg";

const globalForPg = globalThis as typeof globalThis & {
  __caliberAuthPool?: Pool;
};

const pool =
  globalForPg.__caliberAuthPool ??
  new Pool({
    connectionString: process.env.DATABASE_URL,
  });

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
