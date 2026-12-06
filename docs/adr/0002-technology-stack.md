# ADR 0002 · 技术栈

- 状态：accepted
- 日期：2026-12-06
- 决策者角色：工程负责人
- 关联：ADR 0003/0004/0005/0007；`docs/architecture/system-overview.md`

## 背景

项目从一次性的媒体处理脚本演进为可持续的语料/学习平台。约束：

- 单人当前维护，但不能把流程锁死在个人环境。
- 需要关系数据、全文搜索、向量扩展、JSONB 灵活字段。
- 本地 CPU、无 GPU；媒体处理已有 Python 生态（faster-whisper/ffmpeg）。
- 原型是单文件 HTML；暂不引入前端构建链。

## 选项

1. **Python + FastAPI + PostgreSQL + 原生 HTML**
   - 优点：与现有 ASR/脚本同语言；类型提示/Pydantic/OpenAPI 完整；依赖少；本地易跑。
   - 缺点：单进程性能有限；前端工程化弱；大文件处理需异步任务（后续）。
2. Node/TypeScript + Next.js + PostgreSQL
   - 优点：前后端统一、生态成熟；缺点：重写现有 Python 管道，当前收益低。
3. Go + SQLite/PostgreSQL
   - 优点：部署简单/性能好；缺点：ASR/数据处理生态弱，开发速度慢。
4. 低代码/Notion/Airtable
   - 优点：快；缺点：数据模型/版本/版权/查询能力不足，不适合长期。

## 决策

采用 **Python 3.12 + FastAPI 0.165 + SQLAlchemy 2.1 + psycopg 3 + PostgreSQL + 原生 HTML/JS**。

- 后端：FastAPI（OpenAPI 自动生成）、Pydantic v2 校验、SQLAlchemy Core `text()` 参数化。
- 数据：PostgreSQL 16 目标（本地 14 兼容），pgvector/FTS/JSONB。
- 前端：先保持单文件原型；正式前端在 API 稳定后再选型。
- 工具：ruff、pytest、Alembic、pip-audit、GitHub Actions。

## 后果

正面：

- 与现有脚本/模型同栈，迁移成本低；OpenAPI 便于前端接入。
- 依赖少，CI 可在 PG16 + pgvector 上完整跑通。
- 类型提示与 pytest 为后续拆分提供安全网。

负面/约束：

- API 单进程；高并发需 gunicorn/uvicorn workers 或网关（生产阶段）。
- 前端无构建链，复杂交互受限；原型不是正式前端。
- Python 依赖供应链需持续扫描；版本固定增加升级工作量。

## 复审触发

- 需要实时协作/复杂前端/移动端。
- API 并发或媒体处理需要独立 worker/队列。
- PostgreSQL 无法满足检索/分析需求（再评估专用搜索引擎/数仓）。
