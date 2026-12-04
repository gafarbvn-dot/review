import { afterEach, describe, expect, it, vi } from "vitest";
import { forwardRequestHeaders, forwardResponseHeaders, proxyToApi, upstreamUrl } from "./apiProxy";

afterEach(() => vi.unstubAllGlobals());

describe("upstreamUrl", () => {
  it("keeps the path and query and defaults to the local API", () => {
    expect(upstreamUrl("https://app.example/api/v1/leads?page=2", undefined)).toBe(
      "http://localhost:8000/api/v1/leads?page=2",
    );
    expect(upstreamUrl("https://app.example/api/v1/me", "https://api.example/")).toBe("https://api.example/api/v1/me");
  });
});

describe("forwardRequestHeaders", () => {
  it("adds the secret, drops host and any secret the browser tried to send", () => {
    const out = forwardRequestHeaders(
      new Headers({ host: "app.example", "X-GBO-Proxy-Secret": "forged", "X-Dev-Employee-Code": "DEV-ADMIN" }),
      "real-secret",
    );
    expect(out.get("host")).toBeNull();
    expect(out.get("X-GBO-Proxy-Secret")).toBe("real-secret");
    expect(out.get("X-Dev-Employee-Code")).toBe("DEV-ADMIN");
  });

  it("sends no secret header when none is configured", () => {
    expect(forwardRequestHeaders(new Headers({ "X-GBO-Proxy-Secret": "forged" }), undefined).has("X-GBO-Proxy-Secret")).toBe(
      false,
    );
  });

  it("passes the Cloudflare client address on", () => {
    expect(forwardRequestHeaders(new Headers({ "cf-connecting-ip": "203.0.113.9" }), undefined).get("X-Forwarded-For")).toBe(
      "203.0.113.9",
    );
  });
});

describe("forwardResponseHeaders", () => {
  it("drops encoding headers the decoded body no longer matches", () => {
    const out = forwardResponseHeaders(
      new Headers({ "content-encoding": "gzip", "content-length": "10", ETag: '"3"', "X-Request-ID": "abc" }),
    );
    expect(out.get("content-encoding")).toBeNull();
    expect(out.get("ETag")).toBe('"3"');
    expect(out.get("X-Request-ID")).toBe("abc");
  });
});

describe("proxyToApi", () => {
  it("forwards method, body and status", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('{"ok":true}', { status: 201 }));
    vi.stubGlobal("fetch", fetchMock);
    const response = await proxyToApi(
      new Request("https://app.example/api/v1/leads", { method: "POST", body: '{"a":1}' }),
      { apiUrl: "https://api.example", secret: "s" },
    );
    expect(response.status).toBe(201);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("https://api.example/api/v1/leads");
    expect(init.method).toBe("POST");
    expect(new Headers(init.headers).get("X-GBO-Proxy-Secret")).toBe("s");
  });

  it("answers 503 in the API error format when the API is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    const response = await proxyToApi(new Request("https://app.example/api/v1/me"), {});
    expect(response.status).toBe(503);
    expect(((await response.json()) as { code: string }).code).toBe("SERVICE_UNAVAILABLE");
  });
});
