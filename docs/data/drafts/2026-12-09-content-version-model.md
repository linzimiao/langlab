# Content Version 模型 Schema 草案（2026-12-09）

- 状态：草案（设计评审用；未建表、未迁移、未改 API）
- 关联：ADR 0017、ADR 0018、ADR 0019、ADR 0020、ADR 0021、ADR 0022、ADR 0023、ADR 0024、ADR 0025
- SQL 草案：`docs/data/drafts/sql/2026-12-09-content-version-model.draft.sql`
- 前置/下游：`core.transcript_versions` 见 `docs/data/drafts/2026-12-09-transcript-version-token.md`；`core.attempts` 见 `docs/data/drafts/2026-12-09-attempt-error-fingerprint.md`。

## 1. 目标与边界

1. 用一条通用版本链承载字幕、对齐、转写、Material Brief、知识条目等 canonical 内容。
2. 发布可见性只有一个真相：`PublishedPointer`；读取方不再各自解释 `version/is_current`。
3. 回滚 = 新建版本并移动指针，不删除历史、不改写旧版本。
4. 学习者改动默认进 `PersonalOverlay`；建议修改走 `ChangeSet` 审核。
5. 派生数据（掩码建议、推荐、评分、难度、自动分段）记录模型/输入版本，可重算，不冒充 canonical。
6. 知识条目（词根词缀、拼读组合、语块、句型）同样版本化；定义变化先做影响分析，素材可 pin 旧版本。

不在本草案范围：具体迁移脚本执行、审核后台 UI、生成任务队列、配额、AI 训练同意流程（见 ADR 0026）。

## 2. 对象模型

```
core.content_items (identity)
  └── core.content_versions (immutable version chain)
        ├── core.change_sets (reviewable change batch)
        ├── core.content_version_status_events (append-only status log)
        ├── core.published_pointers (one current published version per key)
        ├── detail tables:
        │     core.transcript_versions
        │     listening.material_briefs (future)
        │     guidance.knowledge_entries (current projection + content_version_id)
        │     public.subtitle_versions / core.alignment_versions (legacy payload, referenced)
        └── core.content_pins (materials pin old knowledge definitions)

core.personal_overlays      (per-user, private, not published)
core.personal_snapshots     (per-user undo/restore; selection/playback/mask/lens)
core.derived_artifacts      (model-versioned, recomputable)
```

关键原则：

- `content_items` 只负责“这是哪个内容”；`content_versions` 负责“这是哪一版”；`published_pointers` 负责“现在给学习者看哪一版”。
- 详情表（transcript/brief/knowledge）通过 `content_version_id` 一对一挂到版本；通用表不复制详情内容。
- 旧表（subtitle/alignment）继续作为不可变 payload；新版本链通过 `payload_ref` / metadata 引用其 id，迁移后再评估是否加 `content_version_id` 列。

## 3. 与现有表的关系

| 现有对象 | 处理 | 原因与联动 |
| --- | --- | --- |
| `core.content_items` | **复用** | 全局内容身份；`content_versions.content_item_uuid` 指向它；不为版本另建 identity |
| `public.subtitle_versions` | **复用，不改结构** | 已有不可变整轨文本 + `content_hash`；`kind='subtitle'` 的 ContentVersion 通过 `payload_ref` 引用其 id；hash 必须一致 |
| `core.alignment_versions` | **复用，不改结构** | 已有不可变对齐整轨；`kind='alignment'` 的 ContentVersion 引用其 id；`transcript_version_id` 由转写草案新增 |
| `core.transcript_versions` | **新增（转写草案）** | `content_version_id` 一对一；surface/normalized/interpretation 各自成为版本 |
| `listening.material_briefs` | **扩展（ADR 0022 落地时）** | 新增可空 `content_version_id` / `transcript_version_id`；`version/is_current` 保留兼容周期；brief 作为 `kind='brief'` 详情 |
| `guidance.knowledge_entries` | **扩展** | 新增可空 `content_version_id` 指向当前定义版本；现有字段保留为投影；定义的历史版本在 `content_versions.payload` |
| `core.activity_events` | **扩展事件白名单** | `change_set_created/updated/approved/rejected`、`content_version_created/status_changed/published/superseded/retracted`、`content_pinned`、`personal_overlay_updated`、`personal_snapshot_created`、`derived_artifact_recomputed`；同事务双写 |
| `public.mastery_states` | **不在本草案** | 掌握度扩展见尝试草案；版本链只提供 `content_version_id` 绑定 |
| `speaking.attempts` | **下游引用（尝试草案）** | 新增 `learning_attempt_id`；attempts 绑定 `content_version_id`，不改口语评分表 |

