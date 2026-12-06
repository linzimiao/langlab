# 四域解耦架构：听力 / 口语 / 阅读 / 写作

> 状态：draft v0.2 · 最后校验：2026-12-06 · 负责人角色：工程负责人
> 适用版本：迁移 `0003_four_domains`、前端 `web/`、API `api/domains/`
> 关联：`docs/architecture/domain-api-contracts.md`、`docs/data-model-v0.2.md`、`docs/adr/0010-modular-monolith-four-domains.md`

## 0. 一句话结论

在“一个人开发、没有付费服务、旧数据不能删、认证/许可/健康检查必须继续工作”的约束下，选择**模块化单体（modular monolith）**：一个 API 进程、一个数据库，但用**独立的 schema、服务层、路由和前端 feature 目录**把四个域分开。跨域只通过稳定的 `core` 视图和 ID 连接，不直接查对方的表。

这不是“先随便写，以后再拆”。边界从第一天就落在数据库和代码结构里，因此以后需要拆服务时，是**把已有边界搬出去**，而不是重新找边界。

## 1. 约束与判断标准

| 约束 | 对架构的含义 |
| --- | --- |
| 单人开发、低运维 | 部署单元越少越好；不引入消息队列、服务发现、分布式追踪等额外系统 |
| 无付费服务 | 优先使用 PostgreSQL、进程内队列、静态文件；不依赖托管消息总线 |
| 不删除旧数据/文档 | 原有 `public` 35 张表、旧接口、旧文档保持可用；新结构以增量方式叠加 |
| 认证/许可/健康检查不能坏 | 新路由挂在 `/api/v1/{domain}`；`/health` 仍校验 `public` 表数量；`LICENSE` 不改 |
| 学习数据要能沉淀 | 交互事件必须可追溯、可幂等重放、可匿名；不能只存在前端内存 |
| 未来可能拆分 | 每个域有独立 schema、服务层和 API 契约；跨域依赖显式且少 |

判断一个方案，重点看四件事：**故障半径、事务一致性、发布复杂度、迁移成本**。不是看“是否流行”。

## 2. 三种方案对比

| 维度 | 模块化单体（选用） | 微服务 | 事件驱动 |
| --- | --- | --- | --- |
| 部署单元 | 1 个 API + 1 个前端 | 4+ 个服务 + 网关/注册中心 | 服务 + broker + 消费者 |
| 单人运维 | 低：一个进程、一个数据库 | 高：网络、重试、链路追踪、分布式事务 | 中高：broker、消费位点、重复/乱序处理 |
| 事务一致性 | 强：单库事务 | 弱：Saga/补偿，跨服务最终一致 | 最终一致；需要幂等与去重 |
| 域隔离 | 靠 schema/路由/目录约束，可检查 | 进程级隔离，最强 | 进程 + 异步边界 |
| 发布速度（当前规模） | 快：一次迁移、一次部署 | 慢：契约、版本、联调成本高 | 中：需维护事件版本与消费者 |
| 故障半径 | 一个域异常可能影响同进程其他域 | 单服务故障可隔离 | 消费者故障可能积压 |
| 适用阶段 | 0→1、1→10 人、单产品 | 多团队、独立扩缩容、强隔离 | 异步分析、通知、跨域长流程 |
| 主要风险 | 边界容易被“图省事”打破 | 过早分布式，复杂度超过业务 | 事件契约漂移、重复消费 |

### 2.1 为什么现在不选微服务

四个域目前共享同一批素材、同一套用户和同一套学习记录。把它们拆成四个服务，会立刻产生这些问题：

1. **跨域事务**：创建一次听力会话，可能要同时写 `listening.sessions` 和 `practice_sessions`。单库一个事务即可；拆开后需要 Saga 或补偿。
2. **联调成本**：四个服务、四套部署、四套日志。对一个人来说，排障时间会明显超过写功能的时间。
3. **没有独立扩缩容需求**：听力播放是静态媒体 + 轻量事件写入，阅读/写作是低频请求。当前没有哪个域需要独立扩容十倍。
4. **收益不可验证**：微服务的主要收益是团队自治和独立发布；当前只有一个开发者，收益接近零。

### 2.2 为什么现在也不把事件驱动当主架构

事件驱动适合“异步、可延迟、跨域通知”的场景，例如：

- 听力完成后，异步刷新复习队列；
- 发音评分完成后，异步更新掌握度；
- 内容质量异常时，异步通知编辑。

