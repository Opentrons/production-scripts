.DEFAULT_GOAL := help

HOST ?= 0.0.0.0
API_PORT ?= 8090
DEPLOY_API_PORT ?= 18090
WEB_PORT ?= 8091
WEB_HTTP_PORT ?= 80
WEB_HTTPS_PORT ?= 443
DATA_CENTER_HTTP_PORT ?= 8090
DATA_CENTER_ALLOWED_CIDRS ?= 192.168.6.0/24,192.168.7.0/24,192.168.8.0/24
SERVER_NAME ?= _
SSL_CERTIFICATE ?=
SSL_CERTIFICATE_KEY ?=
REMOTE_HOST ?= 192.168.6.55
REMOTE_USER ?= root
REMOTE_PASSWORD ?= root
REMOTE_SSH_PORT ?= 22
REMOTE_ROOT ?= /opt/production-platform
REMOTE_UV_BIN ?= /root/.local/bin/uv
REMOTE_SSL_CERTIFICATE ?= /etc/ssl/production-platform/production-platform.crt
REMOTE_SSL_CERTIFICATE_KEY ?= /etc/ssl/production-platform/production-platform.key
DURO_API_KEY_PATH ?= $(CURDIR)/apps/backend/auth-files/duro-api-key.txt
REMOTE_DURO_API_KEY_PATH ?= /configs/duro-api-key.txt
AI_ABR_PORT ?= 8765
AI_ABR_BASE_PATH ?= /ai-abr/
STAGING_HTTP_PORT ?= 8780
STAGING_ROBOT_IP ?=
STAGING_ROBOT_IPS ?=
STAGING_SSH_DIR ?=
STAGING_COMPOSE = STAGING_HTTP_PORT=$(STAGING_HTTP_PORT) $(if $(STAGING_SSH_DIR),STAGING_SSH_DIR=$(STAGING_SSH_DIR)) docker compose -f deploy/staging/docker-compose.yml
MONGO_IMAGE ?= mongo:7
MONGO_CONTAINER ?= production-platform-mongodb
MONGO_PORT ?= 27017

.PHONY: help sync dev dev-stop-ports mongo-dev mongo-stop backend-dev backend-prod backend-test backend-health web-install web-dev web-build ai-abr-web-install ai-abr-web-build staging-up staging-test staging-logs staging-down hardware hardware-test hardware-build high-voltage test build deploy-backend deploy-web deploy-remote deploy_remote deploy-ai-abr

help:
	@echo "Production Scripts targets:"
	@echo "  make sync             Install both Python applications"
	@echo "  make dev              Restart occupied dev ports and start backend + web"
	@echo "  make mongo-dev        Start the loopback-only development MongoDB container"
	@echo "  make mongo-stop       Stop the development MongoDB container"
	@echo "  make backend-dev      Start FastAPI with reload"
	@echo "  make backend-prod     Start FastAPI"
	@echo "  make backend-test     Run backend tests"
	@echo "  make backend-health   Check the backend root endpoint"
	@echo "  make web-install      Install web dependencies"
	@echo "  make web-dev          Start the Vue application"
	@echo "  make web-build        Build the Vue application"
	@echo "  make hardware         Start the hardware application"
	@echo "  make hardware-test    Run hardware tests"
	@echo "  make hardware-build   Build the hardware executable"
	@echo "  make high-voltage     Run the high-voltage tool"
	@echo "  make test             Run backend and hardware tests"
	@echo "  make build            Build web and hardware executable"
	@echo "  make deploy-backend   Install/restart the backend service"
	@echo "  make deploy-web       Build/configure the nginx site"
	@echo "  make ai-abr-web-build Build the AI-ABR frontend with base $(AI_ABR_BASE_PATH)"
	@echo "  make staging-up       Build AI-ABR, boot staging, then smoke-test (pass STAGING_ROBOT_IP=\"ip1 ip2\" to ask the agent about robots)"
	@echo "  make staging-test     Smoke-test staging: sandbox, chatbot, and robots listed in STAGING_ROBOT_IP"
	@echo "  make staging-logs     Follow staging logs"
	@echo "  make staging-down     Stop staging and delete its state"
	@echo "  make deploy-remote    Build and deploy web/backend/AI-ABR to $(REMOTE_HOST)"
	@echo "  make deploy_remote    Alias for deploy-remote (production profile)"
	@echo "  make deploy-ai-abr    Build and deploy only AI-ABR + nginx /ai-abr/ to $(REMOTE_HOST)"