## 4. 表定义

### 4.1 `core.change_sets`

一次可评审的变更批次。

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `content_item_uuid` | uuid NOT NULL REFERENCES `core.content_items(id)` ON DELETE RESTRICT | 目标内容 |
| `kind` | text NOT NULL | `subtitle/alignment/transcript/brief/knowledge_entry/...` |
| `language` | text，可空 | 变更涉及的语言；多语言可为空 |
| `title` | text NOT NULL | 变更标题 |
| `description` | text | 变更说明/理由 |
| `author_id` | uuid REFERENCES `users(id)` ON DELETE SET NULL | 提交人；AI 时为空 |
| `author_kind` | text NOT NULL CHECK (`user/ai/system/import`) | 来源类型 |
| `source` | text | 具体工具/模型/脚本 |
| `status` | text NOT NULL DEFAULT `'draft'` CHECK (`draft/in_review/approved/rejected/merged/abandoned`) | 审核状态 |
| `diff` | jsonb NOT NULL DEFAULT `'{}'` | 结构化 diff；大文件用引用 |
| `impact_analysis` | jsonb NOT NULL DEFAULT `'{}'` | 影响范围：引用该内容的素材/occurrence/题目/尝试 |
| `base_content_version_id` | uuid REFERENCES `core.content_versions(id)` ON DELETE RESTRICT | 变更基于哪一版 |
| `reviewed_by` | uuid REFERENCES `users(id)` ON DELETE SET NULL | |
| `reviewed_at` | timestamptz | |
| `created_at / updated_at` | timestamptz | |

约束与索引：

- `(content_item_uuid, status, created_at DESC)`、`(author_id)`、`(base_content_version_id)` 索引。
- `CHECK (status <> 'approved' OR reviewed_by IS NOT NULL)`；`CHECK (status <> 'rejected' OR description IS NOT NULL)`。
- 触发器校验 `base_content_version_id` 与 `content_item_uuid/kind` 一致（若不为空）。
- ChangeSet 是“提议”，不是版本；批准后才创建/关联 ContentVersion。

### 4.2 `core.content_versions`

不可变版本节点。

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `content_item_uuid` | uuid NOT NULL REFERENCES `core.content_items(id)` ON DELETE RESTRICT | |
| `kind` | text NOT NULL | 与 ChangeSet/详情一致 |
| `language` | text NOT NULL DEFAULT `'en'` | 版本语言；非语言内容用 `und` 或约定代码 |
| `version_no` | integer NOT NULL CHECK (>0) | 同一 `(item, kind, language)` 内递增 |
| `parent_version_id` | uuid REFERENCES `core.content_versions(id)` ON DELETE RESTRICT | 版本树父节点；回滚/分支 |
| `change_set_id` | uuid REFERENCES `core.change_sets(id)` ON DELETE SET NULL | 由哪个变更产生 |
| `status` | text NOT NULL DEFAULT `'draft'` CHECK (`draft/reviewed/published/superseded/rejected/retracted`) | 状态机见 §5 |
| `content_hash` | char(64) NOT NULL CHECK (`^[0-9a-f]{64}$`) | canonical payload + 详情引用的 sha256 |
| `payload` | jsonb NOT NULL DEFAULT `'{}'` | 小型 canonical 内容（如知识条目定义） |
| `payload_ref` | text | 大内容/详情表引用；如 `subtitle_version:<uuid>` |
| `source` | text NOT NULL CHECK (`human/ai/llm/asr/platform/import/hybrid/system`) | |
| `model_version` / `prompt_version` | text | AI 生成时记录 |
| `confidence` | numeric(4,3) CHECK (0–1) | 整体置信度；不作为正确性证明 |
| `review_note` | text | 审核意见 |
| `reviewed_by` | uuid REFERENCES `users(id)` ON DELETE SET NULL | |
| `reviewed_at` / `published_at` | timestamptz | |
| `created_by` | uuid REFERENCES `users(id)` ON DELETE SET NULL | |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |
| `metadata` | jsonb NOT NULL DEFAULT `'{}'` | 旧版本 id、迁移标记、影响分析引用 |

约束与索引：