但把它作为主架构，会让“用户点击播放”这种同步交互也变成最终一致：前端需要等待事件被消费，调试要追消息轨迹。当前阶段把事件**写在单库的 append-only 表**里，先获得可追溯性；等真正需要异步消费者时，再把 `listening.events` 接到消息队列。这是“事件驱动”的渐进用法，不是一开始就上 broker。

### 2.3 判定边界何时拆出去

满足以下任一条件时，重新评估拆分，而不是凭感觉：

- 某个域的请求量/计算量需要独立扩缩容，且已影响其他域；
- 某个域需要独立合规隔离（例如录音数据）；
- 有独立团队负责某个域，发布节奏冲突明显；
- 单库迁移/备份窗口成为瓶颈；
- 某个域的故障已经多次拖垮整个 API。

拆分时优先把**服务层 + schema**整体搬走，保留 API 契约不变；前端不需要感知。

## 3. 落地结构

### 3.1 后端：路由 → 服务 → SQL

```text
api/
├── main.py                     # 应用装配、中间件、旧路由、四域路由注册
├── auth.py / security.py       # 认证、会话、CSRF（跨域共享）
├── settings.py / db.py         # 配置、连接池
└── domains/
    ├── listening/
    │   ├── schemas.py          # Pydantic 输入/输出
    │   ├── service.py          # 业务规则 + SQL（psycopg3，text()）
    │   └── router.py           # 只做 HTTP 映射
    ├── speaking/
    ├── reading/
    └── writing/
```

规则：

1. **router 不写 SQL**。它只解析参数、调用 service、返回 Pydantic 模型。
2. **service 不依赖 FastAPI 的 Request**。需要用户时由 router 传入 `user_id`/`session` 等普通值，便于单测。
3. **域之间不 import 对方的 service**。要复用素材，读 `core` 视图；要复用学习记录，读 `core.practice_events` 或通过 ID 关联。
4. **共享代码只放在 `api/` 根部**（认证、数据库、通用 schema）。共享代码不包含任何单一域的业务规则。
5. **SQL 使用参数绑定**，禁止字符串拼接；复杂查询保留在 service 内，便于审查执行计划。

### 3.2 数据库：schema 即边界

| schema | 归属 | 主要内容 |
| --- | --- | --- |
| `public` | 旧基线（保持不动） | 35 张原有表：用户、素材、词、练习、认证等 |
| `core` | 跨域共享契约 | 7 个视图（`materials`、`media_assets`、`transcripts`、`sentences`、`lexemes`、`phrases`、`practice_events`）+ 3 张新表（对齐锚点、词链接、发音事件） |
| `listening` | 听力域 | `previews`、`sessions`、`preview_views`、`events` |
| `speaking` | 口语域 | `sessions` |
| `reading` | 阅读域 | `passages`、`sessions` |
| `writing` | 写作域 | `prompts`、`submissions` |

关键点：

- `public` 的表**一张都没删**，`/health` 仍返回 `tables=35`。
- 域表不直接 JOIN 旧表名，而是通过 `core.*` 视图。这样以后旧表改名/拆表，只需要改视图，不改四个域。
- 域表之间不建“跨域外键链”。需要关联时只存 ID（例如 `listening.sessions.practice_session_id`），由应用层保证语义。
- 迁移按版本增量：`0001_baseline → 0002_auth_identity → 0003_four_domains`。回滚只回滚新迁移，不动旧数据。

### 3.3 前端：core + feature 垂直切片

```text
web/src/
├── app/AppShell.tsx            # 顶栏、四域导航、路由装配
├── core/                       # 共享内核，不含具体域 UI
│   ├── types.ts                # API 类型
│   ├── api.ts                  # fetch 封装 + 统一错误
│   ├── lib.ts                  # 纯函数（时间、字幕、二分查找）
│   ├── anonymous.ts            # 匿名 UUID
│   ├── useHashRoute.ts         # 四域路由
│   ├── useMediaPlayer.ts       # 媒体播放/循环/变速
│   ├── CapabilityCard.tsx      # 域能力卡片
│   └── styles.css              # 设计系统
└── features/
    ├── listening/              # 播放器、字幕、对齐、预看、遥测
    ├── speaking/               # 跟读提示（阶段 2）
    ├── reading/                # 分级读物（阶段 2）
    └── writing/                # 写作任务与评分标准（阶段 2）
```

规则：

- `features/listening` **不能** import `features/reading` 的组件；跨域复用放到 `core`。
- `AppShell` 是唯一知道“四个域如何拼在一起”的地方；域页面只关心自己的数据。
- 纯函数优先放 `core/lib.ts`，便于单元测试；副作用集中在 hook 和页面。
- 路由使用 hash（`#/listening`），避免为演示引入服务器 rewrite 配置；未来上正式路由可替换为 BrowserRouter。

