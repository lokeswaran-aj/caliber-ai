const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export const AUDIO_PROXY_PASSTHROUGH_HEADERS = [
  "content-type",
  "content-length",
  "content-range",
  "accept-ranges",
] as const;

export function isValidInterviewUuid(id: string): boolean {
  return UUID_RE.test(id);
}

export function resolveUpstreamApiBaseUrl(
  env: Record<string, string | undefined> = process.env,
): string {
  return (
    env.API_URL ??
    env.NEXT_PUBLIC_API_URL ??
    "http://localhost:8000"
  ).replace(/\/+$/, "");
}

export function buildUpstreamAudioHeaders(
  token: string,
  rangeHeader: string | null,
): Headers {
  const headers = new Headers();
  headers.set("Authorization", `Bearer ${token}`);
  if (rangeHeader) {
    headers.set("Range", rangeHeader);
  }
  return headers;
}

export function buildProxyAudioResponseHeaders(upstreamHeaders: Headers): Headers {
  const responseHeaders = new Headers();
  for (const headerName of AUDIO_PROXY_PASSTHROUGH_HEADERS) {
    const value = upstreamHeaders.get(headerName);
    if (value) {
      responseHeaders.set(headerName, value);
    }
  }
  responseHeaders.set("Cache-Control", "private, no-store");
  return responseHeaders;
}