- `UNIQUE (content_item_uuid, kind, language, version_no)`。
- `CHECK (parent_version_id IS NULL OR parent_version_id <> id)`。
- `CHECK (status <> 'published' OR (published_at IS NOT NULL AND (reviewed_by IS NOT NULL OR source IN ('system','import'))))`：人工发布必须有审核人；baseline 迁移例外。
- `CHECK (status <> 'rejected' OR review_note IS NOT NULL)`。
- 索引：`(content_item_uuid, kind, language, status, version_no DESC)`、`(content_hash)`、`(change_set_id)`、`(parent_version_id)`。
- `content_hash` 不设全表唯一：回滚/重建可能产生相同 payload 的新版本；用 hash 做校验与缓存，不靠它替代版本号。
- 触发器：禁止 DELETE；`status <> 'draft'` 时禁止修改 `content_hash/payload/payload_ref/version_no/parent_version_id/change_set_id/kind/language`；允许状态/审核字段变化。
- 同一 `(item, kind, language)` 同时最多一个 `published`；由 `published_pointers` 唯一约束保证，版本行本身不另建 `is_current`。

### 4.3 `core.content_version_status_events`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `content_version_id` | uuid NOT NULL REFERENCES `core.content_versions(id)` ON DELETE RESTRICT | |
| `from_status` | text | 新建时为空 |
| `to_status` | text NOT NULL | |
| `actor_id` | uuid REFERENCES `users(id)` ON DELETE SET NULL | 系统/迁移可为空 |
| `reason` | text | |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |

- `CHECK (from_status IS NULL OR from_status <> to_status)`。
- append-only：禁止 UPDATE/DELETE。
- 索引 `(content_version_id, created_at)`、`(to_status, created_at)`。
- 状态变更必须与 `content_versions.status` 更新同一事务写入；应用层负责。

### 4.4 `core.published_pointers`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `content_item_uuid` | uuid NOT NULL REFERENCES `core.content_items(id)` ON DELETE RESTRICT | |
| `kind` | text NOT NULL | |
| `language` | text NOT NULL | |
| `content_version_id` | uuid NOT NULL REFERENCES `core.content_versions(id)` ON DELETE RESTRICT | 当前发布版本 |
| `previous_content_version_id` | uuid REFERENCES `core.content_versions(id)` ON DELETE SET NULL | 上一次指针目标；只作审计 |
| `published_by` | uuid REFERENCES `users(id)` ON DELETE SET NULL | |
| `published_at` | timestamptz NOT NULL DEFAULT now() | |
| `updated_at` | timestamptz NOT NULL DEFAULT now() | |

- `UNIQUE (content_item_uuid, kind, language)`：一个 key 只有一个当前发布。
- 触发器 `core.published_pointer_guard()`：目标版本必须 `status='published'`，且 `content_item_uuid/kind/language` 与指针一致。
- 指针移动只改 `content_version_id/previous_content_version_id/published_by/published_at/updated_at`；不删除指针行。
- 读取视图 `core.v_published_contents` 只返回指针目标。

### 4.5 `core.personal_overlays`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `user_id` | uuid NOT NULL REFERENCES `users(id)` ON DELETE CASCADE | |
| `content_item_uuid` | uuid NOT NULL REFERENCES `core.content_items(id)` ON DELETE CASCADE | |
| `kind` | text NOT NULL | 与 canonical kind 对齐 |
| `language` | text NOT NULL | |
| `base_content_version_id` | uuid REFERENCES `core.content_versions(id)` ON DELETE SET NULL | 基于哪一版修改 |
| `overlay` | jsonb NOT NULL DEFAULT `'{}'` | 个人修改（文本备注、隐藏、替代译法、图层偏好等） |
| `overlay_hash` | char(64) CHECK (`^[0-9a-f]{64}$`) | 可选，便于同步/冲突检测 |
| `status` | text NOT NULL DEFAULT `'active'` CHECK (`active/archived`) | |
| `created_at / updated_at` | timestamptz | |

- `UNIQUE (user_id, content_item_uuid, kind, language)`。
- 个人覆盖层永不进入 `published_pointers`，不共享、不进入 canonical 版本链。
- 学习者建议修改时，UI 提供“提交建议” → ChangeSet；不直接把 overlay 写回 canonical。
- 保留期/导出/删除按 ADR 0026 治理；用户删除账号时 CASCADE。

### 4.6 `core.personal_snapshots`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `user_id` | uuid NOT NULL REFERENCES `users(id)` ON DELETE CASCADE | |
| `content_item_uuid` | uuid REFERENCES `core.content_items(id)` ON DELETE SET NULL | 可为空（全局工作台快照） |
| `lens` | text CHECK (`preview/learn/review/recite/create`) | 快照时镜头 |
| `state` | jsonb NOT NULL DEFAULT `'{}'` | selection/playback/zoom/mask/notes refs/layer visibility/overlay version |
| `state_hash` | char(64) CHECK (`^[0-9a-f]{64}$`) | 去重/完整性 |
| `reason` | text NOT NULL DEFAULT `'auto'` CHECK (`auto/manual/undo/restore/lens_switch`) | |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |

