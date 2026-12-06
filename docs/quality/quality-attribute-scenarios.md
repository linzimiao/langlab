# 质量属性场景（ISO/IEC 25010）

> 状态：v2.0 · 2026-12-06 · 负责人角色：工程负责人（质量）
> 方法：每个场景用“刺激—响应—度量—验收”描述可观察行为；状态只能是 **Verified / Partial / Not verifiable**。
> 当前环境：本地单机、PostgreSQL 14.24（目标 16）、合成 Segment 01 数据、无生产流量。所有 `Verified` 默认只代表 **E2 本地可复现**，不代表生产。

## 1. 功能适合性（Functional suitability）

| ID | 场景 | 刺激 | 响应 | 度量 | 验收 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| FS-01 | 字幕目录读取 | 客户端 `GET /api/v1/videos` | 返回 1 个视频及 Segment 列表 | 状态码、schema、字段完整性 | 200 且通过 OpenAPI 契约 | `tests/test_api.py`、`tests/test_contract.py` | Verified (E2) |
| FS-02 | 字幕检索 | `GET /api/v1/search?q=welcome` | 返回匹配 utterance，total ≥1 | total、分页、内容 | 200；total 与 DB 一致；分页无重复/遗漏 | `tests/test_api.py`、`tests/test_properties.py` | Verified (E2) |
| FS-03 | 词级时间对齐 | 读取 cues/word_occurrences | 每个词时间落在所属 utterance 内 | 越界数、word_count 一致性 | 0 越界、0 不一致 | `db/verify.sql`、`check_data` | Verified (E2) |
| FS-04 | 数据导入幂等 | 重复执行 seed | 行数不翻倍、ID 稳定 | 行数、UUID 确定性 | 两次 seed 后计数不变 | `tests/test_seed_core.py`、seed 设计 | Verified (E2) |
| FS-05 | 写路径（practice/lookup） | 带合法 payload 的写请求 | 创建记录并返回 ID | 状态码、持久化 | 201/200 且可读回 | `tests/test_api.py` | Verified (E2，单用户) |
| FS-06 | 用户认证与账户 | 魔法链接登录、绑定/解绑身份 | 建立 session、返回 user_id | 流程成功率、token 一次性 | 全流程通过且不可重放 | 已实现：`tests/test_auth.py` 覆盖登录/过期/复用/换绑 | Verified (E2) |

## 2. 性能效率（Performance efficiency）

| ID | 场景 | 刺激 | 响应 | 度量 | 验收 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| PE-01 | 读路径时延 | 25 次顺序请求（预热 3） | 正常响应 | p50/p95/max | health/videos p95 ≤100 ms；segment/cues/search ≤150 ms | `performance.json` | Verified (E2 本地) |
| PE-02 | 读路径吞吐 | 连续请求窗口 | 持续 2xx | 成功请求/秒 | ≥30 rps（单进程本地） | `performance.json` | Verified (E2 本地) |
| PE-03 | 超大请求体 | 1.1 MB body | 拒绝，不进入业务 | 状态码、耗时、内存 | 413 且 <1 s | `tests/test_fault_injection.py` | Verified (E2) |
| PE-04 | 并发/长稳 | 多并发、持续负载 | 时延/错误率稳定 | p95、错误率、RSS | 生产前另定；当前无数据 | 无 | Not verifiable (E0) |
| PE-05 | 大数据量 | 多 Segment/多年数据 | 查询仍可用 | p95、索引命中 | 生产前压测 | 无 | Not verifiable (E0) |

## 3. 兼容性（Compatibility）

| ID | 场景 | 刺激 | 响应 | 度量 | 验收 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CO-01 | OpenAPI 客户端 | 按 `api/openapi.json` 生成客户端 | 调用成功 | schema 校验、错误码 | 3.1 schema 合法；保存文档与运行时一致 | `tests/test_contract.py` | Verified (E2) |
| CO-02 | 浏览器数据控制台 | Chrome/Chromium 打开静态页 | 筛选、详情、分页可用 | 控制台错误、交互 | 无 JS 错误；关键交互通过 | 既有 Playwright 证据（历史） | Partial (E2) |
| CO-03 | 邮件/OIDC 提供商 | 配置 SMTP/Resend/OIDC | 登录可用 | 送达率、回调 | 生产前联调 | 无 | Not verifiable (E0) |

## 4. 交互能力/可用性（Interaction capability / Usability）

| ID | 场景 | 刺激 | 响应 | 度量 | 验收 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| UX-01 | 登录页 | 用户输入邮箱 | 明确提示“已发送/稍后检查” | 任务完成率、错误提示 | 不泄露邮箱是否存在；键盘可完成 | 尚未实现 | Not verifiable (E0) |
| UX-02 | 账户页 | 用户查看/解绑身份 | 显示 user_id、主身份、绑定列表 | 操作成功、错误提示 | 禁止删除最后一个身份；中文文案 | 尚未实现 | Not verifiable (E0) |
| UX-03 | 字幕控制台 | 搜索、筛选、点击词 | 高亮、跳转、同步 | 交互成功率 | 无阻塞；移动端可用 | 历史验证 | Partial (E1) |
| UX-04 | 可访问性 | 键盘/读屏 | 可操作、可理解 | WCAG 2.2 AA 抽样 | 生产前审计 | 无 | Not verifiable (E0) |

## 5. 可靠性（Reliability）

