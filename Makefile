.PHONY: help install services-up services-down migrate seed \
        dev mock-yii2 \
        test lint format typecheck security \
        switch deploy deb zip binary \
        sqlite logs clean reset \
        test-detection test-detection-gpu benchmark-models

# ============================================================
# Sammu Attendance System (Attendance) — Developer Commands
# ============================================================

help: ## Show this help
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

# ─────────────────── SETUP ───────────────────

install: ## Install Python deps + pre-commit hooks
	@echo "Installing Python deps..."
	@cd apps/backend && uv sync
	@echo "Installing pre-commit hooks..."
	@pre-commit install --hook-type pre-commit --hook-type commit-msg --hook-type pre-push
	@echo "✓ Setup complete"

services-up: ## Create SQLite data directory
	@mkdir -p apps/backend/data
	@echo "SQLite data directory ready: apps/backend/data"

services-down: ## No-op (no external services to stop)
	@echo "No external services to stop (SQLite)"

migrate: ## Run database migrations
	@cd apps/backend && uv run alembic upgrade head

seed: ## Seed development data
	@cd apps/backend && uv run python scripts/seed_dev.py

# ─────────────────── DEVELOPMENT ───────────────────

VENV := $(shell pwd)/.venv
NVIDIA_LIBS := $(shell find $(VENV)/lib/python3.12/site-packages/nvidia -name "lib" -type d 2>/dev/null | tr '\n' ':')

dev: ## Run backend (camera + AI + sync, GPU CUDA, port 8080)
	@PYTHONPATH=$(shell pwd) LD_LIBRARY_PATH="$(NVIDIA_LIBS)$$LD_LIBRARY_PATH" \
	  $(VENV)/bin/python -m uvicorn apps.backend.main:app \
	  --host 0.0.0.0 --port 8080 --log-level info

mock-yii2: ## Run mock Yii2 API server (port 9999)
	@uv run --project apps/backend python tools/mock_yii2_server.py --port 9999

# ─────────────────── QUALITY ───────────────────

test: ## Run backend tests (pytest)
	@cd apps/backend && uv run pytest --cov --cov-report=term-missing

test-detection: ## Face detection smoke-test (CPU)
	@cd apps/backend && uv run python scripts/test_detection.py --cpu

test-detection-gpu: ## Face detection smoke-test (GPU)
	@bash scripts/run_with_gpu.sh apps/backend/.venv/bin/python scripts/test_detection.py

benchmark-models: ## Benchmark detection models on test_data/
	@bash scripts/run_with_gpu.sh apps/backend/.venv/bin/python scripts/benchmark_models.py

lint: ## Lint Python (ruff check)
	@uv run --project apps/backend ruff check apps/backend
	@echo "✓ Lint clean"

format: ## Format Python (ruff format)
	@uv run --project apps/backend ruff format apps/backend
	@echo "✓ Formatted"

typecheck: ## Type-check Python (mypy)
	@uv run --project apps/backend mypy apps/backend
	@echo "✓ Type clean"

security: ## Security scan (bandit)
	@uv run --project apps/backend bandit -r apps/backend -x apps/backend/tests
	@echo "✓ Security scan done"

# ─────────────────── ENVIRONMENT ───────────────────

switch: ## Switch environment: make switch ENV=dev|staging|production
	@if [ -z "$(ENV)" ]; then echo "Usage: make switch ENV=dev|staging|production"; exit 1; fi
	@cp config/$(ENV).env .env
	@echo "✓ Switched to $(ENV)"

# ─────────────────── DEPLOY ───────────────────

