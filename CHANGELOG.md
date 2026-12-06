# Changelog

All notable changes to this project are documented here. Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows SemVer. No remote/license selected yet.

## [Unreleased]

### Added

- 质量体系 v2：`docs/quality/health-framework-v2.md` 定义 Gate / Quality Confidence / Production Evidence / Blind Spots（L0–L5、E0–E4、反 Goodhart），并新增指标目录、ISO/IEC 25010 质量属性场景与 18 项盲区清单。
- 可执行证据链：mutmut 变异测试（73.6%，313 killed / 112 survived）、Hypothesis 性质测试、OpenAPI 契约测试、故障注入、性能冒烟（p50/p95/吞吐）、依赖许可证清单、备份恢复逐表校验和、check-the-checker（7/7 注入缺陷被捕获）、同仓库独立复核（18 项复算 0 mismatch）。
- `scripts/run_mutation.py`、`performance_smoke.py`、`license_inventory.py`、`backup_restore_check.py`、`check_the_checker.py`、`independent_review.py`；`make health-full/mutation/check-checker/review/performance/backup-verify/license`。
- 健康快照升级为 `langlab-health/v2`：16 项 Gate、置信度维度与上限、生产证据、盲区、ISO 质量属性、分层证据与趋势；看板顶部改为 Gate/Confidence/Production Evidence/Blind Spots，不再输出单一总分。
- 治理基线：产品愿景/PRD/路线图/风险登记；架构总览、API 约定、安全架构、STRIDE 威胁模型；ADR 0002–0007。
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
