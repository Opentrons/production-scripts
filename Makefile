PYTHON ?= python3

.PHONY: setup setup-backend setup-frontend

setup: setup-backend setup-frontend

setup-backend: .venv/.installed
	@if [ ! -f .env ]; then \
		printf '%s\n' 'No .env yet. Copy example.env to .env and fill in the values.'; \
	fi

setup-frontend: web/node_modules/.installed

.venv/bin/python:
	$(PYTHON) -m venv .venv

.venv/.installed: requirements.txt .venv/bin/python
	bash -c 'source .venv/bin/activate && pip install -r requirements.txt && playwright install chromium'
	touch $@

web/node_modules/.installed: web/package-lock.json web/package.json
	@command -v npm >/dev/null || { printf '%s\n' 'npm is required (Node 22+).'; exit 1; }
	@node -e 'const major = Number(process.versions.node.split(".")[0]); if (major < 22) { console.error("Node 22+ required, found " + process.versions.node); process.exit(1); }'
	npm ci --prefix web
	touch $@
