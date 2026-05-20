.PHONY: help install services-up services-down migrate seed dev test lint typecheck \
        backend ai worker-sync frontend admin mock-yii2 \
        switch deploy clean reset psql redis-cli logs format

# ============================================================
# Sammu Attendance System (SAS) — Developer Commands
# ============================================================

help: ## Show this help
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

# ─────────────────── SETUP ───────────────────

install: ## Install all dependencies (Python + Node)
	@echo "Installing Python deps..."
	@uv sync
	@echo "Installing Node deps..."
	@pnpm install
	@echo "Installing pre-commit hooks..."
	@pre-commit install --hook-type pre-commit --hook-type commit-msg --hook-type pre-push
	@echo "✓ Setup complete"

services-up: ## Start PostgreSQL + Redis + MinIO (Docker)
	@docker compose -f deploy/docker/docker-compose.yml up -d postgres redis minio
	@echo "Waiting for services..."
	@sleep 3
	@docker compose -f deploy/docker/docker-compose.yml ps

services-down: ## Stop Docker services
	@docker compose -f deploy/docker/docker-compose.yml down

migrate: ## Run database migrations
	@cd apps/backend && uv run alembic upgrade head

seed: ## Seed development data
	@cd apps/backend && uv run python scripts/seed_dev.py

# ─────────────────── DEVELOPMENT ───────────────────

dev: ## Run all services in dev mode (foreground; Ctrl-C stops all)
	@turbo run dev --parallel

backend: ## Run FastAPI backend only
	@cd apps/backend && uv run uvicorn main:app --reload --host 0.0.0.0 --port 8000

admin: ## Run Django admin only
	@cd apps/admin && uv run python manage.py runserver 0.0.0.0:8001

ai: ## Run AI worker (Celery)
	@cd apps/worker-ai && uv run celery -A celery_app worker --loglevel=info --queues=ai_gpu --concurrency=1

worker-sync: ## Run sync worker (Celery)
	@cd apps/worker-sync && uv run celery -A celery_app worker --loglevel=info --queues=sync,notifications --concurrency=10

beat: ## Run Celery beat (scheduler)
	@cd apps/backend && uv run celery -A celery_app beat --loglevel=info

frontend: ## Run Next.js frontend
	@pnpm --filter @sas/frontend dev

mock-yii2: ## Run mock Yii2 API server
	@uv run python tools/mock_yii2_server.py --port 9999

# ─────────────────── QUALITY ───────────────────

test: ## Run all tests (pytest + vitest)
	@echo "Running backend tests..."
	@cd apps/backend && uv run pytest --cov --cov-report=term-missing
	@echo "Running frontend tests..."
	@pnpm --filter @sas/frontend test
	@echo "✓ All tests passed"

test-backend: ## Run backend tests only
	@cd apps/backend && uv run pytest --cov

test-frontend: ## Run frontend tests only
	@pnpm --filter @sas/frontend test

test-e2e: ## Run Playwright E2E tests
	@pnpm --filter @sas/frontend exec playwright test

test-detection: ## Step 1: Face detection (CPU mode)
	@uv run --project apps/worker-ai python scripts/test_detection.py --cpu

test-detection-gpu: ## Step 1 (GPU mode — requires onnxruntime-gpu + CUDA wheels)
	@bash scripts/run_with_gpu.sh \
		/home/nsn/Workspace/sammu/attendance_project/.venv/bin/python \
		scripts/test_detection.py

benchmark-models: ## Compare buffalo_s / buffalo_m / buffalo_l / antelopev2 on test_data/
	@bash scripts/run_with_gpu.sh \
		/home/nsn/Workspace/sammu/attendance_project/.venv/bin/python \
		scripts/benchmark_models.py

test-recognition: ## Step 2: Full recognition pipeline (Phase 2 — pending)
	@echo "⚠ Step 2 (recognition) not yet wired. Run after test-detection."

lint: ## Run linters (ruff + eslint)
	@echo "Ruff (Python)..."
	@uv run ruff check .
	@echo "ESLint (TS)..."
	@pnpm exec eslint . --max-warnings 0
	@echo "✓ Lint clean"

format: ## Format code (ruff format + prettier)
	@uv run ruff format .
	@pnpm exec prettier --write "**/*.{ts,tsx,js,jsx,json,md,yml,yaml}"
	@echo "✓ Formatted"

typecheck: ## Run type checkers (mypy + tsc)
	@echo "MyPy..."
	@uv run mypy apps/
	@echo "TypeScript..."
	@pnpm exec tsc --noEmit
	@echo "✓ Type clean"

security: ## Run security scans (bandit + trivy)
	@uv run bandit -r apps/ -x tests/
	@trivy fs --severity HIGH,CRITICAL .

# ─────────────────── ENVIRONMENT ───────────────────

switch: ## Switch environment (ENV=dev|staging|production)
	@if [ -z "$(ENV)" ]; then echo "Usage: make switch ENV=dev|staging|production"; exit 1; fi
	@cp config/$(ENV).env .env
	@echo "✓ Switched to $(ENV) environment"

# ─────────────────── DEPLOY ───────────────────

deploy: ## Deploy (MODE=systemd|docker)
	@if [ -z "$(MODE)" ]; then echo "Usage: make deploy MODE=systemd|docker"; exit 1; fi
	@if [ "$(MODE)" = "systemd" ]; then \
		bash deploy/systemd/install.sh; \
	elif [ "$(MODE)" = "docker" ]; then \
		docker compose -f deploy/docker/docker-compose.prod.yml up -d; \
	else \
		echo "Unknown MODE: $(MODE)"; exit 1; \
	fi

# ─────────────────── UTILITIES ───────────────────

psql: ## Open PostgreSQL shell
	@docker compose -f deploy/docker/docker-compose.yml exec postgres psql -U sas_dev sas

redis-cli: ## Open Redis shell
	@docker compose -f deploy/docker/docker-compose.yml exec redis redis-cli

logs: ## Tail all logs
	@tail -f logs/*.log 2>/dev/null || echo "No logs yet"

clean: ## Clean build artifacts
	@find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name .ruff_cache -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name .mypy_cache -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name node_modules -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name .next -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name .turbo -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name dist -exec rm -rf {} + 2>/dev/null || true
	@echo "✓ Cleaned"

reset: services-down clean ## Full reset (stop services + clean)
	@echo "✓ Full reset complete"

openapi-codegen: ## Generate TypeScript types from OpenAPI spec
	@cd apps/backend && uv run python -c "from main import app; import json; print(json.dumps(app.openapi()))" > /tmp/openapi.json
	@pnpm --filter @sas/shared-types exec openapi-typescript /tmp/openapi.json -o src/api.ts
	@echo "✓ Types regenerated"

.DEFAULT_GOAL := help
