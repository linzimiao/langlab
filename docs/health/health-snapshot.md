# LangLab Health Snapshot

- Generated: `2026-12-06T03:17:23Z`
- Score: **62/100** (checks 54, findings 82, baseline 37)
- Status: `fail`

| Check | Weight | Status | Detail |
| --- | ---: | --- | --- |
| 文档完整性 / Docs | 8 | pass | 38 required documents present |
| 静态检查 / Lint | 8 | fail | ruff exit 1: I001 [*] Import block is un-sorted or un-formatted |
| 自动测试 / Tests | 16 | fail | pytest exit 1: 4 failed, 86 passed in 1.45s |
| 数据库与迁移 / Database | 10 | pass | verify.sql passed; 30 application tables; alembic 0001_baseline |
| API 冒烟 / API | 10 | fail | ModuleNotFoundError: No module named 'api' |
| 密钥扫描 / Secrets | 8 | pass | scanned 99 file(s); findings: 0 |
| 依赖漏洞 / Dependencies | 8 | pass | no known vulnerabilities across 23 dependencies |
| 文件台账 / Manifest | 8 | pass | 277 entries, sizes/checksums verified, no unregistered tracked files |
| 版本库状态 / Git | 6 | fail | not a Git repository |
| 工程骨架 / Structure | 6 | pass | 19 engineering files and CI/pre-commit/compose wiring present |
| 安全基线 / Security | 6 | fail | ModuleNotFoundError: No module named 'api' |
| 数据质量 / Data | 6 | pass | 66 cues / 701 occurrences / 275 words / 13 pauses; timing and FTS invariants hold |

Findings: 24 fixed, 2 blocked, 10 planned (weighted 82/100).

Run `make health` to refresh this snapshot and `docs/audit/project-audit.html`.