deb: ## Build .deb package: dist/sas_VERSION_amd64.deb
	@command -v dpkg-deb >/dev/null || { echo "dpkg-deb kerak: sudo apt install dpkg"; exit 1; }
	@VERSION=$$(grep '^version' apps/backend/pyproject.toml | grep -oP '"\K[^"]+') && \
	PKG="attendance_$${VERSION}_amd64" && \
	BUILD="dist/$$PKG" && \
	rm -rf "$$BUILD" && \
	mkdir -p "$$BUILD/DEBIAN" \
	         "$$BUILD/opt/attendance" \
	         "$$BUILD/lib/systemd/system" \
	         "$$BUILD/usr/share/doc/attendance" && \
	\
	cp deploy/deb/control   "$$BUILD/DEBIAN/control" && \
	cp deploy/deb/postinst  "$$BUILD/DEBIAN/postinst" && \
	cp deploy/deb/prerm     "$$BUILD/DEBIAN/prerm" && \
	cp deploy/deb/postrm    "$$BUILD/DEBIAN/postrm" && \
	chmod 755 "$$BUILD/DEBIAN/postinst" \
	          "$$BUILD/DEBIAN/prerm" \
	          "$$BUILD/DEBIAN/postrm" && \
	\
	rsync -a --delete \
	    --exclude=".git" \
	    --exclude="__pycache__" \
	    --exclude=".venv" \
	    --exclude=".env" \
	    --exclude="*.pyc" \
	    --exclude="dist/" \
	    --exclude="test_data/" \
	    --exclude="*.onnx" \
	    --exclude=".celery*" \
	    . "$$BUILD/opt/attendance/" && \
	\
	sed "s|/opt/attendance|/opt/attendance|g" \
	    deploy/systemd/attendance-api.service \
	    > "$$BUILD/lib/systemd/system/attendance-api.service" && \
	\
	sed -i "s|^Version:.*|Version: $$VERSION|" "$$BUILD/DEBIAN/control" && \
	\
	SIZE=$$(du -sk "$$BUILD/opt/attendance" | cut -f1) && \
	sed -i "s|^Installed-Size:.*||; /^Depends:/a Installed-Size: $$SIZE" \
	    "$$BUILD/DEBIAN/control" 2>/dev/null || true && \
	\
	dpkg-deb --build --root-owner-group "$$BUILD" "dist/$${PKG}.deb" && \
	echo "" && \
	echo "✓ dist/$${PKG}.deb tayyor" && \
	ls -lh "dist/$${PKG}.deb"

binary: ## Build standalone binary: dist/binary/attendance-server (PyInstaller onefile)
	@uv sync --all-packages --group dev --quiet
	@echo "Building binary (this takes ~3-8 min)..."
	@cd apps/backend && \
	    PYTHONPATH=. ../../.venv/bin/pyinstaller ../../deploy/binary/attendance.spec \
	    --distpath ../../dist/binary \
	    --workpath ../../dist/binary_build \
	    --noconfirm
	@chmod +x dist/binary/attendance-server 2>/dev/null || true
	@ln -sf dist/binary/attendance-server attendance-server 2>/dev/null || true
	@echo ""
	@echo "✓ Binary ready: dist/binary/attendance-server"
	@echo "  Run: ./attendance   (wrapper)  or  dist/binary/attendance-server"
	@ls -lh dist/binary/attendance-server 2>/dev/null || true

package: ## University delivery tarball (requires config/university.env + binary)
	@bash scripts/package_delivery.sh

zip: ## Package for university delivery: dist/attendance-YYYY-MM-DD.zip
	@VERSION=$$(date +%Y-%m-%d) && \
	mkdir -p dist && \
	zip -r "dist/attendance-$$VERSION.zip" . \
	    --exclude "*.git*" \
	    --exclude "*/__pycache__/*" \
	    --exclude "*/.venv/*" \
	    --exclude "*/*.pyc" \
	    --exclude "dist/*" \
	    --exclude ".env" \
	    --exclude "*.log" \
	    --exclude "test_data/*" \
	    --exclude "*.onnx" \
	    --exclude ".celery*" && \
	echo "✓ dist/attendance-$$VERSION.zip tayyor" && \
	ls -lh "dist/attendance-$$VERSION.zip"

deploy: ## Deploy via systemd: make deploy MODE=systemd
	@if [ -z "$(MODE)" ]; then echo "Usage: make deploy MODE=systemd"; exit 1; fi
	@if [ "$(MODE)" = "systemd" ]; then \
		sudo bash deploy/systemd/install.sh; \
	else \
		echo "Unknown MODE: $(MODE)"; exit 1; \
	fi

# ─────────────────── UTILITIES ───────────────────

sqlite: ## SQLite shell
	@sqlite3 apps/backend/data/attendance.sqlite3

logs: ## Tail systemd logs (production)
	@journalctl -fu attendance-api

clean: ## Clean Python build artifacts
	@find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name .ruff_cache -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name .mypy_cache -exec rm -rf {} + 2>/dev/null || true
	@echo "✓ Cleaned"

reset: services-down clean ## Stop services + clean all artifacts
	@echo "✓ Full reset complete"

.DEFAULT_GOAL := help
