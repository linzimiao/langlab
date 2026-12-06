# Changelog

All notable changes to this project are documented here. Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows SemVer. No remote/license selected yet.

## [Unreleased]

### Added

- Governance baseline: product vision/PRD/roadmap/risk register; architecture overview, API conventions, security architecture, STRIDE threat model; ADR 0002–0007.
- Engineering skeleton: `pyproject.toml`, pinned `requirements*.txt`, `Makefile`, `.env.example`, `.editorconfig`, `.gitattributes`, pre-commit, GitHub Actions CI.
- Alembic baseline migration `0001` (30 tables/views/triggers), stamp path for existing databases.
- pytest suite: API smoke/contracts, DB constraints/immutable ledger, data-quality baselines, governance/MANIFEST checks.
- `scripts/healthcheck.py` (12 checks, score, history, non-zero exit), `scripts/scan_secrets.py`, audit dashboard + docs portal generation.
- Health snapshot contract (`docs/health/health-snapshot.json`), dashboard auto-refresh after `make health`, and the same `make health` gate in CI.
- MANIFEST expanded to all 109 platform files (governance docs, engineering config, tests, migrations, seed data, generated evidence); ledger validation now covers scope totals, sizes/checksums and untracked-file drift.
- Operations baseline: Docker Compose PG16+pgvector, backup/restore scripts, runbook, observability, incident response.
- Process baseline: Definition of Done, code review checklist, change management, onboarding; CONTRIBUTING/SECURITY/issue/PR templates.
- Legal/compliance checklist placeholder (no license selected; no legal advice).
- Audit report (`docs/audit/2026-12-06-project-audit.md`), remediation plan, machine-readable findings, health snapshots.

### Changed

- README rewritten as project entry (no hard-coded drifting counts).
- API split: Pydantic models → `api/schemas.py`; settings → `api/settings.py`; security middleware → `api/security.py`; `api/main.py` reduced below 800 lines.
- API hardening: request ID, security headers, 1 MiB body limit, in-process rate limit, sanitized 503; no internal exception strings.
- `.gitignore` expanded for backups/health artifacts/sensitive temp files; media/model/cache remain untracked.

### Security

- Secret scan + pre-commit; sensitive cookies/URLs/playurl/view remain ignored and only marked, not deleted.
- Dependency pinning + pip-audit policy/SLA; CI least-privilege defaults.
- Known blocked: authentication/authorization/RLS, license/legal texts, production deployment target.

### Fixed

- README file-count drift; missing docs map; missing migration/test/CI/backup/runbook baseline.
- Health endpoint no longer leaks database exception details.
- Direct `pytest` now resolves the `api` package via `pythonpath`; `make verify` reports the selected subset instead of a misleading whole-project score.
- Backup + restore drill executed locally: custom-format dump, sha256 verified, temporary restore passed `db/verify.sql`.

## [0.1.0] - 2026-12-06

### Added

- Segment 01 corpus: 30-table PostgreSQL schema, deterministic seed, `verify.sql`, FastAPI read API + demo writes, OpenAPI, ERD, data console.
- File governance v0.1: MANIFEST/ledger/lifecycle/ADR 0001/disposition.
- Single-file interactive prototype (7.26 MB, embedded media, no external requests).

### Notes

- Original video `src/video_raw.m4s` missing; temp `work/proto_media.mp4` pending deletion.
- No authentication, no license, no production deployment at this version.
