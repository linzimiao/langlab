# API 契约增量 v0.3：模块、语言、字幕、引导、口语、阅读、输出

> 状态：draft v0.3 · 最后校验：2026-12-06 · 负责人角色：工程
> 本文只描述 v0.3 **新增/变更**的接口；v0.2 的 31 条路径、错误包络、认证/CSRF、限流与幂等规则继续有效。
> 关联：`docs/architecture/domain-api-contracts.md`、`docs/architecture/api-conventions.md`、`docs/architecture/v0.3-module-architecture.md`、`docs/data-model-v0.3.md`。

## 1. 总则

### 1.1 不变的部分

| 项 | 继续使用 |
| --- | --- |
| Base URL | `/api/v1`，本地 `http://127.0.0.1:8000` |
| 编码 | `application/json; charset=utf-8` |
| 错误包络 | `{"error":{"code","message","request_id"}}` |
| 请求 ID | `X-Request-ID` 响应头与错误体一致 |
| 限流 | 默认 120 次/分钟/IP；新增长对话/评分单独限流 |
| 请求体 | JSON 默认 1 MiB；音频上传单独 10 MiB |
| 认证 | 匿名优先；Cookie 登录写操作校验 CSRF |
| 幂等 | 客户端 ID + 数据库唯一约束 |
| 时间 | 服务端 ISO 8601 UTC；媒体/评分区间毫秒整数 |

### 1.2 新增约定

- 新模块路径：`/api/v1/modules`、`/api/v1/languages`、`/api/v1/learner/*`、`/api/v1/subtitles/*`、`/api/v1/guidance/*`、`/api/v1/output/*`。
- 现有 `/api/v1/listening|speaking|reading|writing/*` 不变；新增能力挂在各自前缀下。
- 所有资源 ID 为 UUID 字符串；`language_tag` 为小写 BCP-47。
- 新增可空字段不升版本；删除/改语义走 `/v2` 或新端点。
- 响应中 `capabilities` 必须声明 `degraded` 项；前端不得把“未启用”当“404”。

### 1.3 新增错误码

| HTTP | `error.code` | 场景 |
| ---: | --- | --- |
| 409 | `module_disabled` | 请求的模块未启用 |
| 409 | `context_stale` | 引导/阅读上下文版本已变化，需要刷新 |
| 413 | `audio_too_large` | 音频超过 10 MiB |
| 415 | `unsupported_audio_type` | 非 `audio/wav`、`audio/webm`、`audio/mpeg`、`audio/mp4` |
| 422 | `unsupported_language` | 无可用语言包/能力 |
| 422 | `invalid_direction` | 口语方向不是 `forward|reverse` |
| 429 | `guidance_rate_limited` | 引导提问/生成超过限额 |
| 503 | `scoring_unavailable` | 评分器未配置/暂时不可用 |
| 503 | `language_pack_unavailable` | 语言包文件缺失/校验失败 |

错误示例：

```json
{
  "error": {
    "code": "unsupported_language",
    "message": "no assessment pack for language_tag=ja",
    "request_id": "b1d0c1f2-..."
  }
}
```

## 2. 模块注册表

### 2.1 `GET /api/v1/modules`

无认证。返回当前启用的模块、版本、端口依赖与降级信息。前端用它生成导航/路由；健康检查用它确认六模块装配。

```json
{
  "platform_version": "0.3.0",
  "modules": [
    {
      "id": "listening",
      "version": "0.3.0",
      "kind": "learning",
      "status": "enabled",
      "api_prefix": "/api/v1/listening",
      "requires": ["language.pack", "event.sink", "alignment.anchor"],
      "optional": ["subtitles.renderer", "guidance.assistant"],
      "provides": ["listening.player"],
      "slots": ["listening.player.overlay"],
      "capabilities_url": "/api/v1/listening/capabilities"
    },
    {
      "id": "guidance",
      "version": "0.3.0",
      "kind": "support",
      "status": "enabled",
      "api_prefix": "/api/v1/guidance",
      "requires": ["language.pack", "learner.context", "knowledge.base"],
      "optional": ["llm.adapter"],
      "provides": ["guidance.assistant", "guidance.dock"],
      "slots": ["app.shell.aside"],
      "capabilities_url": "/api/v1/guidance/capabilities"
    }
  ],
  "degraded": [
    {"module": "speaking", "missing": ["assessment.scoring"], "effect": "录音可用，评分按钮禁用"}
  ],
  "generated_at": "2026-12-06T00:00:00Z"
}
```

