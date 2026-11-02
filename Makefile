PYTHON ?= python3

.PHONY: setup setup-backend setup-frontend frontend backend app monitor

setup: setup-backend setup-frontend

frontend: setup-frontend
	npm run dev --prefix web

backend: setup-backend
	bash -c 'source .venv/bin/activate && python -m abr_orchestrator serve'

# Installs both sides, then runs them. Ctrl-C stops both.
app: setup
	$(MAKE) -j2 backend frontend

# Standalone camera watcher. The dashboard server already runs this; use it
# only when that server has ABR_VIDEO_MONITOR=0.
monitor: setup-backend
	bash -c 'source .venv/bin/activate && python -m monitor'

setup-backend: .venv/.installed
	@if [ ! -f .env ]; then \
		printf '%s\n' 'No .env yet. Copy example.env to .env and fill in the values.'; \
	fi

setup-frontend: web/node_modules/.installed

.venv/bin/python:
	@command -v uv >/dev/null || { printf '%s\n' 'uv is required. https://docs.astral.sh/uv/getting-started/installation/'; exit 1; }
	uv venv --python $(PYTHON)

.venv/.installed: requirements.txt .venv/bin/python
	bash -c 'source .venv/bin/activate && uv pip install -r requirements.txt && playwright install chromium'
	touch $@

web/node_modules/.installed: web/package-lock.json web/package.json
	@command -v npm >/dev/null || { printf '%s\n' 'npm is required (Node 22+).'; exit 1; }
	@node -e 'const major = Number(process.versions.node.split(".")[0]); if (major < 22) { console.error("Node 22+ required, found " + process.versions.node); process.exit(1); }'
	npm ci --prefix web
	touch $@
