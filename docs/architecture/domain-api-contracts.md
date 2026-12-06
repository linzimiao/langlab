# 四域 API 契约（v0.2）

> 状态：baseline · 最后校验：2026-12-06 · 负责人角色：工程
> 机器可读契约：`api/openapi.json`（31 条路径，含认证/目录/实践/四域）
> 约定总纲：`docs/architecture/api-conventions.md`；本文只描述四域新增接口与差异。

## 1. 总则

| 项 | 约定 |
| --- | --- |
| Base URL | 本地 `http://127.0.0.1:8000`；所有路径以 `/api/v1` 开头 |
| 编码 | `application/json; charset=utf-8` |
| 时间 | 服务端返回 ISO 8601 UTC（`…Z` 或 `+00:00`）；媒体时间用**毫秒整数** |
| ID | UUID v4/v5 字符串；路径参数必须是小写 UUID |
| 错误包络 | `{"error": {"code": "...", "message": "...", "request_id": "..."}}` |
| 请求 ID | 响应头 `X-Request-ID`；错误 JSON 里同值，便于日志排查 |
| 限流 | 默认 120 次/分钟/IP（`RATE_LIMIT_PER_MINUTE`）；超限 429 |
| 请求体上限 | 1 MiB（`MAX_REQUEST_BYTES`）；超限 413 |
| CORS | 默认允许本地 Vite（见 `.env.example` 的 `CORS_ORIGINS`） |
| 分页 | 四域当前均为小数据集，列表接口一次返回；对齐查询按 `level` 过滤，不分页 |
| 版本 | 路径版本 `/v1`；破坏性变更走 `/v2`，不做隐式改字段 |

### 1.1 错误码

| HTTP | `error.code` | 场景 |
| ---: | --- | --- |
| 400 | `bad_request` | 参数语义错误（如空白查询） |
| 401 | `unauthorized` | 需要登录但无有效会话 |
| 403 | `forbidden` / `csrf_invalid` | 越权访问他人会话；CSRF 缺失/不匹配 |
| 404 | `not_found` | 资源不存在（segment/session/unit） |
| 409 | `conflict` | 事件批处理冲突、身份状态冲突 |
| 413 | `payload_too_large` | 请求体超过 1 MiB |
| 422 | `validation_error` | Pydantic 字段校验失败（含字段路径） |
| 429 | `rate_limited` | 超过限流 |
| 503 | `database_unavailable` | 数据库不可用；不暴露内部异常 |
| 500 | `internal_error` | 未处理异常；只返回 request_id |

示例：

```json
{
  "error": {
    "code": "not_found",
    "message": "listening session not found",
    "request_id": "5f0c2f7e-9d1a-4a5e-8f0e-2c9b7d6a1e33"
  }
}
```

### 1.2 能力包络（capabilities）

每个域都有 `GET /api/v1/{domain}/capabilities`，用于前端显示“这个域现在能做什么”，避免把“未实现”误认为“坏了”。

```json
{
  "domain": "listening",
  "status": "mvp",
  "maturity": "demo-ready",
  "tables": ["core.alignment_units", "listening.events", "..."],
  "endpoints": ["GET /api/v1/listening/segments", "..."],
  "features": ["audio/video/subtitle three-way sync player payload", "..."],
  "next_steps": ["auto-generated alignment for new segments", "..."]
}
```

| 域 | status | maturity | 说明 |
| --- | --- | --- | --- |
| listening | `mvp` | `demo-ready` | 完整播放/对齐/预看/遥测 |
| speaking | `skeleton` | `read-only` | 12 条影子跟读提示 |
| reading | `skeleton` | `read-only` | 1 篇 816 词文章 |
| writing | `skeleton` | `read-only` | 1 个带 rubric 的题目 |

## 2. 认证与 CSRF

| 接口类型 | 认证 | CSRF | 说明 |
| --- | --- | --- | --- |
| 四域 GET | 无 | 无 | 公开只读；不返回用户私有数据 |
| `POST /listening/sessions` | 可选 | 有 Cookie 时必须 | 匿名优先；登录用户自动关联 `user_id` |
| `POST /listening/sessions/{id}/events` | 可选 | 有 Cookie 时必须 | 匿名用 `anonymous_id` 归属校验 |
| `PATCH /listening/sessions/{id}` | 可选 | 有 Cookie 时必须 | 结束会话 |
| `GET /listening/sessions/{id}` | 可选 | 无 | 匿名需 `?anonymous_id=` |
| `PATCH /listening/alignments/{unit_id}` | **必须登录** | **必须** | 语料修正属受保护写操作 |

