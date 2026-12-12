# UI MeshQuery (Next.js) cho Docker Compose local — task D04.
# Build context = gốc repo (cần docs/frontend/contract cho bước sync-contract):
#   docker compose --env-file .env.db -f docker-compose.yml -f docker-compose.web.yml up -d --build
# File ignore riêng: web/Dockerfile.dockerignore (thay .dockerignore gốc vốn loại docs/).

# ---- Stage 1: cài dependency theo lockfile ----
FROM node:22-alpine AS deps
WORKDIR /repo/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund

# ---- Stage 2: build ----
FROM deps AS build
COPY docs/frontend/contract /repo/docs/frontend/contract
COPY web/ ./
# NEXT_PUBLIC_* được nhúng lúc build: 0 = gọi API thật qua BFF (/api/v1 → BACKEND_URL), không dùng mock.
ARG NEXT_PUBLIC_USE_MOCK=0
# Giọng đọc báo cáo: viettel | piper | browser (Railway truyền biến vào build qua ARG).
ARG NEXT_PUBLIC_TTS_ENGINE=viettel
ENV NEXT_PUBLIC_USE_MOCK=$NEXT_PUBLIC_USE_MOCK \
    NEXT_PUBLIC_TTS_ENGINE=$NEXT_PUBLIC_TTS_ENGINE \
    NEXT_TELEMETRY_DISABLED=1
# prebuild tự chạy scripts/sync-contract.mjs (copy contract + mock data từ docs/).
# Không `npm prune --omit=dev`: `next start` cần typescript (devDependency) để đọc next.config.ts.
RUN npm run build

# ---- Stage 3: chạy ----
FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000
COPY --from=build --chown=node:node /repo/web/package.json /repo/web/next.config.ts ./
COPY --from=build --chown=node:node /repo/web/node_modules ./node_modules
COPY --from=build --chown=node:node /repo/web/.next ./.next
# Ảnh tĩnh (landing page: public/landing/*.webp) — `next start` phục vụ từ ./public.
COPY --from=build --chown=node:node /repo/web/public ./public
USER node
EXPOSE 3000
HEALTHCHECK --interval=15s --timeout=5s --retries=5 \
    CMD node -e "fetch('http://127.0.0.1:3000/').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["node_modules/.bin/next", "start", "-p", "3000", "-H", "0.0.0.0"]