- 索引 `(user_id, content_item_uuid, created_at DESC)`、`(user_id, created_at DESC)`。
- 快照是个人学习状态，不是内容版本；不能发布/共享。
- 撤销优先用补偿事件；快照用于恢复/对比，数量与保留期需限制。

### 4.7 `core.derived_artifacts`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `content_item_uuid` | uuid REFERENCES `core.content_items(id)` ON DELETE CASCADE | 可为空（跨素材推荐） |
| `kind` | text NOT NULL | `mask_suggestion/recommendation/score/difficulty/segmentation/...` |
| `input_version_ids` | uuid[] NOT NULL DEFAULT `'{}'` | 输入 ContentVersion/Transcript/Alignment 版本集合 |
| `model_version` | text NOT NULL | |
| `algorithm_version` | text | |
| `recompute_key` | text NOT NULL | 输入+参数的稳定键 |
| `payload` | jsonb NOT NULL DEFAULT `'{}'` | 派生结果 |
| `confidence` | numeric(4,3) CHECK (0–1) | |
| `status` | text NOT NULL DEFAULT `'fresh'` CHECK (`fresh/stale/failed`) | 输入变化标 stale |
| `computed_at` | timestamptz NOT NULL DEFAULT now() | |
| `stale_at` | timestamptz | |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |

- 索引 `(content_item_uuid, kind, computed_at DESC)`、`(status)`、`GIN (input_version_ids)`。
- 不覆盖历史结果；重算产生新行，旧行保留可追溯。
- 显示“由某模型版本生成”，不得伪装人工结论。

### 4.8 `core.content_pins`

| 列 | 类型/约束 | 说明 |
| --- | --- | --- |
| `id` | uuid PK | |
| `content_item_uuid` | uuid NOT NULL REFERENCES `core.content_items(id)` ON DELETE CASCADE | 引用方内容 |
| `content_version_id` | uuid NOT NULL REFERENCES `core.content_versions(id)` ON DELETE RESTRICT | 被 pin 的知识条目/定义版本 |
| `scope` | text NOT NULL CHECK (`material/knowledge_entry/playlist/segment/other`) | 引用场景 |
| `scope_ref` | text NOT NULL | 具体 id/key |
| `pinned_by` | uuid REFERENCES `users(id)` ON DELETE SET NULL | |
| `reason` | text | 为什么固定旧定义 |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |

- `UNIQUE (content_item_uuid, scope, scope_ref)`。
- `scope='knowledge_entry'` 允许被 pin 的版本属于另一内容条目（素材 pin 词条定义）；其余 scope 由服务层校验被 pin 版本的 `content_item_uuid` 与引用方一致。SQL 草案不建跨表触发器，避免把合法的跨内容 pin 判错。
- pin 不阻止新版本发布，但读取该素材时优先 pin 的版本；解除 pin 需显式操作。

## 5. 状态机

```
draft ──► reviewed ──► published ──► superseded
  │           │             │
  │           └──► rejected └──► retracted
  └──► rejected
```

- `draft → reviewed`：提交审核。
- `reviewed → published`：审核通过并移动 PublishedPointer（同一事务）。
- `reviewed → rejected`：审核拒绝；终止。
- `published → superseded`：被新版本替换；旧版本保留。
- `published → retracted`：撤稿；指针需移到替代版本或删除，读取方必须处理无发布版本。
- `rejected/ superseded/ retracted` 为终态；修改只能从 `parent_version_id` 新建 draft。
- 状态变更写 `content_version_status_events`；不允许原地回退状态。
- 回滚：以旧版本为 base 新建 ChangeSet/ContentVersion，审核后移动指针；旧版本不变。

## 6. 知识条目版本化

- `guidance.knowledge_entries` 继续作为“当前投影”，新增 `content_version_id` 指向 `kind='knowledge_entry'` 的版本。
- `content_versions.payload` 存定义（术语、释义、形态、词族、例句、来源、置信度）；不把定义复制进每次 occurrence。
- 定义变化流程：
  1. 创建 ChangeSet，`impact_analysis` 统计引用该条目的素材/occurrence/题目/尝试；
  2. 审核通过后创建新 ContentVersion；
  3. 发布新版本并附 changelog；
  4. 素材可 `content_pins` 固定旧版本，避免被静默改变；
  5. 读取时按 pin > 当前 PublishedPointer 解析，并显示版本。