规则：

- 关闭的模块不出现在 `modules`，或 `status="disabled"`；前端两者都要兼容。
- `degraded` 只列**可选**端口/能力缺失；必需端口缺失时模块根本不注册。
- 该响应可缓存 60 秒；模块变更后前端刷新。

### 2.2 `GET /api/v1/{module}/capabilities`

保留 v0.2 形式，新增字段：

```json
{
  "domain": "speaking",
  "status": "mvp",
  "maturity": "beta",
  "tables": ["speaking.sessions", "speaking.attempts"],
  "endpoints": ["GET /api/v1/speaking/prompts", "..."],
  "features": ["forward/reverse imitation", "four-dimension scoring"],
  "next_steps": ["pronunciation model calibration"],
  "module_version": "0.3.0",
  "contract_version": "1.0",
  "degraded": ["assessment.scoring: local baseline only"]
}
```

## 3. 语言与学习者 repertoire

### 3.1 `GET /api/v1/languages`

```json
[
  {
    "tag": "en",
    "label_native": "English",
    "label_en": "English",
    "script": "Latn",
    "direction": "ltr",
    "packs": [{"version": "1.0.0", "status": "active", "capabilities": ["tokenize","phonology","morphology","syntax","prosody","assessment","ui"]}]
  },
  {
    "tag": "zh",
    "label_native": "中文",
    "label_en": "Chinese",
    "script": "Hani",
    "direction": "ltr",
    "packs": [{"version": "1.0.0", "status": "active", "capabilities": ["tokenize","ui"]}]
  }
]
```

### 3.2 `GET /api/v1/languages/{tag}/pack`

返回语言包清单与能力；不返回模型文件/密钥。

```json
{
  "tag": "en",
  "version": "1.0.0",
  "status": "active",
  "capabilities": ["tokenize","phonology","morphology","syntax","prosody","assessment","ui"],
  "fallback_tag": null,
  "script": "Latn",
  "direction": "ltr",
  "ui_messages_url": "/api/v1/languages/en/ui",
  "checksum": "sha256:..."
}
```

`GET /api/v1/languages/{tag}/ui` 返回消息字典；缺失 key 由前端回退到 `en`，不返回 500。

### 3.3 `GET /api/v1/learner/languages`

匿名需 `?anonymous_id=<uuid>`；登录用户用 Cookie。响应：

```json
{
  "repertoire": [
    {"language_tag": "zh", "role": "native", "priority": 1, "proficiency": "native", "is_active": false},
    {"language_tag": "en", "role": "target", "priority": 1, "proficiency": "B2", "is_active": true},
    {"language_tag": "ja", "role": "known", "priority": 2, "proficiency": "B1", "is_active": false}
  ],
  "active_target": "en",
  "native": "zh"
}
```

### 3.4 `PUT /api/v1/learner/languages`

整体替换 repertoire（幂等）；写操作，登录用户需 CSRF；匿名需 `anonymous_id`。

```json
{
  "anonymous_id": "8d1f0f8e-...",
  "languages": [
    {"language_tag": "zh", "role": "native", "priority": 1, "proficiency": "native"},
    {"language_tag": "en", "role": "target", "priority": 1, "proficiency": "B2"},
    {"language_tag": "ja", "role": "known", "priority": 2, "proficiency": "B1"}
  ],
  "active_target": "en"
}
```

规则：

- 至少一个 `role="native"`、一个 `role="target"`；
- 同一 `language_tag` 不能在同一角色重复；
- `active_target` 必须对应一个 `role="target"` 条目；
- 语言不存在/包不可用返回 `422 unsupported_language`；
- 成功后返回 §3.3 结构。

