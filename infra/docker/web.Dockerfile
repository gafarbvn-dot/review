# GBO IP web app (Next.js standalone). Build from the repository root:
#   docker build -f infra/docker/web.Dockerfile -t gbo-ip-web .
# Next.js bakes rewrites and NEXT_PUBLIC_* values in at build time, so the API
# address and the auth mode are build arguments, not runtime variables.
FROM node:20.20-bookworm-slim AS build
ARG GBO_API_INTERNAL_URL=http://api:8000
ARG NEXT_PUBLIC_GBO_AUTH_MODE=oidc
ENV GBO_API_INTERNAL_URL=$GBO_API_INTERNAL_URL \
    NEXT_PUBLIC_GBO_AUTH_MODE=$NEXT_PUBLIC_GBO_AUTH_MODE \
    NEXT_TELEMETRY_DISABLED=1
WORKDIR /app
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web ./
RUN npm run build

FROM node:20.20-bookworm-slim
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
WORKDIR /app
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
USER node
EXPOSE 3000
CMD ["node", "server.js"]
