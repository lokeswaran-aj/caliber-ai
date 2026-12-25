import { existsSync } from "node:fs";
import path from "node:path";

let loaded = false;

/**
 * Load shared variables from the repo-root `.env` without overriding variables
 * already defined in `process.env` (container env, `.env.local`, or shell).
 */
export function loadRootEnv(): void {
  if (loaded || typeof process.loadEnvFile !== "function") {
    return;
  }
  loaded = true;

  const cwd = process.cwd();
  const candidates = [
    path.resolve(cwd, ".env"),
    path.resolve(cwd, "../../.env"),
  ];

  for (const envPath of candidates) {
    if (existsSync(/* turbopackIgnore: true */ envPath)) {
      process.loadEnvFile(/* turbopackIgnore: true */ envPath);
      return;
    }
  }
}

loadRootEnv();