### 3.5 `POST /api/v1/learner/languages/active-target`

```json
{"language_tag": "ja"}
```

切换当前目标语言；不删除其他 target 历史。响应同 §3.3。

## 4. 字幕模块

### 4.1 `GET /api/v1/subtitles/capabilities`

```json
{
  "module": "subtitles",
  "status": "mvp",
  "contract_version": "1.0.0",
  "source_modules": ["listening"],
  "modes": ["faithful", "clean", "dual", "rewritten"],
  "layers": [
    {"id": "tone", "label": "语调"},
    {"id": "stress", "label": "重音"},
    {"id": "pause", "label": "停顿"},
    {"id": "filler", "label": "填充词"},
    {"id": "repair", "label": "修正"},
    {"id": "linking", "label": "连读弱读"},
    {"id": "syntax", "label": "句法层级"}
  ],
  "features": [
    "data-only RenderDocument (no HTML)",
    "token anchors for precise seek",
    "fold groups shared by subtitles and reading",
    "seven visual encodings: tone, stress, pause, filler, repair, linking, syntax"
  ],
  "next_steps": ["persisted subtitle preferences", "reading rewrite spans", "streaming render"]
}
```

### 4.2 `GET /api/v1/subtitles/documents/{document_id}`

返回文档元数据与可用层，不含全部 token（避免大响应）。

```json
{
  "id": "…",
  "source_module": "listening",
  "source_id": "…",
  "language_tag": "en",
  "version": "v1",
  "status": "published",
  "duration_ms": 224600,
  "layer_config": {
    "available": ["text","tone","pause","repair","connected","syntax"],
    "default": ["text","pause","connected"]
  }
}
```

### 4.3 `GET /api/v1/subtitles/documents/{id}/render?mode=faithful&layers=tone,pause`

`mode` ∈ `faithful|clean|dual|rewritten`；`layers` 逗号分隔，缺省用偏好/默认。响应见架构文档 §8.2 的 `SubtitleRender`，核心字段：

```json
{
  "document_id": "…",
  "language_tag": "en",
  "script": "Latn",
  "direction": "ltr",
  "mode": "faithful",
  "layers": [{"id":"text","enabled":true},{"id":"tone","enabled":true}],
  "tokens": [
    {"id":"…","ordinal":0,"text":"I am","start_ms":2840,"end_ms":3080,
     "tone":"neutral","pause_after_ms":120,"flags":["contraction"],
     "phenomena":[{"kind":"contraction","spoken_text":"I'm"}],
     "syntax_depth":1,"fold_group_id":"…",
     "anchor":{"segment_id":"…","alignment_unit_id":"…","start_ms":2840,"end_ms":3080}}
  ],
  "fold_groups": [{"id":"…","kind":"contraction","label_key":"subtitle.fold.contraction",
                   "default_collapsed":false,"member_token_ids":["…"]}]
}
```

规则：

- token 必须覆盖原文每个词；不允许服务端返回 HTML。
- 折叠组只表达呈现关系；`clean` 模式也不能改变词序。
- 无权限/不存在返回 404；文档存在但语言包缺失返回 503 `language_pack_unavailable`。

### 4.4 `GET /api/v1/subtitles/documents/by-source?source_module=listening&source_id=…`

按来源取文档；不存在时可懒创建（内容管线权限）。响应同 §4.2；`201` 表示新建。

### 4.5 `GET/PATCH /api/v1/subtitles/preferences`

`GET` 返回当前偏好；`PATCH` 合并更新：

```json
{
  "anonymous_id": "8d1f0f8e-...",
  "document_id": null,
  "mode": "faithful",
  "layer_states": {"tone": true, "pause": true, "syntax": false}
}
```

规则：`document_id=null` 表示全局；同一 owner/document 唯一；登录写需 CSRF；`anonymous_id` 仅用于归属，不是认证。阶段 2 尚未实现该偏好端点。

### 4.6 `POST /api/v1/subtitles/events`

