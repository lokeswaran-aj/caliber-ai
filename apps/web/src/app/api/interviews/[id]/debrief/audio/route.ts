import {
  buildProxyAudioResponseHeaders,
  buildUpstreamAudioHeaders,
  isValidInterviewUuid,
  resolveUpstreamApiBaseUrl,
} from "@/lib/audio-proxy";
import { auth } from "@/lib/auth";
import { NextResponse, type NextRequest } from "next/server";

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ id: string }> },
): Promise<Response> {
  const { id } = await context.params;
  if (!isValidInterviewUuid(id)) {
    return NextResponse.json(
      { error: { code: "INVALID_INTERVIEW_ID", message: "Invalid interview ID." } },
      { status: 400 },
    );
  }

  let token: string | undefined;
  try {
    const tokenResult = await auth.api.getToken({
      headers: request.headers,
    });
    token = tokenResult?.token;
  } catch {
    token = undefined;
  }

  if (!token) {
    return NextResponse.json(
      { error: { code: "UNAUTHORIZED", message: "Authentication required." } },
      { status: 401 },
    );
  }

  const upstreamHeaders = buildUpstreamAudioHeaders(
    token,
    request.headers.get("range"),
  );
  const upstreamUrl = `${resolveUpstreamApiBaseUrl()}/api/interviews/${id}/debrief/audio`;

  let upstreamResponse: Response;
  try {
    upstreamResponse = await fetch(upstreamUrl, {
      method: "GET",
      headers: upstreamHeaders,
      cache: "no-store",
      signal: request.signal,
    });
  } catch {
    return NextResponse.json(
      {
        error: {
          code: "UPSTREAM_UNAVAILABLE",
          message: "Could not reach the spoken debrief audio service.",
        },
      },
      { status: 502 },
    );
  }

  const responseHeaders = buildProxyAudioResponseHeaders(
    upstreamResponse.headers,
  );

  return new Response(upstreamResponse.body, {
    status: upstreamResponse.status,
    statusText: upstreamResponse.statusText,
    headers: responseHeaders,
  });
}
