# --- Stage 1: build the React frontend -------------------------------------
FROM node:24-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# --- Stage 2: API + static frontend in one service --------------------------
FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CHAINCAST_ENV=production \
    CHAINCAST_FRONTEND_DIST=/app/frontend/dist \
    CHAINCAST_DATABASE_URL=sqlite:////app/backend/data/chaincast.db \
    PORT=8000

WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY backend/alembic.ini ./alembic.ini
COPY backend/migrations ./migrations
COPY --from=web /web/dist /app/frontend/dist

RUN useradd --create-home --uid 1000 chaincast \
    && mkdir -p /app/backend/data \
    && chown -R chaincast /app/backend/data
USER chaincast

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
    CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/health', timeout=4)"

# Migrations run on start; expired demo workspaces are removed then and whenever a new demo starts.
# Forwarded headers are not trusted (clients can forge them); behind a proxy that
# sets a trustworthy client-IP header, name it in CHAINCAST_CLIENT_IP_HEADER.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --no-proxy-headers"]