细节：

- 登录态使用两个 Cookie：`langlab_session`（HttpOnly）与 `langlab_csrf`（可读）。
- 写请求把 CSRF 值放到 `X-CSRF-Token` 头；服务端比较 SHA-256，不存明文。
- 匿名请求不使用 Cookie，因此没有 CSRF 面；仍受全局限流、请求体上限与 schema 校验保护。
- `anonymous_id` 是浏览器生成的 UUID，仅用于“这几次会话是同一个人”的归属校验；不是身份认证，不能跨设备。
- 越权访问返回 **404**（不泄露资源是否存在），而不是 403；CSRF 错误返回 403。

## 3. 接口清单（16 条路由 / 12 个业务端点）

### 3.1 听力（10 条路由：1 个能力 + 9 个业务）

| # | 方法 | 路径 | 认证 | 说明 |
| ---: | --- | --- | --- | --- |
| 1 | GET | `/api/v1/listening/capabilities` | 无 | 能力包络 |
| 2 | GET | `/api/v1/listening/segments` | 无 | 片段列表（含预览/对齐就绪与会话数） |
| 3 | GET | `/api/v1/listening/segments/{segment_id}/player` | 无 | **播放器一次性载荷**（媒体/速度/字幕/单元/预看） |
| 4 | GET | `/api/v1/listening/segments/{segment_id}/preview` | 无 | 预看内容（概览/结构/要点/小测/思维导图/词汇） |
| 5 | GET | `/api/v1/listening/segments/{segment_id}/alignments?level=` | 无 | 按层级查对齐单元 |
| 6 | POST | `/api/v1/listening/sessions` | 可选 | 创建学习会话 |
| 7 | GET | `/api/v1/listening/sessions/{session_id}?anonymous_id=` | 可选 | 会话汇总（事件数/循环数/跳过原因） |
| 8 | POST | `/api/v1/listening/sessions/{session_id}/events` | 可选 | 批量事件（1–100 条，幂等） |
| 9 | PATCH | `/api/v1/listening/sessions/{session_id}` | 可选 | 结束会话 |
| 10 | PATCH | `/api/v1/listening/alignments/{unit_id}` | **登录** | 修正对齐（文本/时间/现象） |

> 表中 10 行是因为把“能力”也算作一个端点；业务端点为 9 个。四域合计 16 条路由、12 个业务端点（听力 9 + 口语 1 + 阅读 1 + 写作 1）。

#### 3.1.1 `GET /segments`

```json
[
  {
    "id": "68a23d2b-f631-525e-a77b-aadb94ea7db5",
    "idx": 1,
    "title": "开场与“好销售员”的特质",
    "summary": "Nick White 谈销售职业的起点与核心特质。",
    "duration_seconds": 224.6,
    "source_title": "HQTS播客空间·第四期（上） | 嘉宾Nick White",
    "license_status": "unknown_public",
    "retention_policy": "metadata_and_derived_audio",
    "preview_ready": true,
    "alignment_ready": true,
    "sentence_count": 66,
    "session_count": 3
  }
]
```

#### 3.1.2 `GET /segments/{id}/player`

一次返回播放所需全部数据（约 400 KB），避免前端瀑布请求。

