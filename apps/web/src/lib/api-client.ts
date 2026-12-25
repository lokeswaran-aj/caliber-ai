"use client";

import { authClient } from "@/lib/auth-client";
import axios from "axios";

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

export class TokenUnavailableError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "TokenUnavailableError";
  }
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 10_000,
  headers: {
    Accept: "application/json",
  },
});

apiClient.interceptors.request.use(async (config) => {
  const { data, error } = await authClient.token();
  if (error || !data?.token) {
    throw new TokenUnavailableError(
      error?.message ?? "Unable to obtain an authentication token.",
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
      return "Could not connect to the service. Please try again in a moment.";
    }
    return `Request failed with status ${error.response.status}.`;
  }

  return "Unexpected error verifying account status.";
}

export async function fetchCurrentUser(
  signal?: AbortSignal,
): Promise<MeResponse> {
  const { data } = await apiClient.get<MeResponse>("/api/me", { signal });
  return data;
}
