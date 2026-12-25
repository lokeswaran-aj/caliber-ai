"use client";

import { authClient } from "@/lib/auth-client";

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"
).replace(/\/+$/, "");

export interface MeResponse {
  user_id: string;
  email: string | null;
  name: string | null;
}

interface ApiErrorPayload {
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
  };
}

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(message: string, status: number, code: string) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
  }
}

async function getBearerToken(): Promise<string> {
  const { data, error } = await authClient.token();
  if (error || !data?.token) {
    throw new ApiClientError(
      error?.message ?? "Unable to obtain an authentication token.",
      error?.status ?? 401,
      "TOKEN_UNAVAILABLE",
    );
  }
  return data.token;
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const token = await getBearerToken();
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${token}`);
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw err;
    }
    throw new ApiClientError(
      `Could not reach API server at ${API_BASE_URL}. Confirm FastAPI is running.`,
      0,
      "NETWORK_ERROR",
    );
  }

  const contentType = response.headers.get("content-type") ?? "";
  const isJson = contentType.includes("application/json");
  const body = isJson ? ((await response.json()) as unknown) : null;

  if (!response.ok) {
    const errorPayload = body as ApiErrorPayload | null;
    throw new ApiClientError(
      errorPayload?.error?.message ??
        `Request failed with status ${response.status}.`,
      response.status,
      errorPayload?.error?.code ?? "API_ERROR",
    );
  }

  return body as T;
}

export function fetchCurrentUser(signal?: AbortSignal): Promise<MeResponse> {
  return apiFetch<MeResponse>("/api/me", { signal });
}