```json
{
  "segment": {
    "id": "68a23d2b-...",
    "idx": 1,
    "title": "开场与“好销售员”的特质",
    "duration_seconds": 224.6,
    "source_title": "HQTS播客空间·第四期（上） | 嘉宾Nick White",
    "speaker_names": ["Ksenia", "Nick White"]
  },
  "media": {
    "kind": "video",
    "video_url": "/media/demo/seg01/proto_media.mp4",
    "audio_url": "/media/demo/seg01/seg01_16k_mono.wav",
    "poster_url": "/media/demo/seg01/poster.jpg",
    "duration_seconds": 224.6,
    "license_status": "unknown_public",
    "retention_policy": "metadata_and_derived_audio",
    "demo_video": true,
    "demo_audio": true
  },
  "playback": {
    "speeds": [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 3.0, 4.0],
    "default_speed": 1.0,
    "min_speed": 0.25,
    "max_speed": 4.0,
    "speed_step": 0.25
  },
  "levels": {"word": 701, "chunk": 220, "sentence": 66, "phenomenon": 102},
  "cues": [
    {
      "id": "…",
      "idx": 1,
      "utterance_id": "…",
      "speaker": "Ksenia",
      "start": 0.066,
      "end": 2.56,
      "text": "Welcome back to the Sit Down, powered by HQTS.",
      "spoken_text": "Welcome back to the Sit Down, powered by HQTS.",
      "words": [
        {"id": "…", "occurrence_id": "…", "idx": 1, "surface": "Welcome",
         "start": 0.066, "end": 0.46, "confidence": 0.98, "is_uncertain": false}
      ],
      "phenomena": []
    }
  ],
  "units": [
    {"id": "…", "level": "sentence", "parent_id": null, "ordinal": 1,
     "start": 0.066, "end": 2.56, "text": "Welcome back to the Sit Down, powered by HQTS.",
     "spoken_text": "…", "phenomenon_kind": null, "source": "forced_alignment",
     "confidence": 0.95, "is_verified": true, "word_occurrence_ids": ["…"], "note": null}
  ],
  "preview": {"id": "…", "version": "v1", "title": "…", "status": "published"},
  "generated_at": "2026-12-06T05:00:00Z"
}
```

**重要：** `units` 只含 chunk/sentence/phenomenon（388 条）；词锚点在 `cues[].words` 中。前端需要词级列表时从 cues 派生，避免重复传输 701 个词。

#### 3.1.3 `GET /segments/{id}/preview`

```json
{
  "id": "…",
  "segment_id": "…",
  "version": "v1",
  "title": "看之前：30 秒抓住这期在聊什么",
  "summary": "……",
  "structure": [{"label": "开场", "start": 0, "end": 26.18, "note": "…"}],
  "key_points": [{"text": "…", "start": 26.18}],
  "quiz": [
    {"id": "q1", "start": 26.18, "end": 42.86,
     "question": "Nick 认为好销售的第一特质是什么？",
     "options": ["Courage", "Commitment", "Personality", "Experience"],
     "answer_index": 1,
     "explanation": "他说 commitment is number one，courage is number two。"}
  ],
  "mind_map": {"root": "…", "branches": [{"label": "…", "note": "…", "children": []}]},
  "glossary": [{"term": "commitment", "meaning": "…"}],
  "estimated_seconds": 240,
  "status": "published"
}
```

> 小测答案 `answer_index` 当前随 payload 下发。正式化时应移到服务端判定接口，避免客户端篡改；这属于 P1 安全改进，不影响本地演示。

#### 3.1.4 `GET /segments/{id}/alignments?level=`

`level` ∈ `word|chunk|sentence|phenomenon`，默认 `sentence`。

```json
{
  "segment_id": "…",
  "level": "word",
  "total": 701,
  "items": [
    {"id": "…", "level": "word", "parent_id": "…", "ordinal": 1,
     "start": 0.066, "end": 0.46, "text": "Welcome", "spoken_text": null,
     "phenomenon_kind": null, "source": "forced_alignment",
     "confidence": 0.98, "is_verified": true,
     "word_occurrence_ids": ["…"], "note": null}
  ]
}
```

#### 3.1.5 `POST /sessions`

```json
{
  "segment_id": "68a23d2b-f631-525e-a77b-aadb94ea7db5",
  "anonymous_id": "8d1f0f8e-4a6a-4f0e-9c2b-3a7f1d2e5c44",
  "preview_mode": "skipped",
  "client": {"platform": "web", "viewport": "1440x900"}
}
```

`preview_mode` ∈ `none|full|skipped|partial`。响应 201：

```json
{
  "id": "6121d985-dd1e-4593-812c-7c1784b5e18b",
  "segment_id": "68a23d2b-…",
  "user_id": null,
  "anonymous_id": "8d1f0f8e-…",
  "practice_session_id": null,
  "status": "active",
  "preview_mode": "skipped",
  "started_at": "2026-12-06T05:10:00Z",
  "ended_at": null
}
```

