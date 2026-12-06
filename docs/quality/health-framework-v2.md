# 健康体系 v2：证据、结果与置信度

> 状态：v2.0 · 生效日期：2026-12-06 · 负责人角色：工程负责人（质量）/ 独立复核人
> 适用范围：LangLab 当前单体仓库、Segment 01 数据、FastAPI 服务、本地 PostgreSQL。
> 替换关系：v2 取代 v1 的“12 项加权 + 单一分数”模型；v1 快照仍保留为历史证据，不再作为结论。
> 一句话：**Gate 只回答“能不能继续”，Confidence 只回答“我们对自己的判断有多大把握”，Production Evidence 回答“真实世界是否验证过”，Blind Spots 回答“还有什么不知道”。**

## 1. 为什么“检查通过”不等于“质量达标”

v1 把 12 项检查加权成 95/100，问题不在数字大小，而在数字的语义：

1. **Goodhart 定律 / Campbell 定律**：一旦分数成为目标，团队会优化“让分数好看”的动作，而不是用户价值。Strathern 把 Goodhart 概括为“当度量成为目标，它就不再是好度量”；Campbell 也指出社会指标一旦用于决策，就会产生腐败压力。单一健康分正好提供了这种压力。
2. **覆盖率与测试有效性弱相关**：Inozemtseva 与 Holmes（ICSE 2014）发现，在控制测试数量后，覆盖率与测试套件发现缺陷的能力相关性很弱。把覆盖率当质量结论，会奖励“执行到但没断言”的测试。
3. **测试可以被“通过”而不是“有效”**：只断言状态码、mock 掉关键路径、把失败改成 skip、为通过而放宽阈值，都会让检查变绿。健康体系必须能发现“检查本身失效”，而不只是发现业务失败。
4. **正常事故与韧性**：Perrow 指出复杂紧耦合系统的事故不是异常，而是系统属性的组合；Hollnagel 等主张关注“为什么日常能成功”，而不是只数失败。健康体系需要故障注入、恢复演练和退化行为，而不是只跑顺风路径。
5. **指标 fixation**：DORA/Accelerate 反复强调，单一指标会被局部优化；SPACE 框架也明确反对用单一生产力指标。质量同样需要多透镜、分层和反向证据。
6. **合规≠效果**：OWASP SAMM、NIST SSDF 能证明“有活动”，不能证明“活动有效”。因此 v2 把“活动存在”降为 Gate 的最低要求，把“结果证据”放进 Confidence，把“真实世界结果”单列为 Production Evidence。

## 2. 设计原则

| 原则 | 落地方式 |
| --- | --- |
| 证据优先于声明 | 每个结论必须指向可重跑的命令、JSON 产物或独立复核记录；文档声明不算证据 |
| Gate 与 Confidence 分离 | Gate 是二值放行条件；Confidence 是证据强度，不得反过来解释为“产品质量分” |
| 未知必须显式 | 没有证据的维度标记 `unknown/E0`，不按 0.5 分蒙混，也不从分母里删掉 |
| 多层多透镜 | L0–L5 六层，分别回答可交付、行为、质量属性、运行、产品、对抗性问题 |
| 独立与对抗 | check-the-checker、变异测试、独立抽样复核；不允许“自己写检查自己判卷” |
| 阈值先注册 | 阈值写在 metrics-catalog，变更需要 PR/ADR；不允许为让本次通过而临时放宽 |
| 不比较不可比环境 | 本地合成数据、CI、生产分别标注；本地 p95 不得冒充生产 SLO |
| 失败可解释 | 失败必须带证据路径、复现命令、影响范围；不允许只给红色图标 |
| 反 Goodhart | 记录幸存变异体、未知许可证、阻塞项和人工抽样；看板不提供“总分” |

## 3. 参考标准与映射

