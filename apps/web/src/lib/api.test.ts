import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, api, buildUrl, parseError } from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

describe("buildUrl", () => {
  it("prefixes the API base and drops empty params", () => {
    expect(buildUrl("/admin/audit-events", { page: 2, action: "", entity_type: undefined })).toBe(
      "/api/v1/admin/audit-events?page=2",
    );
  });
});

describe("buildUrl with lists", () => {
  it("repeats list params and drops false flags", () => {
    expect(buildUrl("/leads", { status: ["new", "assigned"], unassigned: false, q: "x" })).toBe(
      "/api/v1/leads?status=new&status=assigned&q=x",
    );
  });
});

describe("parseError", () => {
  it("keeps the server's code, message, request id and field errors", async () => {
    const error = await parseError(
      jsonResponse(422, {
        code: "VALIDATION_ERROR",
        message: "Request validation failed.",
        request_id: "rid-1",
        field_errors: [{ field: "full_name", message: "Field required" }],
      }),
    );
    expect(error).toBeInstanceOf(ApiError);
    expect(error.code).toBe("VALIDATION_ERROR");
    expect(error.requestId).toBe("rid-1");
    expect(error.fieldErrors[0]?.field).toBe("full_name");
  });

  it("handles a non-JSON gateway error", async () => {
    const error = await parseError(new Response("Bad gateway", { status: 502, headers: { "X-Request-ID": "rid-2" } }));
    expect(error.code).toBe("HTTP_502");
    expect(error.requestId).toBe("rid-2");
  });
});

describe("api", () => {
  it("sends idempotency and concurrency headers", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(201, { id: "x" }));
    vi.stubGlobal("fetch", fetchMock);
    await api("/admin/employees", { method: "POST", body: { full_name: "A" }, idempotencyKey: "k".repeat(20), ifMatch: '"3"' });
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const headers = init.headers as Record<string, string>;
    expect(headers["Idempotency-Key"]).toBe("k".repeat(20));
    expect(headers["If-Match"]).toBe('"3"');
    expect(init.body).toBe('{"full_name":"A"}');
  });

  it("does not send the dev header outside dev mode", async () => {
    vi.stubEnv("NEXT_PUBLIC_GBO_AUTH_MODE", "oidc");
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, {}));
    vi.stubGlobal("fetch", fetchMock);
    await api("/me");
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(Object.keys(init.headers as Record<string, string>)).not.toContain("X-Dev-Employee-Code");
  });

  it("turns a network failure into a NETWORK_ERROR ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    await expect(api("/me")).rejects.toMatchObject({ code: "NETWORK_ERROR", status: 0 });
  });

  it("throws ApiError for error responses", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(403, { code: "FORBIDDEN", message: "No", request_id: "r" })));
    await expect(api("/admin/employees")).rejects.toMatchObject({ status: 403, code: "FORBIDDEN" });
  });
});
