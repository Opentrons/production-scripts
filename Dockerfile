FROM node:22-bookworm-slim AS web
WORKDIR /src
COPY web/package.json web/package-lock.json web/.npmrc ./
RUN npm ci
COPY web/ ./
RUN npm run build
ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
RUN npm install -g @playwright/cli

FROM python:3.13-slim-bookworm
RUN apt-get update \
    && apt-get install -y --no-install-recommends ripgrep jq openssh-client ca-certificates sudo \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 1000 --create-home --shell /bin/bash abr \
    && useradd --system --no-create-home --shell /usr/sbin/nologin abr-sandbox \
    && mkdir -p /var/lib/abr/scratch \
    && chown abr:abr /var/lib/abr \
    && chown abr:abr-sandbox /var/lib/abr/scratch \
    && chmod 1770 /var/lib/abr/scratch
COPY --chmod=0440 deploy/sudoers.d/abr-sandbox /etc/sudoers.d/abr-sandbox

# ponytail: no local Chromium. Drivers attach over CDP; `playwright install chromium` if a local browser is required.
COPY --from=web /usr/local/bin/node /usr/local/bin/node
COPY --from=web /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -sf ../lib/node_modules/@playwright/cli/playwright-cli.js /usr/local/bin/playwright-cli
# Robot agents refuse to start without bwrap. Inside Docker it also needs user namespaces and a
# procfs mount, which the default seccomp/AppArmor profiles block.
RUN apt-get update && apt-get install -y --no-install-recommends bubblewrap && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
COPY --from=web /src/dist /app/web/dist
RUN mkdir -p /app/sandbox/logs /app/sandbox/summaries /app/sandbox/workspaces \
    && chown -R abr:abr /app

ENV ABR_WEB_HOST=0.0.0.0 \
    ABR_PORT=8765 \
    ABR_STATE_DIR=/var/lib/abr \
    ABR_SANDBOX_USER=abr-sandbox \
    PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
EXPOSE 8765
USER abr
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health')"
CMD ["python", "-m", "abr_orchestrator.cli", "serve"]