| 参考 | 用途 | 本项目映射 |
| --- | --- | --- |
| ISO/IEC 25010（2011/2023）SQuaRE 质量模型 | 质量属性分类 | `quality-attribute-scenarios.md` 的 8 类属性与场景 |
| ISO/IEC/IEEE 29119（2022）软件测试标准 | 测试过程、文档、风险驱动 | 测试策略、证据分层、回归门禁 |
| GQM（Basili et al., 1994） | 从目标到问题到度量 | 每个指标必须绑定目标与决策问题，见 metrics-catalog |
| DORA / Accelerate（Forsgren et al., 2018；DORA 2024） | 交付效能四指标 | L3 仅记录代理指标；无生产时明确 N/A，不伪造 |
| SPACE（Forsgren et al., 2021） | 多维度开发者/团队效能 | 防止用提交数、测试数替代效果 |
| SRE（Beyer et al., 2016） | SLI/SLO/错误预算 | L3 SLO readiness；当前只有本地预算，无生产 SLI |
| OWASP SAMM v2.0（2020） | 软件保障成熟度 | 安全活动映射；成熟度不等于有效性 |
| NIST SP 800-218 SSDF v1.1（2022） | 安全开发实践 | 安全基线、依赖、漏洞响应 |
| ML Test Score（Breck et al., 2017） | ML 系统测试分层 | 未来 LLM 质量评估的预备框架，当前 N/A |
| NIST AI RMF 1.0（2023） | AI 风险管理 | 未来模型评估、红队、漂移监控，当前 N/A |
| 变异测试（DeMillo et al., 1978；Jia & Harman, 2011） | 测试有效性 | 核心模块变异分数，覆盖率仅参考 |
| QuickCheck/Property-based testing（Claessen & Hughes, 2000） | 性质测试 | Hypothesis 不变量测试 |
| OpenAPI 3.1 | 接口契约 | 运行时响应与 OpenAPI schema 契约测试 |

> 这些标准是设计依据，不是合规证书。本项目没有做任何认证，文档也不声称符合某个标准等级。

## 4. 六层模型

| 层 | 问题 | 典型证据 | 是否 Gate |
| --- | --- | --- | --- |
| **L0 Gate** | 现在能不能合并/发布？ | 文档、lint、全量测试、DB 校验、API 冒烟、密钥、台账、结构、安全头、数据不变量、备份恢复、check-the-checker | 是（全部 PASS 才放行） |
| **L1 Behavior** | 行为是否符合不变量与契约？ | 性质测试、契约测试、故障注入、种子/归一化单测 | 通过 L0 的 tests 门禁；单独展示 |
| **L2 Quality attributes** | 质量属性是否达标？ | p50/p95、吞吐、恢复时间、行数/校验和、漏洞、许可证、注入防护 | 性能/恢复进入 Gate；其余为证据 |
| **L3 Runtime/Delivery** | 运行与交付是否可运营？ | 本地 SLO readiness、CI、容器、DORA 代理 | 否；当前生产证据为 NONE |
| **L4 Product/Learning** | 用户与学习效果是否发生？ | 真实用户、留存、学习增益、LLM 评测 | 否；当前 NONE |
| **L5 Independent/Adversarial** | 我们的判断本身可信吗？ | 变异测试、check-the-checker、独立抽样复核、人工评审 | check-the-checker/复核进入 Gate |

### 4.1 证据等级

| 等级 | 定义 | 例子 |
| --- | --- | --- |
| **E0 None** | 没有证据，或只有声明 | “应该没问题”；没有生产数据 |
| **E1 Static/Anectodal** | 静态检查、文档、单人判断 | lint、文档存在、配置检查 |
| **E2 Local reproducible** | 本地可重复的自动测试/基准，合成数据 | pytest、Hypothesis、契约、故障注入、本地 p95、备份恢复 |
| **E3 Independent/Replicated** | 独立执行者/独立实现/生产等价环境复现 | 独立复核脚本+人工抽样、外部渗透测试、预发环境压测 |
| **E4 Production** | 真实用户/生产遥测/审计结果 | 生产 SLO、真实留存、学习增益、线上事故复盘 |

规则：**E2 不能冒充 E4**；本地合成数据上的 2 ms 不能证明生产 200 ms；E3 需要执行者与实现至少一项独立。

