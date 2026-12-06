# ADR 0010 · 四域模块化单体与反腐蚀层

- 状态：accepted
- 日期：2026-12-06
- 决策者角色：工程负责人（用户已确认产品方向）
- 关联：`migrations/versions/0003_four_domains.py`、`api/domains/`、`web/src/features/`、`docs/architecture/four-domain-architecture.md`

## 背景

LangLab 从单段听力语料扩展为听力/口语/阅读/写作四个学习域。用户明确要求：

- 四域解耦：独立路由、服务层、schema/表前缀、API 契约；
- 前端按 feature 组织，共享 core；
- 域之间不允许直接依赖；
- 保留既有认证、许可与健康检查（`public` 35 表不变）；
- 单人开发、低运维复杂度、无付费服务。

## 选项

1. **模块化单体（modular monolith）**
   - 一个 FastAPI 进程、一个 PostgreSQL 实例；按 schema 与 Python 包分域。
   - 优点：部署/备份/调试最简单；事务跨域方便；与现有测试/健康检查兼容；未来可按域拆出。
   - 缺点：边界靠纪律与测试保证；单进程故障域大；不能按域独立扩容。
2. 微服务
   - 优点：独立部署/扩容/故障隔离；缺点：4 个域 × 认证/数据库/消息/观测，对单人开发和本地演示过重；跨服务一致性、调试、备份复杂度显著上升。
3. 事件驱动为主
   - 优点：解耦、可回放、易扩展异步任务；缺点：最终一致性对“点击即播放”不友好；需要消息中间件与运维；当前规模没有收益。
4. 继续单包 + 条件分支
   - 优点：改动最小；缺点：路由/模型/查询继续耦合，四域无法独立演进，违背用户目标。

## 决策

采用方案 1：**模块化单体 + schema 隔离 + 反腐蚀视图**。

### 后端边界

```text
api/
├── main.py                 # 组装：认证、目录、健康、四域路由
├── domains/
│   ├── common.py           # optional_auth / CSRF / capability / media_url
│   ├── listening/          # schemas.py + service.py + router.py
│   ├── speaking/
│   ├── reading/
│   └── writing/
├── auth.py                 # 共享身份能力（不属于任何学习域）
├── db.py / security.py     # 基础设施
└── ...
```

规则：

- `router.py` 只做 HTTP 翻译与鉴权依赖；SQL 全部在 `service.py`；
- 域之间**不 import** 对方的 `service/schemas`；共享能力放 `domains/common.py` 或 `core`；
- 每个域有独立 `capabilities` 端点，显式声明 `status/maturity/tables/endpoints/features/next_steps`；
- 新增域按同一目录模板接入 `main.py`，不改其它域。

### 数据库边界

| schema | 归属 | 内容 |
| --- | --- | --- |
| `core` | 共享只读层 | 7 个反腐蚀视图 + 3 张新共享表（对齐单元、词链接、发音事件） |
| `listening` | 听力域 | sessions / events / previews / preview_views |
| `speaking` | 口语域 | sessions |
| `reading` | 阅读域 | passages / sessions |
| `writing` | 写作域 | prompts / submissions |
| `public` | 遗留兼容 | 35 张既有表，**不增不减** |

- 域内表只由本域服务写入；跨域读取走 `core` 视图；
- `core` 视图是对 legacy `public` 表的稳定契约，底层改表不影响域代码；
- 域表前缀 = schema 名，避免命名冲突与“猜表归属”。

### 前端边界

```text
web/src/
├── app/AppShell.tsx        # 路由壳 + 顶栏 + 四域导航
├── core/                   # api / types / hooks / 设计系统 / 通用组件
└── features/
    ├── listening/
    ├── speaking/
    ├── reading/
    └── writing/
```

- feature 只能依赖 `core`，不能 import 另一个 feature；
- 路由用 hash（`#/listening`），无需服务端 rewrite，适合静态托管与本地演示；
- 设计系统（CSS 变量、按钮、卡片、chip）在 `core/styles.css`，域内只写布局差异。

### 兼容与治理

- `public` 保持 35 表：`/health` 的 `tables=35`、既有 Gate、MANIFEST 与测试不被破坏；
- 新表全部通过 Alembic `0003_four_domains` 创建；不直接跑 `schema.sql`；
- OpenAPI 快照从 21 条路径扩展到 31 条；契约测试锁定路径/方法；
- 四域只读接口无需登录；听力遥测匿名优先；对齐修正需登录 + CSRF。

## 后果

正面：

- 单人可维护：一个进程、一个数据库、一次迁移；
- 域边界可测试（禁止跨域 import 可由 review/规则检查）；
- 未来拆服务时，`service.py` 已是天然切口；
- 前端 feature 目录让“改听力不碰写作”成为默认。

负面/约束：

- 不是物理隔离：一个域的错误 SQL 仍可能拖垮进程；
- 共享数据库连接池，重查询会影响其它域；
- 边界依赖代码评审与测试，缺少编译期强制；
- `core` 视图增加一层间接性，排查需同时看视图与底表。

## 复审触发

- 单域 QPS/数据量导致资源竞争，需要独立扩容；
- 团队超过 2–3 人并行开发，合并冲突显著；
- 需要独立部署/发布节奏或合规隔离；
- 引入异步任务/推荐服务，事件驱动开始有净收益；
- 域间出现大量同步调用，说明边界划错，应先重构而非拆服务。
