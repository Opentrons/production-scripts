PYTHON ?= python3
NODE_MAJOR := 22
NODE_OK := $(shell node -e 'process.exit(Number(process.versions.node.split(".")[0]) >= $(NODE_MAJOR) ? 0 : 1)' >/dev/null 2>&1 && echo yes)

ifneq ($(NODE_OK),yes)
export PATH := $(CURDIR)/.node/bin:$(PATH)
NODE_DEP := .node/bin/node
endif

# Set on a host where systemd runs the app (the Pi). There, port 8765 belongs to
# abr-orchestrator.service, so a second backend from this Makefile cannot bind it.
SERVICE := $(shell systemctl cat abr-orchestrator.service >/dev/null 2>&1 && echo yes)

.PHONY: setup setup-backend setup-frontend frontend backend build app dev deploy monitor

setup: setup-backend setup-frontend

frontend: setup-frontend
	npm run dev --prefix web

backend: setup-backend
	bash -c 'source .venv/bin/activate && python -m abr_orchestrator serve'

build: setup-frontend
	npm run build --prefix web

ifeq ($(SERVICE),yes)
app: deploy
else
app: dev
endif

# Installs both sides, then runs them. Ctrl-C stops both.
dev: setup
	$(MAKE) -j2 backend frontend

# Restarting abr-runner stops the drivers it supervises, so it only happens with RUNNER=1.
deploy: setup build
	sudo systemctl restart abr-orchestrator
	@if [ "$(RUNNER)" = 1 ]; then sudo systemctl restart abr-runner; \
	else printf '%s\n' 'abr-runner not restarted. Run make app RUNNER=1 once no soaks are running.'; fi
	@for i in $$(seq 30); do \
		curl -fs http://127.0.0.1:8765/api/health >/dev/null && { printf '%s\n' 'Orchestrator is up on port 8765.'; exit 0; }; \
		sleep 1; \
	done; \
	printf '%s\n' 'Orchestrator did not answer /api/health. See journalctl -u abr-orchestrator.'; exit 1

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

web/node_modules/.installed: web/package-lock.json web/package.json $(NODE_DEP)
	npm ci --prefix web
	touch $@

# Official Node binary, used only when the system Node is older than $(NODE_MAJOR).
.node/bin/node:
	@command -v curl >/dev/null || { printf '%s\n' 'curl is required to download Node $(NODE_MAJOR).'; exit 1; }
	mkdir -p .node
	os=$$(uname -s | tr '[:upper:]' '[:lower:]'); \
	case "$$os" in \
		darwin) plat=darwin ;; \
		linux) plat=linux ;; \
		*) printf '%s\n' "unsupported OS $$os"; exit 1 ;; \
	esac; \
	case "$$(uname -m)" in \
		x86_64) arch=x64 ;; \
		aarch64|arm64) arch=arm64 ;; \
		*) printf '%s\n' "unsupported arch $$(uname -m)"; exit 1 ;; \
	esac; \
	name=$$(curl -fsSL https://nodejs.org/dist/latest-v$(NODE_MAJOR).x/SHASUMS256.txt \
		| awk -v plat="$$plat" -v arch="$$arch" '$$2 ~ ("-" plat "-" arch ".tar.gz$$") { print $$2; exit }'); \
	test -n "$$name" || { printf '%s\n' "no Node $(NODE_MAJOR) build for $$plat-$$arch"; exit 1; }; \
	printf '%s\n' "System Node is older than $(NODE_MAJOR). Downloading $$name"; \
	curl -fsSL "https://nodejs.org/dist/latest-v$(NODE_MAJOR).x/$$name" | tar -xz -C .node; \
	ln -sfn "$${name%.tar.gz}/bin" .node/bin
