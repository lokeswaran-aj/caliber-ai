"use client";

import { authClient } from "@/lib/auth-client";
import axios from "axios";

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"
).replace(/\/+$/, "");

const REQUEST_TIMEOUT_MS = 10_000;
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

export class TokenUnavailableError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "TokenUnavailableError";
  }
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

  let result: Awaited<ReturnType<typeof authClient.token>>;
  try {
    result = await authClient.token({
      fetchOptions: {
        timeout: REQUEST_TIMEOUT_MS,
        signal,
      },
    });
  } catch (err) {
    if (signal?.aborted) {
      throw err;
    }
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

  config.headers.set("Authorization", `Bearer ${data.token}`);
  return config;
});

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