批量写入字幕交互事件，固定 `module_id=subtitles`；一次 1–100 条，返回 `accepted / duplicates / event_ids`。

```json
{
  "session_id": "3f1c8b7a-...",
  "anonymous_id": "8d1f0f8e-...",
  "events": [
    {
      "client_event_id": "evt-1a2b3c4d",
      "event_type": "subtitle_anchor_click",
      "schema_version": "1.0",
      "experiment_id": null,
      "variant": "clean",
      "content_item_id": "reading:demo:clean",
      "annotation_id": "rd-s1-t01",
      "model_version": "reading-demo-rules-v1",
      "payload": {"token_id": "rd-s1-t01", "start_ms": 2840}
    }
  ]
}
```

规则：

- 幂等键 `(module_id, session_id, client_event_id)`；重复事件计入 `duplicates`，不报错。
- 事件表 append-only；`schema_version`、`experiment_id`、`variant`、`content_item_id`、`annotation_id`、`model_version` 为研究层预留字段，均可空（`schema_version` 默认 `1.0`）。
- 本轮只写事件，不提供研究查询/指标接口；后续研究层直接读同一张表。

## 5. 引导模块

### 5.1 `POST /api/v1/guidance/sessions`

创建一次引导会话；上下文由前端摘要 + 服务端补充。

```json
{
  "anonymous_id": "8d1f0f8e-...",
  "module_id": "listening",
  "context_type": "anchor",
  "context_id": "unit-uuid",
  "target_language_tag": "en",
  "native_language_tag": "zh",
  "context_snapshot": {
    "segment_id": "…",
    "alignment_unit_id": "…",
    "position_ms": 2840,
    "surface": "commitment",
    "sentence": "Commitment is number one.",
    "recent_events": ["loop_start","loop_complete","unit_click"]
  }
}
```

响应 `201`：

```json
{
  "id": "…",
  "module_id": "listening",
  "status": "active",
  "native_language_tag": "zh",
  "suggestions": [
    {"id":"…","trigger":"loop_repeat","title":"这个词你循环了 3 次","body":"要听一下连读拆解吗？","priority":10}
  ],
  "started_at": "2026-12-06T00:00:00Z"
}
```

规则：

- 上下文只接受摘要；服务端丢弃疑似 PII 字段（邮箱/电话/地址）。
- 同一会话可复用；前端切换锚点时创建新会话或 `PATCH` 更新上下文（见 §5.4）。
- 匿名优先；登录后 `user_id` 自动关联。

### 5.2 `POST /api/v1/guidance/sessions/{id}/turns`

```json
{
  "client_turn_id": "turn-20261206-0001",
  "question": "为什么这里读成 d'you？",
  "mode": "explain",
  "selected_text": "do you"
}
```

`mode` ∈ `explain|deep_dive|practice|translate`。响应：

```json
{
  "turn_id": "…",
  "role": "assistant",
  "kind": "answer",
  "content_md": "这里 do you 在快速口语中弱化为 d'you……",
  "citations": [
    {"type": "alignment_unit", "id": "…", "label": "do you → d'you"},
    {"type": "knowledge_item", "id": "…", "label": "weak form"}
  ],
  "followups": ["听一下这句", "再造一个句子"],
  "model": "local-rules",
  "latency_ms": 24
}
```

规则：

- `client_turn_id` 8–80 字符，会话内唯一；重复提交返回原回答 + `duplicate=true`。
- 每次提问限流 20 次/分钟/actor；超过 429 `guidance_rate_limited`。
- 无引用时 `content_md` 必须包含“待核实”，不得给确定性词源结论。
- 回答 Markdown 由前端安全渲染（禁用原始 HTML）。

### 5.3 `GET /api/v1/guidance/sessions/{id}`

返回会话、轮次摘要、提示状态；匿名需 `?anonymous_id=`。

### 5.4 `PATCH /api/v1/guidance/sessions/{id}`

更新上下文（锚点/文章/草稿变化）：

```json
{
  "context_type": "anchor",
  "context_id": "new-unit-uuid",
  "context_snapshot": {"position_ms": 5100, "surface": "commitment"}
}
```

