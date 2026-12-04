import { proxyToApi } from "@/lib/apiProxy";

export const dynamic = "force-dynamic";

function handle(request: Request): Promise<Response> {
  return proxyToApi(request, {
    apiUrl: process.env.GBO_API_INTERNAL_URL,
    secret: process.env.GBO_PROXY_SECRET,
  });
}

export { handle as GET, handle as POST, handle as PUT, handle as PATCH, handle as DELETE, handle as HEAD };