sync:
	uv sync --all-packages

dev-stop-ports:
	@command -v lsof >/dev/null 2>&1 || { echo "Error: lsof is required to free dev ports"; exit 1; }
	@for port in $(API_PORT) $(WEB_PORT); do \
		pids=$$(lsof -tiTCP:$$port -sTCP:LISTEN 2>/dev/null | sort -u); \
		if [ -n "$$pids" ]; then \
			echo "Stopping process(es) listening on port $$port: $$(echo $$pids | tr '\n' ' ')"; \
			kill -TERM $$pids 2>/dev/null || true; \
			sleep 1; \
			remaining=$$(lsof -tiTCP:$$port -sTCP:LISTEN 2>/dev/null | sort -u); \
			if [ -n "$$remaining" ]; then \
				echo "Force stopping process(es) still listening on port $$port: $$(echo $$remaining | tr '\n' ' ')"; \
				kill -KILL $$remaining 2>/dev/null || true; \
			fi; \
		fi; \
	done

dev: dev-stop-ports
	$(MAKE) -j2 backend-dev web-dev

mongo-dev:
	@command -v docker >/dev/null 2>&1 || { echo "Error: Docker is required for the local MongoDB container"; exit 1; }
	@if docker container inspect "$(MONGO_CONTAINER)" >/dev/null 2>&1; then \
		docker start "$(MONGO_CONTAINER)" >/dev/null; \
	else \
		docker run -d \
			--name "$(MONGO_CONTAINER)" \
			--restart unless-stopped \
			-p "127.0.0.1:$(MONGO_PORT):27017" \
			-v production-platform-mongodb:/data/db \
			"$(MONGO_IMAGE)" >/dev/null; \
	fi
	@attempt=0; \
	until docker exec "$(MONGO_CONTAINER)" mongosh --quiet --eval 'db.adminCommand({ ping: 1 }).ok' >/dev/null 2>&1; do \
		attempt=$$((attempt + 1)); \
		if [ "$$attempt" -ge 30 ]; then \
			echo "Error: MongoDB did not become ready within 30 seconds"; \
			exit 1; \
		fi; \
		sleep 1; \
	done
	@echo "MongoDB is ready at mongodb://127.0.0.1:$(MONGO_PORT)"

mongo-stop:
	@if docker container inspect "$(MONGO_CONTAINER)" >/dev/null 2>&1; then \
		docker stop "$(MONGO_CONTAINER)" >/dev/null; \
		echo "MongoDB container stopped; the data volume was retained"; \
	else \
		echo "MongoDB container is not present"; \
	fi

backend-dev:
	PRODUCTION_PLATFORM_RUN_ENV=dev uv run --package production-backend uvicorn app:app --host $(HOST) --port $(API_PORT) --reload --reload-dir apps/backend/src

backend-prod:
	PRODUCTION_PLATFORM_RUN_ENV=server uv run --package production-backend uvicorn app:app --host $(HOST) --port $(API_PORT)

backend-test:
	uv run --package production-backend pytest -q apps/backend/tests

backend-health:
	curl -fsS http://127.0.0.1:$(API_PORT)/

web-install:
	cd apps/web-ui && npm ci

web-dev:
	cd apps/web-ui && npm run dev -- --host $(HOST) --port $(WEB_PORT)

web-build:
	cd apps/web-ui && npm run build

ai-abr-web-install:
	cd apps/ai-abr/web && npm ci

ai-abr-web-build:
	cd apps/ai-abr/web && npm ci && VITE_BASE_PATH=$(AI_ABR_BASE_PATH) npm run build

hardware:
	$(MAKE) -C apps/hardwares run

hardware-test:
	$(MAKE) -C apps/hardwares test

hardware-build:
	$(MAKE) -C apps/hardwares build

high-voltage:
	uv run --package productions-hardwares python -m tools.high_voltage_test.main

test: backend-test hardware-test

build: web-build hardware-build

deploy-backend:
	sudo API_PORT=$(API_PORT) bash deploy/backend.sh