## 5. 结论模型（没有单一 95 分）

看板顶部只展示四个结论：

### 5.1 Gate：PASS / FAIL

- 每个 Gate 检查只有 `pass` / `fail`；异常、超时、无法执行都记为 `fail`（不能验证就不放行）。
- 任一 Gate 检查失败 → Gate FAIL；看板列出失败项、证据路径、复现命令。
- Git 工作区有未提交改动不导致 Gate FAIL（开发常态），但敏感文件被跟踪会 FAIL；提交状态单独展示。
- Gate 不计算百分比，不做“95 分也算通过”。

### 5.2 Quality Confidence：证据置信度（0–100，低/中/高）

Confidence 衡量“现有证据足以支持我们的质量判断”的程度，不是产品质量分。五个维度：

| 维度 | 权重 | 评分依据 | 当前证据等级 |
| --- | ---: | --- | --- |
| 测试有效性 | 25% | 变异分数（60% 门槛，75% 目标）、性质/契约/故障测试通过、覆盖率仅参考 | E2 |
| 安全 | 20% | 密钥、依赖漏洞、响应头、注入、许可证清单；认证/授权缺口 | E2（授权为 E0） |
| 可靠性与性能 | 20% | p95 预算、吞吐、故障退化、备份恢复行数/校验和 | E2（本地） |
| 交付与运行 | 15% | CI、容器、迁移、运行手册；无部署/遥测 | E1 |
| 产品与学习 | 20% | 真实用户、学习效果、LLM 评测 | E0 |

计算：

```text
dimension_score = rubric(dimension)            # 0–100，规则见 metrics-catalog
confidence_raw  = Σ(weight_i × dimension_score_i)
confidence      = min(confidence_raw, cap)     # cap 由硬约束决定
```

硬约束 cap（任一命中即封顶）：

| 条件 | 上限 | 理由 |
| --- | ---: | --- |
| Gate FAIL | 0（不展示置信度，只显示 FAIL） | 不能放行的系统没有“质量置信度” |
| 存在 blocked P0（认证/授权、许可证） | 59（中） | 关键风险未闭环，证据再绿也不能高置信 |
| 无任何生产证据（E4=0） | 79（中） | 本地证据无法覆盖真实负载/用户 |
| 无独立复核（E3=0） | 69（中） | 自证不能算高置信 |
| 关键维度为 E0（产品/学习或安全授权） | 49（低） | 最弱环节决定整体可信度 |

等级：`<40 Low`、`40–69 Medium`、`≥70 High`。等级只描述证据，不描述产品质量。

### 5.3 Production Evidence：NONE / PARTIAL / PRESENT

- 单独统计 E4 证据：生产部署、真实流量、SLO 达成、真实用户行为、学习效果、线上事故复盘。
- 当前为 **NONE**：没有生产环境、没有真实用户、没有生产遥测；所有测试使用本地合成种子数据。
- 不把 CI 绿、本地压测、演示页面当成生产证据。

### 5.4 Known Blind Spots：显式未知

- 每个盲区记录：领域、为什么现在无法验证、风险、计划、触发条件、负责人角色、当前证据等级。
- 盲区数量不参与“扣分”，但会限制 Confidence 上限，并直接显示在看板。
- 盲区关闭必须附带新证据（E3/E4），不能只改状态。

## 6. 运行方式与产物

```bash
make health          # Gate + 证据采集 + 快照 + 看板（不含变异重跑，读取新鲜报告）
make mutation        # 重跑核心模块变异测试并写 docs/health/mutation.json
make health-full     # 变异 + 全部证据 + 快照 + 看板（CI 使用）
make check-checker   # 注入已知缺陷，验证健康检查会失败
make review          # 独立抽样复核
```

产物（均在 `docs/health/`，生成物不入 MANIFEST 校验）：

