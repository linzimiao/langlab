SHELL := /bin/bash
PYTHON ?= python3
PIP := $(PYTHON) -m pip
DATABASE_URL ?= postgresql:///langlab
TEST_DATABASE_URL ?= postgresql:///langlab_test
API_HOST ?= 127.0.0.1
API_PORT ?= 8000
export DATABASE_URL
export TEST_DATABASE_URL
export API_HOST
export API_PORT

.DEFAULT_GOAL := help
.PHONY: help setup db-create migrate seed verify test test-api test-db lint format run health health-full mutation dashboard check-checker review performance backup-verify license secrets backup restore-check build-ledger ci

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z_-]+:.*## / {printf "  %-16s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

setup: ## Install pinned runtime + dev dependencies
	$(PIP) install --disable-pip-version-check -r requirements-dev.txt

db-create: ## Create the local langlab database if it does not exist
	@psql "$$DATABASE_URL" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='langlab'" | grep -q 1 || createdb langlab

migrate: ## Apply Alembic migrations (0001 baseline + 0002 auth = 35 tables)
	$(PYTHON) -m alembic upgrade head

seed: ## Load Segment 01 data (idempotent)
	$(PYTHON) db/seed_seg01.py

verify: ## Verify DB counts/constraints/FTS and migration state
	$(PYTHON) scripts/healthcheck.py --only database

test: ## Run the full pytest suite
	$(PYTHON) -m pytest -q

test-api: ## Run API tests only
	$(PYTHON) -m pytest -q -m api

test-db: ## Run database/constraint tests only
	$(PYTHON) -m pytest -q -m db

lint: ## Run ruff static checks
	$(PYTHON) -m ruff check .

format: ## Format Python with ruff (opt-in)
	$(PYTHON) -m ruff format .

run: ## Start the API with autoreload
	$(PYTHON) -m uvicorn api.main:app --host $(API_HOST) --port $(API_PORT) --reload

health: ## Gate + evidence (reuse fresh mutation report) + snapshot + dashboard
	$(PYTHON) scripts/run_mutation.py --if-stale
	$(PYTHON) scripts/healthcheck.py
	$(PYTHON) scripts/build_audit_dashboard.py

health-full: ## Force mutation testing, then full gate/evidence/snapshot/dashboard
	$(PYTHON) scripts/run_mutation.py
	$(PYTHON) scripts/healthcheck.py
	$(PYTHON) scripts/build_audit_dashboard.py

mutation: ## Run mutation testing on core modules and write docs/health/mutation.json
	$(PYTHON) scripts/run_mutation.py

check-checker: ## Inject known defects and require healthcheck to fail
	$(PYTHON) scripts/check_the_checker.py

review: ## Independently recompute snapshot/evidence claims and check dashboard payload
	$(PYTHON) scripts/independent_review.py

performance: ## Run local p50/p95/throughput smoke and write performance.json
	$(PYTHON) scripts/performance_smoke.py

backup-verify: ## Dump/restore with row and checksum parity
	$(PYTHON) scripts/backup_restore_check.py

license: ## Inventory dependency licenses (evidence, not legal advice)
	$(PYTHON) scripts/license_inventory.py

dashboard: ## Rebuild audit dashboard + docs portal from latest snapshot
	$(PYTHON) scripts/build_audit_dashboard.py

secrets: ## Scan tracked/untracked text files for secrets and sensitive names
	$(PYTHON) scripts/scan_secrets.py

backup: ## Dump the database to .backups/ with sha256
	./scripts/backup_db.sh

restore-check: ## Restore latest dump into a temporary DB and run verify.sql
	./scripts/restore_db.sh --check

build-ledger: ## Regenerate MANIFEST.md and file-ledger.html
	$(PYTHON) scripts/build_ledger.py

ci: ## CI-equivalent local gate (migrate/seed/lint/test/health-full)
	$(MAKE) migrate
	$(MAKE) seed
	$(MAKE) lint
	$(MAKE) test
	$(MAKE) health-full
