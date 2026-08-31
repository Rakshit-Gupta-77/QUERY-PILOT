# Default (untargeted) stage is unchanged from before — local dev's
# docker-compose.yml still gets the same dev server it always did.
FROM node:22-bookworm-slim AS dev

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .

EXPOSE 5173

CMD ["npm", "run", "dev", "--", "--host"]

# Production build stage: compiles the real static bundle. VITE_API_BASE_URL
# is a Vite *build-time* env var (baked into the JS, unlike a server-rendered
# app's runtime env vars) — pass it via --build-arg for each deploy target.
FROM node:22-bookworm-slim AS build

WORKDIR /app
ARG VITE_API_BASE_URL

COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

# Production stage: just the compiled static assets, served by nginx —
# `docker build --target production --build-arg VITE_API_BASE_URL=https://api.example.com`.
FROM nginx:1.27-alpine AS production

COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD wget -qO- http://localhost:8080/ >/dev/null || exit 1
