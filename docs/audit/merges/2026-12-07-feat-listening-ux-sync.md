# Pre-merge evidence — feat/listening-ux-sync

- 执行时间（UTC）：20261207T002157Z
- 分支：`feat/listening-ux-sync`
- HEAD：`ebb0f0602f9b2b92b0d26616ac0e0d5c5d417af9` (ebb0f06) — chore(release): prepare v0.9.0
- merge-base：`fadb6dbd6a7c8555639a7a0f2bf776b6018e24d2`
- 范围： 71 files changed, 4927 insertions(+), 761 deletions(-)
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
- Tests：226 passed / 0 failed
- Coverage：86.2%
- Mutation：67.3%（292 killed / 142 survived；status pass）
- Findings：26 fixed / 1 blocked / 10 planned

## 日志摘要

### verify

```text
python3 scripts/healthcheck.py --only database
LangLab check subset: database
  [PASS] database     verify.sql passed; 35 application tables; 0011_onboarding_progress (head)
```

### lint

```text
python3 -m ruff check .
All checks passed!
```

### test

```text
........................................................................ [ 63%]
........................................................................ [ 95%]
..........                                                               [100%]
226 passed in 19.47s
```

### web-test

```text
      Tests  91 passed (91)
   Start at  00:22:18
   Duration  2.05s (transform 536ms, setup 0ms, collect 1.21s, tests 493ms, environment 1.70s, prepare 852ms)

```

### mutation

```text
python3 scripts/run_mutation.py
mutation: pass · score=67.3% (292 killed / 142 survived) threshold=60.0% · 12.2s
survivors sample: api.security.x_get_request_id__mutmut_3, api.security.x_get_request_id__mutmut_6, api.security.x_get_request_id__mutmut_9, api.security.xǁRateLimiterǁ__init____mutmut_1, api.security.xǁRateLimiterǁallow__mutmut_2
```

### health

```text
snapshot: docs/health/health-snapshot.json
python3 scripts/build_audit_dashboard.py
wrote docs/audit/project-audit.html (95,914 bytes)
wrote docs/index.html (65,959 bytes)
```

### secrets

```text
python3 scripts/scan_secrets.py
scanned 481 file(s); findings: 0
```

### build

```text
dist/index.html                   0.76 kB │ gzip:   0.51 kB
dist/assets/index-DnHk2jLj.css  127.70 kB │ gzip:  21.49 kB
dist/assets/index-mk--mzoQ.js   371.42 kB │ gzip: 119.09 kB
✓ built in 939ms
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
- 完整命令日志：`logs/pre-merge/20261207T002157Z-feat-listening-ux-sync`（gitignored）
