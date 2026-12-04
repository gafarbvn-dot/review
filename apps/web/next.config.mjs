// The browser calls same-origin /api/v1/*; the route handler in src/app/api/v1/[...path]
// forwards to the FastAPI service (GBO_API_INTERNAL_URL, read at runtime) and adds the
// shared proxy secret. This avoids CORS and keeps the API hostname out of client code.

/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  reactStrictMode: true,
  poweredByHeader: false,
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "Permissions-Policy", value: "camera=(self), geolocation=(self), microphone=()" },
        ],
      },
      {
        // Customer confirmation links: never cached, never indexed.
        source: "/confirm/:path*",
        headers: [
          { key: "Cache-Control", value: "no-store" },
          { key: "X-Robots-Tag", value: "noindex, nofollow" },
        ],
      },
    ];
  },
};

export default nextConfig;
