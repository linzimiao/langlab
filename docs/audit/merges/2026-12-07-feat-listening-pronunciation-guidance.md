# Pre-merge evidence — feat/listening-pronunciation-guidance

- 执行时间（UTC）：20261207T005531Z
- 分支：`feat/listening-pronunciation-guidance`
- HEAD：`ffaa71c1fdb1d7520e6217c478704ea1a64629a5` (ffaa71c) — feat(listening): add inline pronunciation and contextual hints
- merge-base：`dd412ec3140eb4ce8c2208ebc0ced87aab3e23ca`
- 范围： 41 files changed, 4404 insertions(+), 124 deletions(-)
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
- Tests：231 passed / 0 failed
- Coverage：86.3%
- Mutation：68.0%（295 killed / 139 survived；status pass）
- Findings：26 fixed / 1 blocked / 10 planned

## 日志摘要

### verify

```text
python3 scripts/healthcheck.py --only database
LangLab check subset: database
  [PASS] database     verify.sql passed; 35 application tables; 0012_hint_states (head)
```

### lint

```text
python3 -m ruff check .
All checks passed!
```

### test

```text
........................................................................ [ 62%]
........................................................................ [ 93%]
...............                                                          [100%]
231 passed in 19.60s
```

### web-test

```text
      Tests  107 passed (107)
   Start at  00:55:53
   Duration  2.67s (transform 644ms, setup 0ms, collect 1.40s, tests 647ms, environment 2.37s, prepare 1.04s)

```

### mutation

```text
python3 scripts/run_mutation.py
mutation: pass · score=68.0% (295 killed / 139 survived) threshold=60.0% · 402.9s
survivors sample: api.security.x_get_request_id__mutmut_3, api.security.x_get_request_id__mutmut_6, api.security.x_get_request_id__mutmut_9, api.security.xǁRateLimiterǁ__init____mutmut_1, api.security.xǁRateLimiterǁallow__mutmut_2
```

### health

```text
snapshot: docs/health/health-snapshot.json
python3 scripts/build_audit_dashboard.py
wrote docs/audit/project-audit.html (96,250 bytes)
wrote docs/index.html (66,295 bytes)
```

### secrets

```text
python3 scripts/scan_secrets.py
scanned 484 file(s); findings: 0
```

### build

```text
dist/index.html                   0.76 kB │ gzip:   0.51 kB
dist/assets/index-BDrSXTTM.css  138.10 kB │ gzip:  23.20 kB
dist/assets/index-DpEcN6Wz.js   387.13 kB │ gzip: 124.76 kB
✓ built in 1.02s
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
- 完整命令日志：`logs/pre-merge/20261207T005531Z-feat-listening-pronunciation-guidance`（gitignored）

## Phase 2B 功能验证

- Playwright/Chromium：`artifacts/phase2b/verification.json`，40/40 检查通过，0 失败；桌面 1440×900、移动 390×844。
- 句内发音与独立现象列表共用 `AlignmentUnit` 数据：展开句 102 个现象锚点全部存在，口语/标准形式 0 不匹配；语块行按 `word_occurrence_ids` 或时间重叠归并。
- 情境提示：首访、回看 3 次、低分、停滞 45 秒、媒体错误均能触发；`seen/dismissed/acted` 经 API 持久化，冷却与 3 次上限阻止重复；关闭后 6 小时内不自动重开。
- 设计 tokens：8pt 间距、字号阶梯、44px 触控、对比度 8.06 / 5.62 / 5.39；仅作用于听力页舞台、句子面板、按钮与提示浮层。
- 截图：`artifacts/phase2b/screenshots/01-desktop-hint-first-visit-low-score.png` … `10-mobile-pronunciation.png`。
- 未合并 master；未使用 5173 / 隧道 / 桌面浏览器；隔离 API 8012 与 Vite 5176 仅用于采集，完成后已停止。
