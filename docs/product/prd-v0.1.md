# PRD v0.1 · Segment 01 学习闭环

> 状态：baseline · 最后校验：2026-12-06 · 负责人角色：项目负责人
> 范围：单片段（Segment 01，0–224.6 s）的只读语料浏览 + demo 写接口；不含真实账号与公开服务。
> 关联：`vision.md`、`docs/data-architecture.md`、`docs/architecture/api-conventions.md`。

## 1. 背景与目标

Segment 01 已完成逐字稿、词级 JSON、质检、清理参考、16 kHz 音频与单文件原型。v0.1 的目标不是增加功能，而是把“可演示”变成“可维护、可验收、可交接”：

- 数据层：30 表 schema、真实语料入库、可重复 seed/verify。
- 接口层：读 API + demo 写接口，OpenAPI 可导出。
- 交互层：单文件 HTML 原型，逐词回听与版本切换。
- 治理层：文件台账、审计、健康检查、CI、运维与流程。

## 2. 用户故事与验收标准

### US-01 浏览语料目录（学习者/编辑）

**作为** 学习者，**我要** 看到已入库视频的标题、时长、主题、许可状态，**以便** 判断是否值得学习。

验收：

- `GET /api/v1/videos` 返回数组；每条含 id、title、duration、platform、topics、license_status。
- 支持 `platform`、`topic`、`retention` 过滤；未知过滤返回空数组而非 500。
- 数据库无视频时返回 `[]`。

### US-02 打开片段并逐句播放（学习者）

**作为** 学习者，**我要** 打开 Segment 01，看到说话人、时间轴和 66 条字幕，**以便** 逐句精听。

验收：

- `GET /api/v1/segments/{id}` 返回 segment、speakers、subtitle_versions、assets。
- 不存在的 UUID 返回 404；非法 UUID 返回 422。
- 原型页显示 66 cues，点击 cue 跳转对应时间；桌面/移动端无横向溢出。
- 页面无外部网络请求、无 console error。

### US-03 查看词级信息（学习者）

**作为** 学习者，**我要** 点击单词看到起止时间、置信度、不确定/修正标记、所在句，**以便** 回听与判断可靠性。

验收：

- `GET /api/v1/words/{id}` 返回 lemma、normalized、occurrences（含 segment/utterance/时间/置信度）。
- 词不存在返回 404。
- 原型中点击词高亮并显示详情；切换 cue 后详情同步。
- 词级数据与 `seg01_verbatim_words.json` 的 701 条 occurrence 一致。

### US-04 搜索真实语流（学习者/编辑）

**作为** 编辑，**我要** 搜索词或短语并看到命中句与时间，**以便** 找例子。

验收：

- `GET /api/v1/search?q=...` 使用 PostgreSQL FTS/trigram；空 q 返回 422。
- 返回分页字段（items、total、limit、offset）；limit 上限生效。
- 搜索 `commitment` 至少命中 4 条（当前语料基线）。
- 特殊字符不导致 SQL 错误；参数全部绑定。

### US-05 记录一次练习（登录用户）

**作为** 已登录学习者，**我要** 创建练习 session 和事件，**以便** 记录学习行为且数据只属于我。

验收：

- 匿名访问返回 401；缺少/错误 CSRF 返回 403。
- `POST /api/v1/practice-sessions` 返回 201；非法 body 返回 422。
- `POST /api/v1/practice-events` 返回 201；重复幂等键返回既有记录或 409（按约定）。
- 写入由会话派生 `user_id`；用户 A 不能读写用户 B 的练习。
- 测试结束清理测试数据，不污染 66/701/275 基线。

### US-06 邮箱魔法链接登录（内测用户）

**作为** 受邀用户，**我要** 用邮箱链接登录、查看/管理绑定，**以便** 不记密码且换绑不影响历史。

验收：

