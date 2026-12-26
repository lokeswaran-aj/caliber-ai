"use client";

import { authClient } from "@/lib/auth-client";
import axios, { type InternalAxiosRequestConfig } from "axios";

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"
).replace(/\/+$/, "");

const REQUEST_TIMEOUT_MS = 10_000;
const TOKEN_REFRESH_BUFFER_MS = 30_000;
const FALLBACK_TOKEN_TTL_MS = 60_000;

const CONNECTION_ERROR_MESSAGE =
  "Could not connect to the service. Please try again in a moment.";
const SESSION_EXPIRED_MESSAGE =
  "Your session has expired. Please sign in again.";

export interface MeResponse {
  user_id: string;
  email: string | null;
  name: string | null;
}

interface ApiErrorPayload {
  error?: {
    code?: string;
    message?: string;
  };
}

interface RetryableRequestConfig extends InternalAxiosRequestConfig {
  _retried?: boolean;
  _authToken?: string;
}

export class TokenUnavailableError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "TokenUnavailableError";
  }
}

let cachedToken: string | null = null;
let cachedTokenExpiresAtMs = 0;
let pendingTokenPromise: Promise<string> | null = null;
let tokenEpoch = 0;

function parseJwtExpiryMs(token: string): number | null {
  const parts = token.split(".");
  if (parts.length < 2) {
    return null;
  }
  try {
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64.padEnd(Math.ceil(base64.length / 4) * 4, "=");
    const payload = JSON.parse(atob(padded)) as { exp?: unknown };
    if (typeof payload.exp === "number" && Number.isFinite(payload.exp)) {
      return payload.exp * 1000;
    }
    return null;
  } catch {
    return null;
  }
}

/**
 * Clears the in-memory Better Auth JWT cache and advances `tokenEpoch` so
 * any in-flight token fetch from a prior session cannot overwrite fresh state.
 */
export function clearCachedAuthToken(): void {
  tokenEpoch += 1;
  cachedToken = null;
  cachedTokenExpiresAtMs = 0;
  pendingTokenPromise = null;
}

function clearCachedAuthTokenIfMatch(failedToken: string | undefined): void {
  if (!failedToken || cachedToken === failedToken) {
    cachedToken = null;
    cachedTokenExpiresAtMs = 0;
  }
}

async function fetchFreshAuthToken(epoch: number): Promise<string> {
  let result: Awaited<ReturnType<typeof authClient.token>>;
  try {
    result = await authClient.token({
      fetchOptions: {
        timeout: REQUEST_TIMEOUT_MS,
      },
    });
  } catch {
    throw new TokenUnavailableError(CONNECTION_ERROR_MESSAGE);
  }

  const { data, error } = result;
  if (error || !data?.token) {
    if (error?.status === 401) {
      throw new TokenUnavailableError(SESSION_EXPIRED_MESSAGE);
    }
    if (!error?.status || error.status === 408) {
      throw new TokenUnavailableError(CONNECTION_ERROR_MESSAGE);
    }
    throw new TokenUnavailableError(
      error.message ?? "Unable to obtain an authentication token.",
    );
  }

  const token = data.token;
  if (epoch === tokenEpoch) {
    const parsedExpiry = parseJwtExpiryMs(token);
    cachedToken = token;
    cachedTokenExpiresAtMs =
      parsedExpiry ?? Date.now() + FALLBACK_TOKEN_TTL_MS;
  }
  return token;
}

async function getAuthToken(signal?: AbortSignal): Promise<string> {
  if (signal?.aborted) {
    throw new axios.CanceledError("Request canceled");
  }

  if (
    cachedToken &&
    Date.now() + TOKEN_REFRESH_BUFFER_MS < cachedTokenExpiresAtMs
  ) {
    return cachedToken;
  }

  if (!pendingTokenPromise) {
    const epoch = tokenEpoch;
    const requestPromise = fetchFreshAuthToken(epoch);
    pendingTokenPromise = requestPromise;
    void requestPromise.finally(() => {
      if (pendingTokenPromise === requestPromise) {
        pendingTokenPromise = null;
      }
    });
  }

  const token = await pendingTokenPromise;
  if (signal?.aborted) {
    throw new axios.CanceledError("Request canceled");
  }
  return token;
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: REQUEST_TIMEOUT_MS,
  allowAbsoluteUrls: false,
  headers: {
    Accept: "application/json",
  },
});

apiClient.interceptors.request.use(async (config) => {
  const signal =
    config.signal instanceof AbortSignal ? config.signal : undefined;
  const token = await getAuthToken(signal);
  (config as RetryableRequestConfig)._authToken = token;
  config.headers.set("Authorization", `Bearer ${token}`);
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  async (error: unknown) => {
    if (!axios.isAxiosError(error)) {
      return Promise.reject(error);
    }

    const config = error.config as RetryableRequestConfig | undefined;
    if (error.response?.status === 401 && config && !config._retried) {
      clearCachedAuthTokenIfMatch(config._authToken);
      config._retried = true;
      return apiClient.request(config);
    }

    return Promise.reject(error);
  },
);

export function getApiErrorMessage(error: unknown): string {
  if (error instanceof TokenUnavailableError) {
    return error.message;
  }

  if (axios.isAxiosError<ApiErrorPayload>(error)) {
    const serverMessage = error.response?.data?.error?.message;
    if (serverMessage) {
      return serverMessage;
    }
    if (!error.response) {
      return CONNECTION_ERROR_MESSAGE;
    }
    return `Request failed with status ${error.response.status}.`;
  }

  return "Something went wrong. Please try again.";
}

export function getApiErrorCode(error: unknown): string | null {
  if (axios.isAxiosError<ApiErrorPayload>(error)) {
    return error.response?.data?.error?.code ?? null;
  }
  return null;
}

export async function fetchCurrentUser(
  signal?: AbortSignal,
): Promise<MeResponse> {
  const { data } = await apiClient.get<MeResponse>("/api/me", { signal });
  return data;
}
