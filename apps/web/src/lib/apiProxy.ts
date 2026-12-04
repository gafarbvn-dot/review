// Server-side forwarding of same-origin /api/v1/* calls to the FastAPI service.
// Replaces a next.config rewrite so the request can carry the shared proxy secret
// (GBO_PROXY_SECRET), which lets the API refuse anyone calling it directly.
// Runtime settings, read on every request (never sent to the browser):
//   GBO_API_INTERNAL_URL  API origin, default http://localhost:8000
//   GBO_PROXY_SECRET      optional; must match the API's GBO_PROXY_SECRET

export const PROXY_SECRET_HEADER = "X-GBO-Proxy-Secret";

// Hop-by-hop and host-specific headers are not forwarded in either direction.
const DROP_REQUEST = new Set([
  "host",
  "connection",
  "keep-alive",
  "transfer-encoding",
  "upgrade",
  "content-length",
  "x-gbo-proxy-secret",
]);
// fetch() has already decoded the body, so its original encoding and length no longer apply.
const DROP_RESPONSE = new Set(["connection", "keep-alive", "transfer-encoding", "content-encoding", "content-length"]);

export type ProxyEnv = { apiUrl?: string; secret?: string };

export function upstreamUrl(requestUrl: string, apiUrl: string | undefined): string {
  const incoming = new URL(requestUrl);
  const base = (apiUrl || "http://localhost:8000").replace(/\/+$/, "");
  return `${base}${incoming.pathname}${incoming.search}`;
}

export function forwardRequestHeaders(incoming: Headers, secret: string | undefined): Headers {
  const headers = new Headers();
  incoming.forEach((value, key) => {
    if (!DROP_REQUEST.has(key.toLowerCase())) headers.set(key, value);
  });
  // Cloudflare supplies the real client address; the API rate-limits public links by it.
  const clientIp = incoming.get("cf-connecting-ip");
  if (clientIp) headers.set("X-Forwarded-For", clientIp);
  if (secret) headers.set(PROXY_SECRET_HEADER, secret);
  return headers;
}

export function forwardResponseHeaders(upstream: Headers): Headers {
  const headers = new Headers();
  upstream.forEach((value, key) => {
    if (!DROP_RESPONSE.has(key.toLowerCase())) headers.append(key, value);
  });
  return headers;
}

export async function proxyToApi(request: Request, env: ProxyEnv): Promise<Response> {
  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  const init: RequestInit & { duplex?: "half" } = {
    method: request.method,
    headers: forwardRequestHeaders(request.headers, env.secret),
    redirect: "manual",
    cache: "no-store",
  };
  if (hasBody) {
    init.body = request.body;
    init.duplex = "half";
  }
  let upstream: Response;
  try {
    upstream = await fetch(upstreamUrl(request.url, env.apiUrl), init);
  } catch {
    return Response.json(
      { code: "SERVICE_UNAVAILABLE", message: "The GBO-IP API could not be reached.", request_id: "" },
      { status: 503 },
    );
  }
  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: forwardResponseHeaders(upstream.headers),
  });
}
