# 编码规范

> 状态：baseline v0.1 · 最后校验：2026-12-06 · 负责人角色：工程负责人
> 工具是底线，评审看意图；规范冲突时以“可读、可测、可回滚”优先。

## 1. 语言与格式

- Python 3.12；UTF-8；LF；4 空格；行宽 100（ruff）。
- 格式由 `ruff format` 决定，不在 PR 中手工对齐/重排无关代码。
- 导入顺序由 ruff 管理；禁止通配符导入。
- 文件结尾保留一个换行；去除行尾空格（`.editorconfig`）。

## 2. 命名

| 对象 | 规则 | 示例 |
| --- | --- | --- |
| 模块/包 | snake_case | `practice_service.py` |
| 类 | PascalCase | `PracticeSessionCreate` |
| 函数/变量 | snake_case | `get_segment` |
| 常量 | UPPER_SNAKE | `DEMO_EMAIL` |
| 数据库表/列 | snake_case，复数表 | `word_occurrences` |
| API 路径 | kebab-case，复数 | `/practice-sessions` |
| JSON 字段 | snake_case | `created_at` |

## 3. 类型与 Pydantic

- 公共函数必须标注参数/返回类型；内部短函数可推断。
- API 输入/输出用 Pydantic 模型；禁止裸 `dict` 作为响应契约。
- 可选值显式 `| None`；不使用可变默认值。
- 数据库行转模型时做显式字段映射，不直接把 `dict` 透传。

## 4. SQL

- 全部使用 `text()` + 绑定参数；禁止 f-string/字符串拼接用户输入。
- 动态排序/列名用白名单映射，不拼接原始值。
- 查询必须带租户/用户条件；认证后加 RLS 双保险。
- 多语句写入用事务；失败回滚；不吞异常。
- 新增索引需说明查询场景；避免无界 `SELECT *` 到大表。
- 迁移只通过 Alembic；禁止在生产直接跑 `schema.sql`。

## 5. API 与错误

- 遵循 `docs/architecture/api-conventions.md`。
- 业务错误用 `HTTPException`，detail 可读但不含内部细节；500/503 统一脱敏。
- 不把异常对象、连接串、SQL、堆栈返回客户端。
- 写接口校验幂等/唯一约束；冲突返回 409。
- 新增/修改接口同步 OpenAPI、测试、PRD。

## 6. 模块与文件

- 单文件目标 < 800 行；超过需在 PR 说明理由与拆分计划。
- 路由/模型/查询/安全中间件分离；不把 SQL 写在路由函数深处超过一屏。
- 优先修改现有模块；不新增“万能 utils”。
- 删除确定无用的代码；不保留注释掉的旧实现。
- 注释只解释“为什么/约束/绕行”，不复述代码。

## 7. 安全

- 不打印/记录 token、cookie、email、签名 URL、请求体全文。
- 外部输入边界校验（长度、类型、范围、枚举）；文件类型/大小限制。
- 不在客户端信任权限；服务端每个资源检查。
- 依赖精确固定；新增依赖需说明用途/许可/漏洞。
- 发现密钥泄露：停止扩散 → 吊销/轮换 → 事件记录，不删除证据。

## 8. 测试

- 新逻辑带测试；修 bug 先写复现测试。
- 测试不依赖执行顺序/真实网络/时间；使用固定数据/时钟。
- 数据库测试用事务或专用测试库；不污染 66/701/275 基线。
- 断言行为而非实现细节；错误路径与边界必须覆盖。

## 9. 文档

- 变更影响用户/运维/数据时更新对应文档（README、API、runbook、MANIFEST）。
- 文档标注状态/最后校验日期/负责人角色；过期内容标 archived。
- 不复制长文；用链接指向单一事实源。
- 新增文件必须登记 MANIFEST，否则 `make health` 失败。

## 10. 提交前自检

```bash
make lint
make test
make health
```

- `git diff` 只包含本任务文件；无调试输出/临时文件/密钥。
- 提交信息遵循 `docs/engineering/git-workflow.md`。
- 涉及 schema/API/数据/安全边界时，PR 描述写迁移、回滚、验证与影响面。
