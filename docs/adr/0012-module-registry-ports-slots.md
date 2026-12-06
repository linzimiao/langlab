# ADR 0012 · 模块注册表与端口-插槽组合

- 状态：proposed（v0.3 设计，待实现验证）
- 日期：2026-12-06
- 决策者角色：工程负责人（设计稿，等待评审）
- 关联：`docs/architecture/v0.3-module-architecture.md`、ADR 0010、ADR 0011

## 背景

v0.2 已把系统拆成 listening / speaking / reading / writing 四个领域包，边界清晰，但组合方式仍是硬编码：

- 后端 `api/main.py` 逐个 `include_router`，能力开关在 `api/capabilities.py` 中按域写死；
- 前端 `AppShell.tsx` 维护 `DOMAINS` 数组和 `if (domain === ...)` 条件渲染，`useHashRoute` 同样写死四个域名；
- 跨域能力（对齐、媒体、评分、学习记录）以直接 import 或重复实现存在，没有统一契约。

v0.3 要扩展到听/说/读/写/引导/字幕六个模块，并支持“自由组合”：禁用某模块后其余模块仍可运行，支持模块可被多个学习模块复用。继续硬编码会导致每加一个模块就修改壳层和主应用，无法独立开发与裁剪。

## 选项

1. **微前端（qiankun/Module Federation）+ 微服务**：模块独立部署、独立发布，边界最强；代价是需要网关、服务发现、分布式事务、跨服务鉴权、契约版本治理，单机部署与调试复杂度大幅上升。当前是单人维护、单机 PostgreSQL，收益要等到多团队/多租户才出现。
2. **按页面耦合**：每个模块一个页面，跨模块复用靠复制组件；实现最快；但字幕、引导这类横切能力会在四个学习模块中重复实现，无法自由组合。
3. **单体内模块注册表 + 端口/插槽**：仍是单个 FastAPI 进程 + 单个 React SPA；后端用 `ModuleSpec` 声明模块、依赖与路由工厂，前端用 `ModuleDefinition` 声明路由与插槽组件；跨模块能力通过 Python `Protocol` 端口和 React 插槽解耦。模块可独立开发、按配置启用/禁用，部署仍是单体。
4. **事件驱动 + 消息队列**：模块通过事件异步协作；适合长任务/削峰，但当前交互以同步请求为主，引入队列会增加一致性、幂等、可观测性成本。

## 决策

采用 **选项 3**：模块化单体 + 注册表 + 端口/插槽，不引入微前端、微服务或消息队列。

### 后端

- `ModuleSpec`：`id`、`version`、`kind`（`learning`/`support`）、`api_prefix`、`router_factory`、`requires`、`optional`、`provides`、`schema`、`enabled_by_default`、`contract_version`。
- `ModuleRegistry`：启动时收集所有 `ModuleSpec`，校验依赖闭包与端口提供者，按拓扑序组合路由；缺必需依赖时该模块标记 `degraded` 并跳过挂载，不影响其他模块。
- `ModuleContext`：向模块注入端口实现（`language.pack`、`alignment.anchor`、`media.playback`、`transcript.source`、`learner.context`、`learner.items`、`assessment.scoring`、`event.sink`、`guidance.assistant`、`subtitles.renderer`、`knowledge.base`、`object.store`），模块不得直接 import 其他模块的内部实现。
- 端口用 `typing.Protocol` 定义，实现可替换（本地规则/LLM、文件/对象存储）；`optional` 依赖缺失时模块必须降级而不是崩溃。
- `GET /api/v1/modules` 返回启用模块、版本、状态、能力与降级原因，供前端和运维检查。
- 平台内核（配置、数据库、鉴权、事件、对象存储、可观测性）不属于任何业务模块，保持稳定。

### 前端

- `ModuleDefinition`：`id`、`version`、`kind`、`nav`、`routes`、`slots`、`requires`、`load`；模块通过 `registerModule` 注册，路由和导航由注册表生成，`AppShell` 不再维护域名数组。
- `ModuleHost` 负责懒加载、错误边界、加载态与禁用态；`Slot` 按 `slotId` 收集所有模块注册的组件，按 `priority` 排序渲染。
- 插槽目录（首批）：`app.shell.aside`、`transcript.renderer`、`subtitles.renderer`、`reading.margin`、`speaking.practice.panel`、`writing.editor.toolbar`、`output.composer.sidebar`、`settings.language`、`guidance.panel`。
- 模块只能通过 `ModuleContext`（端口客户端、当前语言、学习者上下文、事件上报）与外界交互，不直接读其他模块的 store。

### 为什么不是微前端/微服务

- 当前部署单元只有一个后端进程和一个静态站点；拆成服务需要额外解决鉴权传递、跨服务事务、版本兼容和本地开发编排，成本远高于收益。
- 模块独立性由“注册表 + 端口 + 独立 schema + 独立测试”保证，已经能满足独立开发、独立迭代、按需裁剪；未来若出现多团队并行或独立扩缩容，再把端口实现替换为 RPC 即可，业务代码不需要重写。
- 事件仍走 `core.activity_events` 单库只增表，不引入消息队列；等出现异步评分、跨用户推荐等真实需求再评估。

## 后果

正面：

- 新增模块只需实现 `ModuleSpec`/`ModuleDefinition` 并注册，不改主应用和壳层；
- 禁用模块、缺依赖降级、能力矩阵可视化成为平台能力；
- 跨模块能力有明确契约，字幕/引导可被四个学习模块复用；
- 仍保持单进程、单库、单前端构建，部署与备份简单。

负面/约束：

- 注册表与端口层是新增抽象，初期需要维护契约测试与依赖图校验；
- 模块间调用从直接函数调用变为端口调用，调试链路略长；
- 前端插槽的渲染顺序、样式隔离、错误边界需要约定，否则会出现布局冲突；
- “可独立开发”不等于“可独立部署”，发布仍是整体发布；需要接受这一取舍。

## 复审触发

- 出现两个以上团队并行开发同一仓库，发布节奏互相阻塞；
- 单模块需要独立扩缩容（如评分服务 GPU 化）或独立语言运行时；
- 模块数量超过 10 个，注册表/插槽的启动与构建时间明显上升；
- 需要模块级灰度发布或运行时热插拔；
- 端口调用出现跨进程需求（远程评分、远程知识库）。
