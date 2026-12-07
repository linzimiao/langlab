# LangLab Health Snapshot v2

- Generated: `2026-12-07T22:49:31Z`
- Gate: **PASS** (16/16 gate checks passed)
- Quality Confidence: **49/100 · Medium** (raw 75.5, cap 49) — evidence confidence, not product quality
- Production Evidence: **NONE** (E4=0)
- Known Blind Spots: **18**

## Gate checks

| Check | Layer | Status | Detail |
| --- | --- | --- | --- |
| 文档完整性 / Docs | L0 | pass | 48 required documents present |
| 静态检查 / Lint | L0 | pass | All checks passed! |
| 全量测试 / Tests | L0 | pass | 258 tests passed; coverage 85.8% (reference) |
| 性质/契约/故障测试 / Behavior | L1 | pass | property/contract/fault/seed suites passed |
| 数据库与迁移 / Database | L0 | pass | verify.sql passed; 107 tables / 12 views / 9 schemas; head 0016_envelope_lexicon |
| API 冒烟 / API | L0 | pass | health, auth 401, videos, cues, search, listening player, 5 domains, 28 knowledge entries, 404 envelope OK |
| 密钥扫描 / Secrets | L0 | pass | scanned 631 file(s); findings: 0 |
| 文件台账 / Manifest | L0 | pass | 746 entries (704 hashes), scope totals, no unregistered tracked files |
| 工程骨架 / Structure | L0 | pass | 26 engineering files and CI/pre-commit/compose wiring present |
| 安全基线 / Security | L0 | pass | headers, request id, error envelope, 1 MiB body cap verified |
| 数据质量 / Data | L0 | pass | 66 cues / 701 occurrences / 275 words / 13 pauses; timing and FTS invariants hold |
| 性能预算 / Performance | L2 | pass | 5 endpoints; worst p95 12.7 ms; min throughput 69.9 rps (local) |
| 备份恢复 / Backup | L2 | pass | 107 tables / 12 views / 9 schemas / 15857 rows restored; checksums match; RTO 1.87s |
| 变异测试 / Mutation | L1/L5 | pass | 67.7% (294 killed / 140 survived; threshold 60.0%) |
| 检查检查器 / Check-the-checker | L5 | pass | baseline healthy; 7/7 injected defects detected |
| 独立复核 / Independent review | L5 | pass | 16 checks; 0 mismatch(es); independence=scripted same-repo |

## Evidence

| Evidence | Status | Value |
| --- | --- | --- |
| tests | pass | 258 tests |
| behavior | pass |  |
| database | pass |  |
| api | pass |  |
| secrets | pass |  |
| dependencies | pass |  |
| manifest | pass |  |
| git | pass |  |
| structure | pass |  |
| security_headers | pass |  |
| data | pass |  |
| performance | pass | 5 endpoints |
| backup_restore | pass | 107 tables / 15857 rows |
| mutation | 67.7 | 294 killed / 140 survived |
| licenses | pass |  |
| check_the_checker | pass | 7/7 detected |
| independent_review | pass |  |

## Known blind spots

| ID | Area | Evidence | Risk |
| --- | --- | --- | --- |
| BS-01 | 真实用户与可用性 | E0 | 产品可能“技术上正确但没人会用” |
| BS-02 | 学习效果 | E0 | 无法证明产品真的提升学习 |
| BS-03 | 生产负载与容量 | E0 | 生产可能超时、内存增长、连接池耗尽 |
| BS-04 | 生产可用性与 SLO | E0 | 无法发现真实故障，无法计算错误预算 |
| BS-05 | 认证与多用户隔离 | E2 | 绕过 API 或应用层遗漏导致越权 |
| BS-06 | 许可证与再分发 | E1 | 侵权、下架、无法公开分发 |
| BS-07 | 隐私与 PII | E0 | 内测收集 PII 后无法合规处理 |
| BS-08 | LLM 输出质量与安全 | E0 | 幻觉、偏见、提示注入、成本失控 |
| BS-09 | 灾难恢复/异地/加密 | E1 | 机器/磁盘丢失即数据丢失 |
| BS-10 | 依赖许可证兼容 | E1 | 分发时违反许可证 |
| BS-11 | 可访问性与国际化 | E0 | 部分用户无法使用 |
| BS-12 | 长期可维护性与 bus factor | E1 | 关键人离开后停摆 |
| BS-13 | 数据规模与多 Segment | E0 | 查询退化、模型/索引不适用 |
| BS-14 | 外部集成（邮件/OIDC/对象存储） | E1 | 登录邮件进垃圾箱、回调失败、对象丢失 |
| BS-15 | 对抗性安全测试 | E1 | 未知漏洞被利用 |
| BS-16 | 浏览器/移动兼容 | E1 | Safari/移动端布局/交互问题 |
| BS-17 | 供应链与构建可复现 | E1 | 依赖投毒、构建不可复现 |
| BS-18 | 生产备份 RPO/RTO | E0 | 真实故障时恢复不达标 |

Findings: 26 fixed, 1 blocked, 10 planned.

Run `make health` to refresh this snapshot and `docs/audit/project-audit.html`.
