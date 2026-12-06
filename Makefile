SHELL := /bin/bash
PYTHON ?= python3
PIP := $(PYTHON) -m pip
DATABASE_URL ?= postgresql:///langlab
TEST_DATABASE_URL ?= postgresql:///langlab_test
API_HOST ?= 127.0.0.1
API_PORT ?= 8000
MEDIA_LAB ?= ../media-lab
export DATABASE_URL
export TEST_DATABASE_URL
export API_HOST
export API_PORT

.DEFAULT_GOAL := help
.PHONY: help setup db-create migrate seed seed-listening seed-domains seed-reading seed-guidance seed-writing seed-language demo-media verify test test-api test-db lint format run health health-full mutation dashboard check-checker review performance backup-verify license secrets backup restore-check build-ledger web-setup web-dev web-build web-test ci

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z_-]+:.*## / {printf "  %-16s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

setup: ## Install pinned runtime + dev dependencies
	$(PIP) install --disable-pip-version-check -r requirements-dev.txt

db-create: ## Create the local langlab database if it does not exist
	@psql "$$DATABASE_URL" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='langlab'" | grep -q 1 || createdb langlab

migrate: ## Apply Alembic migrations (0001 baseline + 0002 auth + 0003 four domains)
	$(PYTHON) -m alembic upgrade head

seed: ## Load Segment 01 corpus + listening alignment + reading/writing/guidance/language demo data
	$(PYTHON) db/seed_seg01.py
	$(PYTHON) db/seed_listening.py
	$(PYTHON) db/seed_domains.py
	$(PYTHON) scripts/reading_pipeline.py
	$(PYTHON) scripts/seed_guidance.py
	$(PYTHON) scripts/seed_writing.py
	$(PYTHON) scripts/seed_language.py

seed-listening: ## Build preview + word/chunk/sentence/phenomenon anchors for Segment 01
	$(PYTHON) db/seed_listening.py

seed-domains: ## Seed one reading passage and one writing prompt from Segment 01
	$(PYTHON) db/seed_domains.py

seed-reading: ## Generate (or refresh) the three-layer reading document for Segment 01
	$(PYTHON) scripts/reading_pipeline.py

seed-guidance: ## Upsert the 28-entry guidance knowledge base for Segment 01
	$(PYTHON) scripts/seed_guidance.py

seed-writing: ## Upsert the rule-built writing tasks for the demo content
	$(PYTHON) scripts/seed_writing.py

seed-language: ## Upsert language packs, UI messages, adapters and content tags
	$(PYTHON) scripts/seed_language.py

demo-media: ## Copy local demo audio/video/poster into web/public/media (not committed)
	mkdir -p web/public/media/demo/seg01
	cp "$(MEDIA_LAB)/audio/seg01_16k_mono.wav" web/public/media/demo/seg01/
	cp "$(MEDIA_LAB)/work/proto_media.mp4" web/public/media/demo/seg01/
	cp "$(MEDIA_LAB)/work/poster.jpg" web/public/media/demo/seg01/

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

web-setup: ## Install frontend dependencies
	cd web && npm install

web-dev: ## Start the Vite dev server (proxies /api and /media to :8000)
	cd web && npm run dev

web-build: ## Type-check and build the frontend
	cd web && npm run build

web-test: ## Run frontend unit tests
	cd web && npm test

ci: ## CI-equivalent local gate (migrate/seed/lint/test/health-full)
	$(MAKE) migrate
	$(MAKE) seed
	$(MAKE) lint
	$(MAKE) test
	$(MAKE) health-full