- 合法邮箱请求一律 202；无效格式 422；超限 429。
- 令牌 15 分钟、一次性、仅存哈希；复用/过期返回 400。
- 登录后下发 HttpOnly 会话 Cookie 与 CSRF Cookie；生产 `Secure`。
- 可添加/解绑身份、设主身份；禁止删除最后一种登录方式（409）。
- 换绑后 `user_id` 与历史练习不变；解绑写审计。

### US-07 查看统计与健康（维护者）

**作为** 维护者，**我要** 看到表数、扩展、语料计数与健康状态，**以便** 判断环境是否可用。

验收：

- `GET /health` 返回 status、database、schema_version、tables、extensions、latency_ms。
- 数据库不可用时返回 503，detail 不含异常字符串/连接串。
- `GET /api/v1/stats` 的计数与 verify.sql 一致。

## 3. 功能范围

| 模块 | v0.1 包含 | v0.1 不包含 |
| --- | --- | --- |
| 语料 | Segment 01 真实数据、3 个字幕版本、66 cues | 第二片段、批量导入 UI |
| 词/语言点 | 词条、occurrence、sense/note 读接口 | 自动义项生成、LLM 对话讲解 |
| 学习记录 | demo session/event 写接口 | 真实账号、掌握度算法、复习队列 |
| 搜索 | FTS + trigram，分页 | 语义搜索、向量检索 UI |
| 前端 | 单文件 HTML 原型 | 正式前端工程、路由、SSR |
| 运维 | 本地 compose、备份/恢复、健康检查 | 生产集群、自动扩缩容 |

## 4. 非功能需求

| 类别 | 要求 | 验证 |
| --- | --- | --- |
| 性能 | 本地单用户列表/详情 P95 < 300 ms；搜索 < 500 ms | 手工/基准脚本（P2 正式化） |
| 可用性 | API 启动 < 3 s；健康检查可区分 DB 故障 | healthcheck / runbook |
| 安全 | 参数化 SQL；错误脱敏；安全头；请求体上限；限流 | pytest + 代码审查 |
| 隐私 | 不采集真实用户 PII；demo 邮箱为固定占位 | schema/seed 审查 |
| 可访问性 | 键盘可播放/暂停；字幕可读；对比度满足 WCAG AA 基本项 | 人工检查 + Playwright |
| 兼容性 | Chromium 最新稳定版；桌面 1440px、移动 390px | Playwright 截图 |
| 可维护性 | Python 3.12；ruff 0 错误；pytest 全绿；main.py < 800 行 | CI |

## 5. 数据与安全影响

- 新增/修改表必须走 Alembic migration，更新 `docs/data-model.md` 与 ERD。
- 任何用户域查询必须带 `user_id` 条件；认证落地后改为 RLS 双保险。
- demo 写接口不得记录真实用户数据；日志不打印 email/token/URL 查询串。
- 新增媒体文件必须登记 MANIFEST，记录来源、许可、checksum、保留策略。
- 新增第三方内容必须确认 `license_status`，未知时默认仅内部使用。

## 6. 发布标准（v0.1）

1. `make lint`、`make test`、`make verify`、`make health` 全部通过。
2. `alembic current` == head；空库可 `upgrade head` + `seed` + `verify`。
3. API 冒烟：health、videos、segment、search、404/422。
4. 原型：桌面/移动截图，无 console error/外部请求。
5. 文档：README、docs/index、审计/整改/健康快照已更新。
6. 未完成项在 `CHANGELOG.md` 与整改计划中如实列出，不以“已完成”表述。

## 7. 待用户决策（阻塞发布到外部）

- 身份方案与是否多租户（影响 schema/API/RLS）。
- 许可证、隐私政策、服务条款、第三方内容再分发授权。
- 生产部署平台、域名、TLS、备份存储位置。
- 是否允许公开注册/上传/导出。

> 未决策前，v0.1 仅限本地/内部使用，不对外提供服务。