服务端比较 `context_version`；过期返回 `409 context_stale`，前端刷新后重试。

### 5.5 `GET /api/v1/guidance/suggestions?module_id=&context_id=`

返回当前可展示的主动提示（已按优先级/频控过滤）：

```json
{
  "suggestions": [
    {"id":"…","trigger":"score_low","dimension":"prosody","title":"重音再明显一点","body":"这句话的 stress 在 com-MIT-ment。","action":{"type":"open_guidance","prompt":"帮我拆一下重音"}}
  ],
  "suppressed": 2
}
```

### 5.6 `POST /api/v1/guidance/suggestions/{id}/feedback`

```json
{"action": "shown|dismissed|accepted", "reason_code": "not_helpful"}
```

`shown` 用于频控计数；`dismissed` 后 24h 不重复；`accepted` 打开对应引导。

### 5.7 `POST /api/v1/guidance/feedback`

```json
{"turn_id":"…","helpful":false,"reason_code":"wrong","comment":"词源不对"}
```

`turn_id` 与 `suggestion_id` 二选一；`comment` ≤200 字。

### 5.8 `GET /api/v1/guidance/knowledge?language=en&lemma=commitment&kind=root`

返回已审核/待审核知识条目；无结果返回 `200 {"items":[]}`，不编造。

## 6. 口语模块

### 6.1 `GET /api/v1/speaking/segments/{segment_id}/practice?direction=forward|reverse&level=sentence`

```json
{
  "segment_id": "…",
  "target": {
    "unit_id": "…",
    "level": "sentence",
    "text": "I am Ksenia and I am joined today by Nick White.",
    "spoken_text": "I'm Ksenia and I'm joined today by Nick White.",
    "start_ms": 2840,
    "end_ms": 5400,
    "audio_url": "/media/demo/seg01/seg01_16k_mono.wav"
  },
  "direction": "reverse",
  "playback": {"min": 0.25, "max": 1.0, "step": 0.25},
  "rubric_version": "speech-1.0",
  "dimensions": ["segmental","prosody","fluency","completeness"]
}
```

规则：

- 倒放只支持 0.25–1.0 倍速（倒放加速无意义且易失真）；正放 0.25–2.0。
- 倒放音频由客户端从已解码 buffer 生成，不上传服务端；服务端只返回原始音频 URL 与方向语义。
- 目标必须是已校对（`is_verified=true`）的句/词/现象，避免拿错误对齐评分。

### 6.2 `POST /api/v1/speaking/uploads`

`multipart/form-data`：`file`（音频）、`duration_ms`、`anonymous_id`。限制：

- 10 MiB；`audio/wav|webm|mpeg|mp4`；时长 ≤120 秒；
- 默认 `retention=ephemeral`：评分后删除原始文件，只留 `audio_asset_id` 墓碑；
- 返回 `201 {"audio_asset_id":"…","duration_ms":3200,"retention":"ephemeral"}`。

匿名允许；登录用户带 CSRF。上传不计入 1 MiB JSON 限制，但单独限流 10 次/分钟。

### 6.3 `POST /api/v1/speaking/sessions`

```json
{
  "anonymous_id": "8d1f0f8e-...",
  "segment_id": "…",
  "target_unit_id": "…",
  "mode": "imitation",
  "target_language_tag": "en",
  "native_language_tag": "zh"
}
```

响应 `201` 会话；`mode` ∈ `shadow|imitation|free|reverse`。

### 6.4 `POST /api/v1/speaking/sessions/{session_id}/attempts`

```json
{
  "client_attempt_id": "attempt-20261206-0001",
  "target_unit_id": "…",
  "direction": "reverse",
  "playback_rate": 0.75,
  "audio_asset_id": "…",
  "duration_ms": 3200,
  "rubric_version": "speech-1.0",
  "output_draft_id": null
}
```

同步评分（MVP）响应 `201`：