| ID | 场景 | 刺激 | 响应 | 度量 | 验收 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| RE-01 | 数据库不可用 | 注入连接失败 | API 返回 503/500 安全错误，不泄露内部信息 | 状态码、错误码、日志 | 无堆栈/凭据/IP 泄露；/health 503 | `tests/test_fault_injection.py` | Verified (E2) |
| RE-02 | 备份恢复 | 从 dump 恢复到临时库 | 恢复成功、数据一致 | 行数、内容校验和、verify.sql、耗时 | 全部一致；本地 ≤60 s | `backup-restore.json` | Verified (E2) |
| RE-03 | 非法 JSON | 发送坏 JSON | 422 统一错误信封 | 状态码、code | 422 `validation_error` | `tests/test_fault_injection.py` | Verified (E2) |
| RE-04 | 限流 | 超过阈值 | 429 + Retry-After | 状态码、头 | 429 且不抛异常 | `tests/test_fault_injection.py` | Verified (E2) |
| RE-05 | 进程崩溃/重启 | kill -9 后重启 | 服务恢复，数据不丢 | 恢复时间、数据一致性 | 生产前演练 | 无 | Not verifiable (E0) |
| RE-06 | 磁盘满/网络分区 | 资源故障 | 降级/告警 | 错误率、恢复时间 | 生产前演练 | 无 | Not verifiable (E0) |

## 6. 安全性（Security）

| ID | 场景 | 刺激 | 响应 | 度量 | 验收 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| SE-01 | 密钥泄露 | 提交含 token 的文件 | 扫描失败，阻止合并 | 命中数 | 0 命中；pre-commit + CI | `scan_secrets.py`、`check_secrets` | Verified (E2) |
| SE-02 | SQL 注入 | `q=' OR 1=1 --` | 参数化查询，返回空结果 | 状态码、total | 200 且 total=0；无 500 | `tests/test_fault_injection.py` | Verified (E2) |
| SE-03 | 超大 body | 1.1 MB | 413 | 状态码 | 413 | `tests/test_fault_injection.py` | Verified (E2) |
| SE-04 | 恶意 URL/SSRF | 提交内网/元数据 URL | 拒绝或仅存储不访问 | 状态码、无出站请求 | 不发起服务端请求；白名单/校验 | 当前无 URL 拉取路径；需在新增功能时补 | Partial (E1) |
| SE-05 | 依赖漏洞 | pip-audit | 报告已知 CVE | 漏洞数 | 0 高危；其余评估 | `check_dependencies` | Verified (E2，依赖 advisory 网络) |
| SE-06 | 认证/授权 | 用户 A 访问用户 B 数据 | 401/403/404，不泄露 | 越权成功数 | 0；所有用户数据按 session user_id 过滤 | 应用层 A/B 隔离已测；RLS 未启用 | Verified at API layer (E2); DB RLS gap |
| SE-07 | CSRF | 跨站写请求 | 拒绝 | 状态码 | 写接口校验 CSRF token | 尚未实现 | Not verifiable (E0) |
| SE-08 | 许可证合规 | 依赖清单 | 未知/ copyleft 可见 | 未知数、copyleft 数 | 公开分发前评估完成 | `license-inventory.json` | Partial (E1) |
| SE-09 | 安全响应头 | 任意 API 响应 | 带 nosniff/DENY/no-store/request-id | 覆盖率 | 100% API 响应 | `check_security` | Verified (E2) |

## 7. 可维护性（Maintainability）

| ID | 场景 | 刺激 | 响应 | 度量 | 验收 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| MA-01 | 代码变更 | 修改核心模块 | 测试能发现行为变化 | 变异分数 | ≥60%；目标 ≥75% | `mutation.json` | Verified (E2) |
| MA-02 | 风格/静态缺陷 | 提交坏代码 | lint 失败 | ruff 错误数 | 0 | `check_lint` | Verified (E2) |
| MA-03 | 模块可分析性 | 阅读核心模块 | 函数短、依赖清晰 | 复杂度/文件行数 | 人工评审；无自动门禁 | 代码评审 | Partial (E1) |
| MA-04 | 文档可交接 | 新成员按文档运行 | 能启动/测试/恢复 | 成功率 | onboarding 演练 | `docs/process/onboarding.md` | Partial (E1) |
| MA-05 | 回归定位 | 测试失败 | 快速定位模块 | 失败信息、覆盖率 | 失败含路径/断言 | pytest 输出 | Verified (E2) |

## 8. 可移植性（Portability）

| ID | 场景 | 刺激 | 响应 | 度量 | 验收 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| PO-01 | 容器构建 | `docker build` | 镜像可构建、可导入 API | 构建成功、import 成功 | CI container job 绿 | `.github/workflows/ci.yml` | Partial (E1，未在本机验证) |
| PO-02 | PostgreSQL 版本 | 从 14 迁到 16 | 迁移/测试通过 | 测试通过率 | CI 使用 pg16；本地 14 仅开发 | CI 配置 | Partial (E1) |
| PO-03 | 环境变量 | 更换 DATABASE_URL/配置 | 服务可启动 | 启动成功 | `.env.example` 完整；无硬编码秘密 | `check_structure` | Verified (E2) |
| PO-04 | 操作系统 | Linux 不同发行版 | 依赖可安装 | 安装成功率 | 生产镜像锁定 | Dockerfile | Partial (E1) |

## 9. 场景与证据映射规则

1. `Verified` 必须有可重跑命令或 JSON 证据；仅文档描述最多 `Partial`。
2. `Partial` 必须写明缺口（例如“无并发”“无生产”）。
3. `Not verifiable` 必须进入 `blind-spots.md`，带关闭计划。
4. 新增功能必须至少新增/更新一个场景；没有场景的功能不进入 Gate。
5. 场景验收标准变化必须同步 metrics-catalog 与测试，不允许只改文档。