| 文件 | 内容 |
| --- | --- |
| `health-snapshot.json` | Gate/Confidence/Production Evidence/Blind Spots/证据/历史 |
| `health-snapshot.md` | 人读摘要 |
| `pytest.xml` | JUnit 原始结果，供独立复核 |
| `coverage.json` | 行覆盖率（参考，不作为结论） |
| `mutation.json` | 变异分数、killed/survived、源码哈希、时间 |
| `performance.json` | 每个端点 p50/p95/max/吞吐/预算/状态 |
| `backup-restore.json` | dump 大小、恢复耗时、行数/内容校验和对比、verify.sql |
| `license-inventory.json` | 依赖许可证清单、未知项、copyleft 标记 |
| `check-the-checker.json` | 注入缺陷、期望/实际、检出率、脚本哈希 |
| `independent-review.json` | 抽样 findings/证据、复算结果、不一致项 |

新鲜度规则：证据带 `generated_at` 与源码/脚本哈希；源码变更后旧报告标记 `stale`，Confidence 降级，Gate 不因“旧证据”通过。

## 7. 反 Goodhart 与反“为检查而检查”

1. **不设总分**：看板不提供“健康分 95”；只给 Gate、Confidence、Production Evidence、Blind Spots。
2. **阈值变更留痕**：阈值在 metrics-catalog 注册；放宽必须有 ADR/PR、理由和补偿措施。
3. **变异测试优先于覆盖率**：覆盖率只作定位参考；变异分数低于 60% 视为测试有效性不足。
4. **幸存变异体公开**：报告列出幸存数量与抽样；不隐藏、不删除。
5. **check-the-checker**：每次 `make health` 在临时副本注入缺失文档、篡改哈希、假密钥、结构缺失、lint 缺陷，要求健康检查必须失败；同时扫描健康脚本是否存在“无证据直接 PASS”。
6. **独立复核**：脚本抽样 findings 与证据文件，复算哈希/数值/状态；不一致即失败。
7. **人工抽样**：每季度至少一次人工复核 5 条“已修复”结论与 5 个测试，记录在 `independent-review.json` 的 manual 字段（当前为脚本抽样，人工复核待排期）。
8. **禁止局部优化**：不允许为了让某项变绿而删除测试、放宽断言、mock 关键路径、跳过检查；发现即视为事故。
9. **环境标注**：本地、CI、生产分开；本地数字不进入生产 SLO。
10. **失败文化**：失败是证据，不是耻辱；隐藏失败才是事故。

## 8. 当前基线（2026-12-06）

| 结论 | 值 | 说明 |
| --- | --- | --- |
| Gate | 以 `health-snapshot.json` 为准 | 任一 L0 检查失败即 FAIL |
| Quality Confidence | 以快照为准（Medium 上限受 blocked P0/无生产约束） | 不是产品质量分 |
| Production Evidence | **NONE** | 无生产部署/真实用户/遥测 |
| 变异测试 | 核心模块报告见 `mutation.json` | 60% 门槛；幸存变异体公开 |
| 性能 | 本地 uvicorn + PostgreSQL，p95 预算 100/150 ms | 仅本地证据，不代表生产 |
| 盲区 | 见 `blind-spots.md` | 认证/授权、许可证、真实用户、生产负载等 |

> 具体数字不在本文硬编码，避免文档与快照漂移；以 `docs/health/health-snapshot.json` 和看板为准。独立复核会检查文档中的结论与快照是否一致。

## 9. 已知局限

- 当前没有生产环境，L3/L4 基本为 E0；Confidence 被硬性封顶，不会出现“高分”。
- 变异测试只覆盖核心模块，不是全仓库；幸存变异体需要逐类分析（等价变异、测试缺口、低价值代码）。
- 性能测试是单机、合成数据、无并发竞争；不能替代生产压测。
- check-the-checker 覆盖 L0 的静态/结构/密钥类检查，数据库/API 类缺陷通过故障注入与独立复核补充，但未做“真实数据污染”注入。
- 许可证清单基于已安装包的元数据，未知许可证必须人工确认；本项目代码许可证由用户决策（当前 blocked）。
- 本文引用标准用于设计，不构成认证或法律意见。