```json
{
  "attempt_id": "…",
  "status": "scored",
  "direction": "reverse",
  "rubric_version": "speech-1.0",
  "scores": [
    {"dimension":"segmental","score":72.0,"weight":0.35,"confidence":0.78},
    {"dimension":"prosody","score":64.0,"weight":0.25,"confidence":0.66},
    {"dimension":"fluency","score":81.0,"weight":0.20,"confidence":0.82},
    {"dimension":"completeness","score":93.0,"weight":0.20,"confidence":0.91}
  ],
  "overall": 75.5,
  "feedback": [
    {"id":"…","dimension":"prosody","severity":"warn","start_ms":120,"end_ms":480,
     "message_key":"speaking.feedback.stress","suggestion":"重音落在 MIT 上，再明显一点。"}
  ]
}
```

规则：

- `client_attempt_id` 会话内唯一；重复返回已有结果（`duplicate=true`），不重复扣费/评分。
- 四个维度必须齐全；权重和=1；总分由服务端计算，客户端不传。
- 评分器不可用返回 `503 scoring_unavailable`，`attempt.status="recorded"`，稍后可重试。
- 正放/倒放使用同一 `rubric_version`；评分器内部做方向归一化，响应带 `direction` 便于审计。
- 原始录音默认不返回 URL；如需复盘，用户显式开启保存。

### 6.5 `GET /api/v1/speaking/attempts/{attempt_id}`

返回 §6.4 结构 + `created_at`、`audio_retention`。匿名需 `?anonymous_id=`；越权 404。

### 6.6 `POST /api/v1/speaking/feedback/{feedback_id}/adoption`

```json
{
  "client_adoption_id": "adopt-20261206-0001",
  "action": "retry",
  "new_attempt_id": "…"
}
```

- `retry` 必须带 `new_attempt_id`；`accept`/`dismiss` 不带。
- 幂等：`(feedback_id, client_adoption_id)` 唯一；重复返回原记录。
- 采纳数据用于“建议是否有效”，不改变历史分数。

### 6.7 `GET /api/v1/speaking/rubrics/{version}`

返回四维定义、权重、描述符、方向归一化说明；供前端展示“评分标准一致”。

## 7. 阅读模块

### 7.1 `GET /api/v1/reading/documents/{document_id}?mode=faithful`

```json
{
  "id": "…",
  "segment_id": "…",
  "language_tag": "en",
  "mode": "faithful",
  "title": "…",
  "lines": [
    {
      "id": "…",
      "ordinal": 1,
      "speaker": "Ksenia",
      "start_ms": 66,
      "end_ms": 2560,
      "raw_text": "Welcome back to the Sit Down, powered by HQTS.",
      "clean_text": "Welcome back to the Sit Down, powered by HQTS.",
      "annotations": [
        {"id":"…","start_char":0,"end_char":7,"kind":"filler","expanded_text":null,"fold_group_id":"…"}
      ]
    }
  ],
  "fold_groups": [
    {"id":"…","kind":"filler","label_key":"reading.fold.filler","default_collapsed":true}
  ]
}
```

规则：

- `raw_text` 100% 忠实；`clean_text` 只删除/展开标注，不改变词序。
- 每个 token/annotation 带 `alignment_unit_id` 或行级锚点，支持点击 seek。
- `mode=rewritten` 返回改写文档；对照接口见 §7.2。

### 7.2 `GET /api/v1/reading/documents/{id}/compare?level=word|chunk|sentence`

```json
{
  "document_id": "…",
  "level": "chunk",
  "source_version": "v1",
  "rewrite_version": "v1",
  "spans": [
    {
      "id": "…",
      "change_type": "replace",
      "source": {"start_char": 12, "end_char": 28, "text": "really important"},
      "target": {"start_char": 12, "end_char": 24, "text": "crucial"},
      "note": "书面改写：更正式，核心含义不变",
      "alignment_unit_id": "…"
    }
  ]
}
```

`source`/`target` 文本由服务端按字符偏移切片返回，避免前端重复计算；`change_type` ∈ `add|remove|replace|move`。

### 7.3 `POST /api/v1/reading/sessions`

