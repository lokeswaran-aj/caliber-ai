import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  buildProxyAudioResponseHeaders,
  buildUpstreamAudioHeaders,
  isValidInterviewUuid,
  resolveUpstreamApiBaseUrl,
} from "../audio-proxy.ts";

describe("audio proxy helpers", () => {
  it("validates UUIDs strictly and rejects traversal or invalid IDs", () => {
    assert.equal(
      isValidInterviewUuid("550e8400-e29b-41d4-a716-446655440000"),
      true,
    );
    assert.equal(isValidInterviewUuid("../secret"), false);
    assert.equal(isValidInterviewUuid("not-a-uuid"), false);
    assert.equal(isValidInterviewUuid(""), false);
  });

  it("resolves upstream API base URL with trailing slashes stripped", () => {
    assert.equal(
      resolveUpstreamApiBaseUrl({ API_URL: "https://api.caliber.ai///" }),
      "https://api.caliber.ai",
    );
    assert.equal(
      resolveUpstreamApiBaseUrl({ NEXT_PUBLIC_API_URL: "http://127.0.0.1:8000/" }),
      "http://127.0.0.1:8000",
    );
    assert.equal(resolveUpstreamApiBaseUrl({}), "http://localhost:8000");
  });

  it("forwards Authorization and optional Range headers upstream", () => {
    const withRange = buildUpstreamAudioHeaders("jwt-123", "bytes=0-1023");
    assert.equal(withRange.get("authorization"), "Bearer jwt-123");
    assert.equal(withRange.get("range"), "bytes=0-1023");

    const withoutRange = buildUpstreamAudioHeaders("jwt-123", null);
    assert.equal(withoutRange.get("authorization"), "Bearer jwt-123");
    assert.equal(withoutRange.get("range"), null);
  });

  it("allow-lists audio streaming headers and forces private, no-store caching", () => {
    const upstream = new Headers({
      "content-type": "audio/mpeg",
      "content-length": "1024",
      "content-range": "bytes 0-1023/4096",
      "accept-ranges": "bytes",
      "cache-control": "public, max-age=3600",
      "set-cookie": "session=secret",
    });
    const out = buildProxyAudioResponseHeaders(upstream);
    assert.equal(out.get("content-type"), "audio/mpeg");
    assert.equal(out.get("content-length"), "1024");
    assert.equal(out.get("content-range"), "bytes 0-1023/4096");
    assert.equal(out.get("accept-ranges"), "bytes");
    assert.equal(out.get("cache-control"), "private, no-store");
    assert.equal(out.get("set-cookie"), null);
  });
});
