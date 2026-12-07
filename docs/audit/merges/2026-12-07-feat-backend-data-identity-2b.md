# Pre-merge evidence — feat/backend-data-identity-2b

- 执行时间（UTC）：20261207T225442Z
- 分支：`feat/backend-data-identity-2b`
- HEAD：`0dada21370a1ffe6a28281f5ebc134a5efe18d94` (0dada21) — chore(release): prepare v0.11.0
- merge-base：`004f39eaa9a355cee16f1b88e70dfacfb2df21a8`
- 范围： 86 files changed, 7273 insertions(+), 963 deletions(-)
- 复核：self-review only (no second executor)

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
- Tests：259 passed / 0 failed
- Coverage：85.8%
- Mutation：67.7%（294 killed / 140 survived；status pass）
- Findings：26 fixed / 1 blocked / 10 planned

## 日志摘要

### verify

```text
python3 scripts/healthcheck.py --only database
LangLab check subset: database
  [PASS] database     verify.sql passed; 107 tables / 12 views / 9 schemas; head 0016_envelope_lexicon
```

### lint

```text
python3 -m ruff check .
All checks passed!
```

### test

```text
........................................................................ [ 55%]
........................................................................ [ 83%]
...........................................                              [100%]
259 passed in 24.12s
```

### web-test

```text
      Tests  107 passed (107)
   Start at  22:55:09
   Duration  2.76s (transform 579ms, setup 0ms, collect 1.43s, tests 699ms, environment 2.46s, prepare 978ms)

```

### mutation

```text
python3 scripts/run_mutation.py
mutation: pass · score=67.7% (294 killed / 140 survived) threshold=60.0% · 13.2s
survivors sample: api.security.x_get_request_id__mutmut_3, api.security.x_get_request_id__mutmut_6, api.security.x_get_request_id__mutmut_9, api.security.xǁRateLimiterǁ__init____mutmut_1, api.security.xǁRateLimiterǁallow__mutmut_2
```

### health

```text
snapshot: docs/health/health-snapshot.json
python3 scripts/build_audit_dashboard.py
wrote docs/audit/project-audit.html (97,945 bytes)
wrote docs/index.html (67,990 bytes)
```

### secrets

```text
python3 scripts/scan_secrets.py
scanned 633 file(s); findings: 0
```

### build

```text
dist/index.html                   0.76 kB │ gzip:   0.51 kB
dist/assets/index-BDrSXTTM.css  138.10 kB │ gzip:  23.20 kB
dist/assets/index-C440Qlbz.js   387.11 kB │ gzip: 124.69 kB
✓ built in 1.04s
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
- 完整命令日志：`logs/pre-merge/20261207T225442Z-feat-backend-data-identity-2b`（gitignored）