#### 3.1.6 `POST /sessions/{id}/events`

```json
{
  "anonymous_id": "8d1f0f8e-4a6a-4f0e-9c2b-3a7f1d2e5c44",
  "events": [
    {
      "client_event_id": "evt-20261206-0001",
      "event_type": "unit_click",
      "alignment_unit_id": "…",
      "level": "word",
      "position_ms": 2870,
      "client_ts": "2026-12-06T05:10:12Z"
    },
    {
      "client_event_id": "evt-20261206-0002",
      "event_type": "loop_start",
      "alignment_unit_id": "…",
      "level": "word",
      "start_ms": 2840,
      "end_ms": 3080,
      "loop_count": 3
    }
  ]
}
```

响应 201：

```json
{"session_id": "6121d985-…", "accepted": 2, "duplicates": 0, "seqs": [41, 42]}
```

规则：

- `events` 1–100 条；空数组 422；
- `client_event_id` 8–80 字符，会话内唯一；
- `start_ms < end_ms`；
- `playback_rate` 0.25–4.0；
- 重复提交返回 `accepted=0`、`duplicates=N`，不报错；
- 事件类型见 `docs/product/learning-data-sedimentation.md` §4.2。

#### 3.1.7 `GET /sessions/{id}`

匿名访问需带 `?anonymous_id=...`；不匹配返回 404。

```json
{
  "id": "6121d985-…",
  "segment_id": "…",
  "status": "ended",
  "preview_mode": "skipped",
  "started_at": "…",
  "ended_at": "…",
  "last_event_at": "…",
  "event_count": 13,
  "loop_count": 2,
  "distinct_units": 4,
  "preview_skipped": true,
  "skip_reason": "只想直接听声音",
  "summary": {"preview_sections": ["overview"], "quiz_answered": 1}
}
```

#### 3.1.8 `PATCH /sessions/{id}`

无请求体；`anonymous_id` 可放 query。响应同 `ListeningSessionOut`，状态变 `ended`。重复结束幂等。

#### 3.1.9 `PATCH /alignments/{unit_id}`（登录 + CSRF）

```json
{
  "start_ms": 2840,
  "end_ms": 3080,
  "text": "I am",
  "spoken_text": "I'm",
  "phenomenon_kind": "contraction",
  "is_verified": true
}
```

至少提供一个可改字段；`end_ms > start_ms`。响应返回完整 `AlignmentUnitOut`。该操作写审计字段（`updated_at`），不删除历史版本（版本化在 P2 补充）。

### 3.2 口语（2）

| # | 方法 | 路径 | 说明 |
| ---: | --- | --- | --- |
| 11 | GET | `/api/v1/speaking/capabilities` | 能力包络 |
| 12 | GET | `/api/v1/speaking/prompts?limit=` | 影子跟读提示（来自已核对句锚点） |

```json
[
  {
    "id": "…",
    "segment_id": "…",
    "source_title": "HQTS播客空间·第四期（上） | 嘉宾Nick White",
    "text": "I am Ksenia and I am joined today by Nick White.",
    "spoken_text": "I'm Ksenia and I'm joined today by Nick White.",
    "start_seconds": 2.84,
    "end_seconds": 5.4,
    "duration_seconds": 2.56,
    "speaker": "Ksenia",
    "level": "sentence"
  }
]
```

`limit` 默认 12，最大 50。当前只读；录音/评分在阶段 2。

### 3.3 阅读（2）

| # | 方法 | 路径 | 说明 |
| ---: | --- | --- | --- |
| 13 | GET | `/api/v1/reading/capabilities` | 能力包络 |
| 14 | GET | `/api/v1/reading/passages?limit=` | 文章列表 |

```json
[
  {
    "id": "…",
    "segment_id": "…",
    "title": "The First Ninety Seconds: What a Good Sales Conversation Sounds Like",
    "body": "…816 words, 66 lines…",
    "language": "en",
    "level": "B2",
    "source": "Adapted from the HQTS podcast, Segment 01",
    "created_at": "2026-12-06T05:00:00Z"
  }
]
```

### 3.4 写作（2）

