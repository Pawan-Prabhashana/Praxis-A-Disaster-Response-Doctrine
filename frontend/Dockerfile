# Praxis web image: the built client behind nginx, which also proxies /api, so
# the browser stays on one origin.

FROM node:22-slim AS builder
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Empty means same origin.
ENV VITE_API_BASE_URL=""
RUN npm run build


FROM nginxinc/nginx-unprivileged:1.27-alpine AS runtime
COPY --chmod=0644 nginx.conf /etc/nginx/conf.d/default.conf
COPY --chmod=0644 security-headers.conf /etc/nginx/security-headers.conf
COPY --from=builder /app/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=5 \
    CMD wget -q -O /dev/null http://127.0.0.1:8080/ || exit 1