### 3.4 API 契约

统一前缀 `/api/v1/{domain}`，每个域至少提供：

```http
GET /api/v1/{domain}/capabilities
```

返回该域的状态、表、端点、已就绪能力、下一步。它不是“装饰性文档”，而是让前端和健康检查都能**运行时确认契约**。四个域统一返回：

```json
{
  "domain": "listening",
  "status": "mvp",
  "maturity": "demo-ready",
  "tables": ["listening.sessions", "listening.events"],
  "endpoints": ["GET /api/v1/listening/segments"],
  "features": ["..."],
  "next_steps": ["..."]
}
```

听力 MVP 的完整端点、请求/响应与错误码见 `docs/architecture/domain-api-contracts.md`。当前 OpenAPI 快照共 **31 条路径**，由 `tests/test_contract.py` 固定，新增/删除端点必须显式更新快照。

## 4. 请求链路示例：点击一个词并循环

1. 用户在字幕里点击 `Welcome`。
2. `SubtitlePanel` 调用 `onSeekWord(cue, wordId, start, end, surface)`。
3. `ListeningPage.seekTarget` 调用 `player.armLoop(...)` 与 `player.seek(start, { play: true })`。
4. `useMediaPlayer` 设置 `<video>` 的 `currentTime`，启动 `requestAnimationFrame` 检查循环终点。
5. 同时 `tracker.track("unit_click")` 与 `loop_start` 写入前端队列，700 ms 防抖后批量 POST。
6. `api/domains/listening/router.py` 校验匿名 ID / CSRF（登录用户），调用 `service.ingest_events`。
7. `service` 用 `(session_id, client_event_id)` 唯一约束做幂等插入；重复事件返回 duplicates，不报错。
8. 播放到词尾，前端自动回到词首并递增 `loopCount`，再记录 `loop_complete`。

这条链路没有跨域服务调用：字幕、媒体、事件都属于听力域；用户身份和素材通过 `core`/认证模块提供。

## 5. 兼容旧系统

| 旧能力 | 兼容方式 | 验证 |
| --- | --- | --- |
| `public` 35 表 | 不删除、不改名；新表放新 schema | `/health` 仍返回 35；迁移测试通过 |
| 旧 API | `main.py` 继续注册原有路由 | 原 143 个测试全部通过 |
| 认证/会话/CSRF | 新写接口复用 `optional_auth`、`enforce_csrf_if_authenticated` | 匿名可读、登录写需 CSRF |
| 许可 | 未改 `LICENSE`；演示素材在 UI 明示 `unknown_public` | 页脚/播放器/演示文档均有声明 |
| 健康检查 | 新域能力/播放器/状态纳入 `check_api` | `make health` 通过 |
| 旧文档 | 保留原文；新增 v0.2 文档并在 `docs/index.md` 链接 | 文档链接检查 |

## 6. 现状与验收

| 域 | 状态 | 已实现 | 下一阶段 |
| --- | --- | --- | --- |
| 听力 | MVP | 三同步播放、10 档速度、四层锚点、双语字幕、循环、预看、事件 | 真实授权素材、复习调度、内容质量看板 |
| 口语 | 骨架 | 复用句子锚点的跟读提示、能力契约 | 录音、评分、发音事件写入 |
| 阅读 | 骨架 | 从逐字稿生成的分级读物、能力契约 | 批注、生词本、理解题 |
| 写作 | 骨架 | 复述任务 + 显式 rubric、能力契约 | 提交、自动反馈、教师复核 |

验收命令：

```bash
python3 -m pytest -q                 # 143 passed
cd web && npm test && npm run build  # 14 passed + 构建成功
make health                          # Gate/证据/快照
```

## 7. 术语表（给非工程读者）

| 术语 | 含义 |
| --- | --- |
| 单体 / monolith | 一个应用进程包含多个模块，部署一次即可 |
| 微服务 | 每个模块单独部署、通过网络调用 |
| schema | PostgreSQL 内的命名空间，类似“文件夹”，可分别授权和迁移 |
| 视图 / view | 一条保存下来的查询，对外提供稳定字段名，底层表可替换 |
| 契约 / contract | 前后端约定好的请求/响应格式，变更需要显式升级 |
| 幂等 / idempotent | 同一个请求重复发送，结果一致，不会重复记账 |
| 垂直切片 / vertical slice | 一个功能从界面、接口到数据库都放在同一域目录内 |
| append-only | 只追加、不修改/删除；用于事件、账本、审计 |
