# LangLab Data API v0.1

FastAPI + SQLAlchemy 2.0 Core `text()` + psycopg 3，直接读取 PostgreSQL 中的真实第 1 段数据。API 只读为主，另外提供两个受限于演示账号的写接口，用于验证事件流和会话模型。

## 启动

```bash
cd /data/shared/langlab
# 确保 PostgreSQL 已启动并完成 schema + seed
python3 -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

默认数据库：`postgresql+psycopg:///langlab`。可用 `DATABASE_URL` 覆盖，例如：

```bash
DATABASE_URL='postgresql+psycopg://user:pass@127.0.0.1:5432/langlab' \
  python3 -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

- 健康检查：`http://127.0.0.1:8000/health`
- Swagger UI：`http://127.0.0.1:8000/docs`
- OpenAPI JSON（已保存）：`api/openapi.json`

## 端点

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 数据库、9 schema/113 基表/12 视图、实际迁移号、扩展版本、延迟 |
| GET | `/api/v1/videos` | 视频目录；筛选 `platform`、`topic`、`selection_reason`、`retention` |
| GET | `/api/v1/videos/{id}` | 视频详情：话题、发现查询、选择理由、片段、资产 |
| GET | `/api/v1/segments/{id}` | 片段详情：统计、说话人、字幕版本、资产 |
| GET | `/api/v1/segments/{id}/cues?limit&offset` | 66 条 cue 分页，嵌套 701 个词级 occurrence |
| GET | `/api/v1/words/{id}` | 词条详情：词义、笔记、全部 occurrence 与上下文 |
| GET | `/api/v1/search?q=...` | PostgreSQL 英文全文检索（utterances.text_tsv + ts_headline） |
| GET | `/api/v1/stats` | 全库行数、资产字节数、扩展版本、积分余额 |
| POST | `/api/v1/practice-sessions` | 仅演示账号；创建练习会话 |
| POST | `/api/v1/practice-sessions/{id}/events` | 仅演示账号；追加事件（seq 唯一） |

## 读取示例

```bash
BASE=http://127.0.0.1:8000

curl -s "$BASE/health" | python3 -m json.tool

curl -s "$BASE/api/v1/videos?platform=bilibili&topic=sales&retention=metadata_and_derived_audio" \
  | python3 -m json.tool

VID=$(curl -s "$BASE/api/v1/videos" | python3 -c 'import sys,json;print(json.load(sys.stdin)[0]["id"])')
curl -s "$BASE/api/v1/videos/$VID" | python3 -m json.tool

SID=68a23d2b-f631-525e-a77b-aadb94ea7db5   # segment 01
curl -s "$BASE/api/v1/segments/$SID" | python3 -m json.tool
curl -s "$BASE/api/v1/segments/$SID/cues?limit=200&offset=0" \
  | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d["total"],len(d["items"]),sum(c["word_count"] for c in d["items"]))'
# 66 66 701

curl -s "$BASE/api/v1/search?q=commitment" | python3 -m json.tool
# total 4：cue 9 / 10 / 11 / 13

curl -s "$BASE/api/v1/stats" | python3 -m json.tool
```

`selection_reason` 支持 URI 编码的中文子串，例如：

```bash
curl -sG "$BASE/api/v1/videos" \
  --data-urlencode 'selection_reason=第1段' \
  --data-urlencode 'platform=bilibili'
```

## 演示写入

写接口使用登录会话 + CSRF（`X-CSRF-Token`）；匿名学习接口（writing/guidance 等）用 `langlab_anon` cookie 或 `X-Anonymous-Id` 证明归属，跨用户/跨匿名一律 404。旧的 `/api/v1/practice-sessions` 演示写入只允许已登录用户。生产环境仍需接入真实邮件投递、限流与数据库 RLS。

```bash
SID=68a23d2b-f631-525e-a77b-aadb94ea7db5
WID=31d6506d-7960-52c7-937f-f2c2f1c3114c   # commitment

SESSION=$(curl -s -X POST "$BASE/api/v1/practice-sessions" \
  -H 'Content-Type: application/json' \
  -d "{\"mode\":\"quiz\",\"segment_id\":\"$SID\",\"details\":{\"source\":\"smoke-test\"}}")
echo "$SESSION" | python3 -m json.tool
PSID=$(echo "$SESSION" | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')

curl -s -X POST "$BASE/api/v1/practice-sessions/$PSID/events" \
  -H 'Content-Type: application/json' \
  -d "{\"seq\":1,\"event_type\":\"word_attempt\",\"word_id\":\"$WID\",\"prompt\":{\"direction\":\"en-zh\"},\"response\":{\"answer\":\"承诺\"},\"is_correct\":true,\"score\":95,\"latency_ms\":1200}" \
  | python3 -m json.tool
```

测试后清理（仅本地验收）：

```sql
DELETE FROM practice_sessions WHERE id = '<session-id>';
-- practice_events 通过 ON DELETE CASCADE 一并删除
```

## 响应约定

- 时间：PostgreSQL `timestamptz`，JSON 为 ISO 8601 UTC（如 `2026-12-06T02:21:10Z`）；
- 秒数：`numeric(10,3)`，JSON number；
- id：UUID 字符串；
- 分页：`limit` + `offset`，当前返回 `total`，不生成下一页 URL；
- 404：未知视频/片段/词；
- 409：事件 `seq` 重复或引用不存在；
- 503：`/health` 数据库不可用；
- 搜索：`websearch_to_tsquery('english', q)`，仅覆盖 `utterances.text`，不做中文分词/向量检索。

## 代码结构

```text
api/
├── __init__.py
├── db.py           # SQLAlchemy engine + connection dependency
├── main.py         # FastAPI app、Pydantic 模型、SQL 查询
├── openapi.json    # 生成的 OpenAPI 3.1 文档
└── README.md
```

SQL 仍是 `db/schema.sql`，API 不通过 ORM 隐式建表。当前故意使用显式 SQL，便于审查查询、索引使用和分页行为；后续若引入 SQLAlchemy ORM，应保持 schema.sql 为唯一结构来源。

## 已知限制

- 已有会话认证、CSRF 与应用层资源归属；仍缺速率限制、CORS 白名单、数据库 RLS 与集中审计；
- 演示写接口要求登录，匿名学习接口按匿名凭证归属；
- 搜索只做英文 FTS，未接 pgvector/语义搜索，`embeddings` 表为空；
- 没有缓存层，所有请求直接读 PostgreSQL；
- `v_video_catalog` 的 `topics` 聚合只用于展示，复杂筛选应显式 join `video_topics`；
- 端口 8000 为本地验证地址，不是用户可访问的公网预览链接。