| # | 方法 | 路径 | 说明 |
| ---: | --- | --- | --- |
| 15 | GET | `/api/v1/writing/capabilities` | 能力包络 |
| 16 | GET | `/api/v1/writing/prompts?limit=` | 题目 + rubric |

```json
[
  {
    "id": "…",
    "title": "Explain a turning point in 180–220 words",
    "prompt": "…",
    "genre": "reflective essay",
    "level": "B2",
    "source_segment_id": "…",
    "rubric": {
      "criteria": [
        {"key": "task", "label": "任务完成", "weight": 0.4, "descriptors": ["…"]},
        {"key": "coherence", "label": "连贯衔接", "weight": 0.35, "descriptors": ["…"]},
        {"key": "language", "label": "语言准确", "weight": 0.25, "descriptors": ["…"]}
      ]
    },
    "created_at": "2026-12-06T05:00:00Z"
  }
]
```

> 上表四域共 16 条路由：听力 10（1 能力 + 9 业务）、口语 2、阅读 2、写作 2；对应 12 个业务端点。

## 4. 幂等、并发与一致性

| 场景 | 机制 |
| --- | --- |
| 事件重复提交 | `(session_id, client_event_id)` 唯一 + `ON CONFLICT DO NOTHING` |
| 会话重复结束 | `PATCH` 幂等，已结束再调用仍返回 `ended` |
| 同一会话并发写 | `seq` 由数据库 identity 生成，天然串行；不依赖客户端顺序 |
| 对齐修正并发 | 最后写入生效；P2 增加版本表与乐观锁 |
| 创建会话重复点击 | 每次生成新会话；前端按钮防抖，不做服务端去重（会话本来就允许多次） |

## 5. OpenAPI 与契约测试

- 快照：`api/openapi.json`（31 条路径）；CI 对比路径/方法集合，防止无意破坏。
- 契约测试：`tests/test_domain_contracts.py` 校验四域响应字段与类型；`tests/test_contract.py` 校验 OpenAPI 快照。
- 新增接口流程：
  1. 在 `api/domains/{domain}/schemas.py` 定义 Pydantic 模型；
  2. `service.py` 写 SQL（只用参数绑定，不拼字符串）；
  3. `router.py` 注册路由，补 `capabilities`；
  4. 更新 `api/openapi.json`（测试会提示）；
  5. 补测试与文档（本文件 + `docs/architecture/api-conventions.md` 如涉及通用约定）。

## 6. 本地调用示例

```bash
BASE=http://127.0.0.1:8000
SEG=$(curl -fsS $BASE/api/v1/listening/segments | python3 -c 'import sys,json;print(json.load(sys.stdin)[0]["id"])')

# 播放器载荷
curl -fsS "$BASE/api/v1/listening/segments/$SEG/player" | python3 -m json.tool | head -40

# 创建匿名会话
SESSION=$(curl -fsS -X POST "$BASE/api/v1/listening/sessions" \
  -H 'content-type: application/json' \
  -d "{\"segment_id\":\"$SEG\",\"preview_mode\":\"none\"}" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')

# 发一条事件
curl -fsS -X POST "$BASE/api/v1/listening/sessions/$SESSION/events" \
  -H 'content-type: application/json' \
  -d '{"events":[{"client_event_id":"demo-0001","event_type":"play","position_ms":0}]}'

# 会话汇总
curl -fsS "$BASE/api/v1/listening/sessions/$SESSION" | python3 -m json.tool
```

受保护写操作（对齐修正）需先登录拿到会话 Cookie 与 CSRF，再带 `X-CSRF-Token`；示例见 `docs/operations/listening-demo.md` §6。

## 7. 已知限制

1. 预看小测答案随 payload 下发，正式化需服务端判分。
2. 对齐查询不分页；单段 701 词可接受，多段/大数据需加 `limit/offset`。
3. 匿名 `anonymous_id` 可被伪造，只用于归属校验，不构成安全边界。
4. `PATCH /alignments` 无版本历史，修正覆盖原值；P2 增加版本表。
5. 四域 GET 无缓存头；生产部署应加 ETag/CDN 策略。
6. CORS 默认仅本地；生产需显式配置域名，不使用 `*` + 凭据组合。