```json
{
  "anonymous_id": "8d1f0f8e-...",
  "document_id": "…",
  "mode": "faithful",
  "target_language_tag": "en",
  "native_language_tag": "zh"
}
```

响应 `201` 会话；`PATCH /reading/sessions/{id}` 结束并写 `wpm`、`comprehension`（可空）。

## 8. 输出与写作

### 8.1 `GET /api/v1/output/drafts?modality=writing&status=draft`

返回当前学习者的草稿列表；匿名需 `?anonymous_id=`。

### 8.2 `POST /api/v1/output/drafts`

```json
{
  "anonymous_id": "8d1f0f8e-...",
  "modality": "writing",
  "topic_id": "…",
  "target_language_tag": "en",
  "native_language_tag": "zh",
  "stage": "mixed",
  "title": "A turning point",
  "content": {"blocks":[{"id":"b1","type":"paragraph","text":"I learned to ...","language_tag":"en"}]}
}
```

响应 `201` 草稿；`stage` 可从 `word` 逐步升级，服务端不强制一次性完整。

### 8.3 `PATCH /api/v1/output/drafts/{id}`

更新标题、内容、阶段、主题；带 `If-Match`/`version` 乐观锁（v0.3 可选，v0.4 强制）。冲突返回 `409 context_stale`。

### 8.4 `POST /api/v1/output/drafts/{id}/items`

```json
{
  "items": [
    {"ordinal":1,"item_kind":"learned","text":"commitment","language_tag":"en","source_item_id":"…"},
    {"ordinal":2,"item_kind":"native","text":"（我想表达“主动承担”）","language_tag":"zh"},
    {"ordinal":3,"item_kind":"connector","text":"because","language_tag":"en"}
  ]
}
```

用于“从已学内容自由组合”；`source_item_id` 指向 `core.learner_items`，可空。批量插入幂等：`(draft_id, ordinal)` 唯一，重复返回已存在条目。

### 8.5 `POST /api/v1/output/drafts/{id}/submit`

```json
{"modality":"writing","prompt_id":"…"}
```

- 写作：创建/更新 `writing.submissions`，带 `output_draft_id`，返回 rubric 反馈占位。
- 口语：创建 `speaking.attempts`（`output_draft_id`），进入评分。
- 提交幂等：同一 draft 重复提交返回同一 submission/attempt，不重复评分。

### 8.6 `GET /api/v1/learner/items?language=en&status=learning&limit=50`

```json
{
  "items": [
    {"id":"…","item_type":"chunk","item_id":"…","text":"take ownership","language_tag":"en","mastery":0.62,"status":"learning","evidence_count":7,"last_seen_at":"…"}
  ],
  "total": 1
}
```

用于写作/口语的“已学条目”选择器；只返回当前学习者数据。

### 8.7 `GET/PUT /api/v1/learner/topics`

兴趣/目标主题；`PUT` 整体替换，带 `kind=interest|goal`、`weight`。引导与输出共用。

## 9. 认证、CSRF 与幂等矩阵

| 端点 | 认证 | CSRF | 幂等键 |
| --- | --- | --- | --- |
| `GET /modules`、`GET /languages`、`GET /subtitles/documents/*` | 无 | 无 | — |
| `GET /learner/languages` | 可选（匿名 query） | 无 | — |
| `PUT /learner/languages`、`POST /learner/languages/active-target` | 可选 | Cookie 时必须 | 整体替换幂等 |
| `PATCH /subtitles/preferences` | 可选 | Cookie 时必须 | 合并写，最后写入生效 |
| `POST /guidance/sessions` | 可选 | Cookie 时必须 | 同一 `client_session_id` 可复用 |
| `POST /guidance/sessions/{id}/turns` | 可选 | Cookie 时必须 | `client_turn_id` |
| `POST /guidance/feedback`、`suggestions/{id}/feedback` | 可选 | Cookie 时必须 | 一次反馈，重复覆盖 |
| `POST /speaking/uploads` | 可选 | Cookie 时必须 | 文件 SHA-256 可去重 |
| `POST /speaking/sessions` | 可选 | Cookie 时必须 | 每次新会话；前端防抖 |
| `POST /speaking/.../attempts` | 可选 | Cookie 时必须 | `client_attempt_id` |
| `POST /speaking/feedback/{id}/adoption` | 可选 | Cookie 时必须 | `client_adoption_id` |
| `POST /reading/sessions` | 可选 | Cookie 时必须 | 每次新会话 |
| `GET/POST/PATCH /output/drafts` | 可选 | Cookie 时必须（写） | `version` 乐观锁 |
| `POST /output/drafts/{id}/items` | 可选 | Cookie 时必须 | `(draft_id, ordinal)` |
| `POST /output/drafts/{id}/submit` | 可选 | Cookie 时必须 | 同一 draft 只生成一个 submission |

