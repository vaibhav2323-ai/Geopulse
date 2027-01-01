# GeoPulse server and background worker (same image, different command). Works on x86-64 and ARM64.
FROM node:22-slim AS web
WORKDIR /web
COPY deploy/ca/ /ca/
RUN cat /ca/*.crt > /ca/all.pem 2>/dev/null || true
ENV NODE_EXTRA_CA_CERTS=/ca/all.pem NEXT_TELEMETRY_DISABLED=1
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt CURL_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt
WORKDIR /app
# Certificates of a company network go into deploy/ca/*.crt; the folder is normally empty.
COPY deploy/ca/ /usr/local/share/ca-certificates/
# The full Python image already has the system libraries that the rasterio wheel needs, so no system packages are installed.
RUN update-ca-certificates
# Exact versions with their SHA-256. Made from requirements-core.txt with: uv pip compile requirements-core.txt --python-version 3.12 --universal --generate-hashes -o requirements-core.lock
COPY requirements-core.lock ./
RUN pip install --require-hashes -r requirements-core.lock
COPY terramind ./terramind
COPY terramind_api ./terramind_api
COPY scripts ./scripts
COPY --from=web /web/out ./frontend/out
RUN useradd -m -u 10001 geopulse && mkdir -p /data && chown geopulse /data
USER geopulse
# Fewer memory pools of the C library: two analyses at once need 1.7 GB instead of 2.5 GB at their peak and take about 5 % longer
ENV TERRAMIND_DATA_DIR=/data TERRAMIND_DB_PATH=/data/events.sqlite ORT_DISABLE_TELEMETRY=1 MALLOC_ARENA_MAX=2
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/health/ready')"
CMD ["sh", "-c", "exec uvicorn terramind_api.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
