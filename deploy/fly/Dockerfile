FROM node:20-bookworm-slim AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
ENV NEXT_TELEMETRY_DISABLED=1
ENV NEXT_PUBLIC_API_BASE=same-origin
RUN npm run build

FROM python:3.12-slim-bookworm AS python-build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY backend/requirements.txt /tmp/requirements.txt
# MLflow 3.5.1 imports a pool class removed by SQLAlchemy 2.1.
RUN pip install --no-cache-dir -r /tmp/requirements.txt 'mlflow==3.5.1' 'sqlalchemy>=1.4,<2.1'

FROM python:3.12-slim-bookworm AS runtime
ENV PATH="/opt/venv/bin:/usr/lib/postgresql/16/bin:$PATH" \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 \
    DETECTOR_MODE=openai MLFLOW_ENABLED=true \
    MLFLOW_TRACKING_URI=http://127.0.0.1:5000 \
    MLFLOW_LOG_IMAGES=true MLFLOW_LOG_CONTENT=true \
    MLFLOW_HTTP_REQUEST_TIMEOUT=3 MLFLOW_HTTP_REQUEST_MAX_RETRIES=0 \
    SESSION_COOKIE_SECURE=true

# The official PGDG repository supplies PostgreSQL 16 on Debian bookworm.
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl gnupg \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc | gpg --dearmor -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.gpg \
    && echo 'deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.gpg] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main' > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update && apt-get install -y --no-install-recommends postgresql-16 nginx tini util-linux openssl libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --create-home --shell /usr/sbin/nologin app \
    && usermod -a -G app postgres

COPY --from=frontend-build /usr/local/bin/node /usr/local/bin/node
COPY --from=frontend-build --chown=app:app /build/frontend /app/frontend
COPY --from=python-build /opt/venv /opt/venv
WORKDIR /app
COPY --chown=app:app backend/app /app/app
COPY --chown=app:app counter /app/counter
COPY deploy/fly/nginx.conf /etc/nginx/nginx.conf
COPY deploy/fly/start.sh /usr/local/bin/start-shelf-pulse
RUN chmod 0755 /usr/local/bin/start-shelf-pulse
EXPOSE 8080
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["/usr/local/bin/start-shelf-pulse"]