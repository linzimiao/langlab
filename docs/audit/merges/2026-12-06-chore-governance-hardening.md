# Pre-merge evidence — chore/governance-hardening

- 执行时间（UTC）：20261206T220655Z
- 分支：`chore/governance-hardening`
- HEAD：`5db8072c95f9f29c487d4f3cb3c7b39fd4041918` (5db8072) — chore(governance): harden merge gate, mutation integrity, and release 0.7.0
- merge-base：`d8a9442983e0296eed5bf5fbdceca831ff3b01dd`
- 范围： 38 files changed, 1527 insertions(+), 340 deletions(-)
- 复核：Coding Helper (self-review only; no second executor)

## Gate 结果

| 步骤 | 命令 | 退出码 |
| --- | --- | ---: |
| verify | `make verify` | 0 |
| lint | `make lint` | 0 |
| test | `make test` | 0 |
| web-test | `make web-test` | 0 |
| mutation | `make mutation` | 0 |
| health | `make health` | 0 |
| secrets | `make secrets` | 0 |
| build | `make web-build` | 0 |

**结论：PASS — allowed to merge（8/8 门禁通过）。**

## 关键数字

- Health Gate：PASS 16/16
- Confidence：49/100 Medium（raw 75.5）
- Production Evidence：NONE
- Tests：218 passed / 0 failed
- Coverage：86.0%
- Mutation：67.5%（293 killed / 141 survived；status pass）
- Findings：26 fixed / 1 blocked / 10 planned

## 日志摘要

### verify

```text
python3 scripts/healthcheck.py --only database
LangLab check subset: database
  [PASS] database     verify.sql passed; 35 application tables; 0010_language_foundation (head)
```

### lint

```text
python3 -m ruff check .
All checks passed!
```

### test

```text
........................................................................ [ 66%]
........................................................................ [ 99%]
..                                                                       [100%]
218 passed in 19.25s
```

### web-test

```text
      Tests  58 passed (58)
   Start at  22:07:17
   Duration  961ms (transform 420ms, setup 0ms, collect 709ms, tests 110ms, environment 1ms, prepare 493ms)

```

### mutation

```text
python3 scripts/run_mutation.py
mutation: pass · score=67.5% (293 killed / 141 survived) threshold=60.0% · 12.1s
survivors sample: api.security.x_get_request_id__mutmut_3, api.security.x_get_request_id__mutmut_6, api.security.x_get_request_id__mutmut_9, api.security.xǁRateLimiterǁ__init____mutmut_1, api.security.xǁRateLimiterǁallow__mutmut_2
```

### health

```text
snapshot: docs/health/health-snapshot.json
python3 scripts/build_audit_dashboard.py
wrote docs/audit/project-audit.html (95,177 bytes)
wrote docs/index.html (65,222 bytes)
```

### secrets

```text
python3 scripts/scan_secrets.py
scanned 533 file(s); findings: 0
```

### build

```text
dist/index.html                   0.76 kB │ gzip:   0.51 kB
dist/assets/index-LMc2ToTv.css  109.03 kB │ gzip:  18.70 kB
dist/assets/index-CnyyvtVM.js   350.16 kB │ gzip: 111.96 kB
✓ built in 904ms
```

## 门禁后的工作树

```text
 M docs/audit/project-audit.html
 M docs/health/backup-restore.json
 M docs/health/check-the-checker.json
 M docs/health/coverage.json
 M docs/health/health-snapshot.json
 M docs/health/health-snapshot.md
 M docs/health/independent-review.json
 M docs/health/license-inventory.json
 M docs/health/mutation.json
 M docs/health/performance.json
 M docs/health/pytest.xml
 M docs/index.html
```

> 允许的变更：`docs/health/` 生成物与本次证据文件；提交前更新 MANIFEST。

## 证据文件

- `docs/health/health-snapshot.json` / `.md`
- `docs/health/pytest.xml`
- `docs/health/coverage.json`
- `docs/health/mutation.json`
- 完整命令日志：`logs/pre-merge/20261206T220655Z-chore-governance-hardening`（gitignored）