deploy-web:
	sudo API_PORT=$(API_PORT) WEB_HTTP_PORT=$(WEB_HTTP_PORT) WEB_HTTPS_PORT=$(WEB_HTTPS_PORT) SERVER_NAME=$(SERVER_NAME) SSL_CERTIFICATE=$(SSL_CERTIFICATE) SSL_CERTIFICATE_KEY=$(SSL_CERTIFICATE_KEY) AI_ABR_PORT=$(AI_ABR_PORT) bash deploy/web.sh

deploy_remote: deploy-remote

deploy-remote: web-build ai-abr-web-build
	REMOTE_HOST="$(REMOTE_HOST)" \
	REMOTE_USER="$(REMOTE_USER)" \
	REMOTE_PASSWORD="$(REMOTE_PASSWORD)" \
	REMOTE_SSH_PORT="$(REMOTE_SSH_PORT)" \
	REMOTE_ROOT="$(REMOTE_ROOT)" \
	REMOTE_UV_BIN="$(REMOTE_UV_BIN)" \
	API_PORT="$(DEPLOY_API_PORT)" \
	WEB_HTTP_PORT="$(WEB_HTTP_PORT)" \
	WEB_HTTPS_PORT="$(WEB_HTTPS_PORT)" \
	DATA_CENTER_HTTP_PORT="$(DATA_CENTER_HTTP_PORT)" \
	DATA_CENTER_ALLOWED_CIDRS="$(DATA_CENTER_ALLOWED_CIDRS)" \
	SERVER_NAME="$(SERVER_NAME)" \
	SSL_CERTIFICATE="$(REMOTE_SSL_CERTIFICATE)" \
	SSL_CERTIFICATE_KEY="$(REMOTE_SSL_CERTIFICATE_KEY)" \
	DURO_API_KEY_PATH="$(DURO_API_KEY_PATH)" \
	REMOTE_DURO_API_KEY_PATH="$(REMOTE_DURO_API_KEY_PATH)" \
	AI_ABR_PORT="$(AI_ABR_PORT)" \
	AI_ABR_BASE_PATH="$(AI_ABR_BASE_PATH)" \
	bash deploy/remote.sh

deploy-ai-abr: ai-abr-web-build
	REMOTE_HOST="$(REMOTE_HOST)" \
	REMOTE_USER="$(REMOTE_USER)" \
	REMOTE_PASSWORD="$(REMOTE_PASSWORD)" \
	REMOTE_SSH_PORT="$(REMOTE_SSH_PORT)" \
	REMOTE_ROOT="$(REMOTE_ROOT)" \
	REMOTE_UV_BIN="$(REMOTE_UV_BIN)" \
	API_PORT="$(DEPLOY_API_PORT)" \
	WEB_HTTP_PORT="$(WEB_HTTP_PORT)" \
	WEB_HTTPS_PORT="$(WEB_HTTPS_PORT)" \
	DATA_CENTER_HTTP_PORT="$(DATA_CENTER_HTTP_PORT)" \
	DATA_CENTER_ALLOWED_CIDRS="$(DATA_CENTER_ALLOWED_CIDRS)" \
	SERVER_NAME="$(SERVER_NAME)" \
	SSL_CERTIFICATE="$(REMOTE_SSL_CERTIFICATE)" \
	SSL_CERTIFICATE_KEY="$(REMOTE_SSL_CERTIFICATE_KEY)" \
	AI_ABR_PORT="$(AI_ABR_PORT)" \
	AI_ABR_BASE_PATH="$(AI_ABR_BASE_PATH)" \
	bash deploy/remote-ai-abr.sh

# Local staging: runs deploy/ai-abr.sh and the production /ai-abr/ nginx block in Docker.
# Always smoke-tests after boot. Pass robot IPs so the agent asks about each one live:
#   STAGING_ROBOT_IP="10.14.19.188 10.14.19.159" make staging-up
staging-up: ai-abr-web-build
	$(STAGING_COMPOSE) up --build --detach --wait || { $(STAGING_COMPOSE) logs --tail=80; exit 1; }
	@echo "AI-ABR staging is up: http://localhost:$(STAGING_HTTP_PORT)/ai-abr/"
	@$(MAKE) staging-test

staging-test:
	$(STAGING_COMPOSE) exec -T -e STAGING_ROBOT_IP="$(STAGING_ROBOT_IP)" -e STAGING_ROBOT_IPS="$(STAGING_ROBOT_IPS)" staging smoke.sh

staging-logs:
	$(STAGING_COMPOSE) logs --follow --tail=100

staging-down:
	$(STAGING_COMPOSE) down --volumes