越权访问统一 404（不泄露存在性）；CSRF 失败 403；匿名 ID 不是认证，仅归属校验。

## 10. 契约测试与版本

新增 OpenAPI tag：

- `modules`、`languages`、`learner`、`subtitles`、`guidance`、`output`。
- 现有 `listening/speaking/reading/writing` 保持。

契约测试至少覆盖：

1. `GET /modules` 包含六个模块（启用时）且 `degraded` 结构正确；
2. 语言切换后 `capabilities` 的 `unsupported_language` 行为；
3. 字幕 render 的 token 顺序/折叠组/锚点字段；
4. 引导回答必带 `citations` 或“待核实”标记；
5. 口语四维分数齐全、权重和=1、正反方向 `rubric_version` 一致；
6. 阅读 `raw_text` 与 `clean_text` 词序一致（去标注后）；
7. 输出草稿 item 复用 `source_item_id` 可追溯；
8. 所有写接口幂等重放不产生重复行；
9. `public` 表数量/旧路径不变。

版本策略：`/api/v1` 内新增端点/可选字段不升版本；删除字段、改变语义、改变错误码含义升 `/v2` 或新端点。OpenAPI 快照在 CI 中比较路径/方法集合，新增端点必须显式更新快照与测试。

## 11. 本地调用示例

```bash
BASE=http://127.0.0.1:8000

# 模块清单
curl -fsS $BASE/api/v1/modules | python3 -m json.tool

# 语言列表
curl -fsS $BASE/api/v1/languages | python3 -m json.tool

# 字幕渲染（需要文档 ID）
curl -fsS "$BASE/api/v1/subtitles/documents/$DOC/render?mode=faithful&layers=tone,pause" | python3 -m json.tool

# 引导提问
curl -fsS -X POST $BASE/api/v1/guidance/sessions \
  -H 'content-type: application/json' \
  -d '{"module_id":"listening","context_type":"anchor","context_id":"'$UNIT'","target_language_tag":"en","native_language_tag":"zh"}'

# 口语练习目标（倒放）
curl -fsS "$BASE/api/v1/speaking/segments/$SEG/practice?direction=reverse&level=sentence" | python3 -m json.tool

# 输出草稿
curl -fsS -X POST $BASE/api/v1/output/drafts \
  -H 'content-type: application/json' \
  -d '{"modality":"writing","target_language_tag":"en","native_language_tag":"zh","stage":"mixed","content":{"blocks":[]}}'
```

音频上传示例：

```bash
curl -fsS -X POST $BASE/api/v1/speaking/uploads \
  -F "file=@sample.webm;type=audio/webm" \
  -F "duration_ms=3200"
```

## 12. 已知限制

1. 引导默认本地规则；LLM 适配器可选，未配置时回答覆盖面有限。
2. 口语评分同步执行，长录音可能超时；MVP 限制 120 秒。
3. 倒放评分的一致性需要固定测试集校准，API 只保证同一 rubric/方向字段。
4. 字幕 render 一次返回整段 token；多段/长内容需分页或分块（v0.4）。
5. 阅读对照基于字符偏移；多语言组合字符/emoji 需按 grapheme 处理（P1）。
6. 输出草稿的乐观锁 v0.3 可选，v0.4 强制。
7. 语言包能力不全会显式降级；前端必须处理 `degraded`，不能假设全能力。
