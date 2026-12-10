# Local staging host for AI-ABR. Stands in for the production Linux server so
# deploy/ai-abr.sh and the /ai-abr/ nginx block run for real. See deploy/staging/README.md.
FROM python:3.13-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        nginx sudo bubblewrap ripgrep openssh-client curl jq rsync ca-certificates procps \
    && rm -rf /var/lib/apt/lists/* \
    && rm -f /etc/nginx/sites-enabled/default /etc/nginx/conf.d/default.conf

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY entrypoint.sh smoke.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/entrypoint.sh /usr/local/bin/smoke.sh

ENV AI_ABR_NO_SYSTEMD=1 \
    AI_ABR_STATE_DIR=/var/lib/production-platform/ai-abr \
    AI_ABR_PORT=8765 \
    STAGING_HTTP_PORT=8080

EXPOSE 8080
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