- 旧 `guidance.knowledge_entries` 的 `term_key/type/language` 唯一约束保留；新增版本不改变 term identity。

## 7. 迁移与兼容

### 7.1 Baseline 回填

1. 为现有 `subtitle_versions` 建 `kind='subtitle'` 的 ContentVersion：
   - `content_item_uuid` 由 `segment_id` 解析 `core.content_items(module='listening', kind='segment')`；
   - `payload_ref='subtitle_version:<id>'`，`content_hash` 必须等于原 `subtitle_versions.content_hash`；
   - `source='import'`，`status='published'`，`reviewed_by NULL` 允许（迁移例外），`metadata.legacy_baseline=true`。
2. 为现有 `alignment_versions` 建 `kind='alignment'` 的 ContentVersion：
   - `content_hash` 等于原对齐 hash；`payload` 带 `alignment_version_id/subtitle_version_id`；
   - `status='published'`，指针指向 baseline。
3. `material_briefs` 落地后按同样方式回填 `kind='brief'`；`version/is_current` 与 `content_version_id` 双写校验。
4. `guidance.knowledge_entries` 回填 `kind='knowledge_entry'`；现有行写入 `content_version_id`；`content_hash` 由定义 JSON 规范化计算。
5. 无法确定 `content_item_uuid` 的旧行标记 `metadata.legacy_unversioned=true`，不伪造身份；读取时走旧表。

### 7.2 双写与读取切换

- 双写期：旧表写入后，同一事务创建/关联 ContentVersion；`content_hash` 不一致直接报错，不静默覆盖。
- 读取开关 `content_version_read_v1`：关闭时读旧表；开启时读 PublishedPointer。
- `PublishedPointer` 缺失时回退旧 `version/is_current`（兼容期），并记录 `content_pointer_missing` 事件。
- 回滚：关闭读取开关；新表保留，不删历史；旧表继续可读写。

## 8. API / DTO 影响（不含实现）

- `GET /api/v1/content/{content_item_uuid}/versions?kind=...&language=...`：返回版本列表（不含 payload 大字段）。
- `GET /api/v1/content/{content_item_uuid}/published?kind=...&language=...`：按指针取当前版本 + 详情摘要。
- `POST /api/v1/change-sets`：创建变更；带 `diff/impact_analysis/base_content_version_id`。
- `POST /api/v1/change-sets/{id}/review`：approve/reject；批准后创建 ContentVersion。
- `POST /api/v1/content-versions/{id}/publish`：移动 PublishedPointer；必须校验状态与审核人。
- `GET/PUT /api/v1/personal-overlays/{content_item_uuid}`：个人覆盖层；只本人可见。
- `POST /api/v1/personal-snapshots`：保存/恢复；只本人可见。
- DTO 顶层带 `content_item_uuid/kind/language/content_version_id/version_no/status/source/confidence/published_at`；不向学习者暴露 `reviewed_by` 等内部字段。

## 9. 验收断言（实现时）

- 每个 `published_pointers` 目标 `content_versions.status='published'`，且 item/kind/language 一致。
- 每个 `(content_item_uuid, kind, language)` 至多一个指针；至少一个 published 版本才允许指针。
- `version_no` 在同一 key 内连续/递增，无重复；`parent_version_id` 不形成环。
- 已发布版本不可修改 `content_hash/payload/payload_ref`；只能新建版本。
- 状态事件 append-only；每次状态变化都有事件。
- 个人覆盖层不出现在发布指针/公开读取中。
- 派生数据 `input_version_ids` 均存在；输入版本变化后标记 stale。
- 知识条目发布前有影响分析；pin 的旧版本在读取时优先生效。
- 旧表 baseline 的 `content_hash` 与新 ContentVersion 一致；不一致时迁移失败而非覆盖。

## 10. 开放问题

1. `content_versions.payload` 与详情表谁是权威：当前约定“详情表 > payload”；payload 只存小型定义/引用。
2. 复合内容（一个素材多轨、多语言）如何用一个 `(item, kind, language)` key 表达；可能需要 `variant` 维度。
3. 非语言内容（结构、播放列表）的 `language` 约定；建议 `und`。
4. 已发布版本是否允许 `retracted` 后无指针；读取方空态/替代版本策略。
5. 知识条目跨素材 pin 的校验规则；pin 过多时的清理。
6. 版本保留期限、存储成本、GDPR 删除与不可变历史的冲突。
7. 旧 `subtitle_versions/alignment_versions` 是否最终也加 `content_version_id`；当前先用 `payload_ref`，避免大改。
