# v0.7 数据模型：语言 schema（language）

> 状态：implemented · 最后校验：2026-12-06 · 负责人角色：数据/工程
> 范围：只覆盖 v0.7 阶段 7 的语言注册表、学习者语言库、语言设置、版本化 UI 文案、内容语言标签、评估适配器注册表与事件。翻译服务、模型训练、评分实现不在本轮。
> 关联：`migrations/versions/0010_language_foundation.py`、`api/domains/language/schemas.py`、`api/domains/language/service.py`、`data/language/packs_seed.json`、`docs/architecture/v0.7-stage7-language.md`。

## 1. 边界与规模

- 迁移 `0010_language_foundation`，`down_revision=0009_writing_studio`；`alembic upgrade head` 后为 `0010_language_foundation (head)`。
- 新建 `language` schema，共 7 张表：`registry`、`learner_languages`、`settings`、`ui_messages`、`content_tags`、`assessment_adapters`、`events`。
- `public` 仍为 35 张应用表，未改动既有 35 表与 `LICENSE`。
- 种子数据：3 个语言包、340 条 UI 文案（zh 163 / en 163 / ja 14）、3 个适配器、302 条内容标签。
- 所有业务表主键为 UUID；时间字段为 `timestamptz`；JSON 字段为 `jsonb`；枚举值用 `CHECK` 约束。
- 除 `content_tags`、`events` 外，其余表带 `updated_at` 触发器 `set_updated_at()`；`events` 带 `forbid_mutation()` 触发器，禁止 UPDATE/DELETE。

## 2. 表结构

### 2.1 `language.registry`

语言包注册表。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `code` | text | PK，`^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$`（BCP-47 风格） |
| `name` | text | 英文名，1–80 |
| `native_name` | text | 母语名，1–80 |
| `script` | text | 默认 `Latn` |
| `direction` | text | `ltr` / `rtl`，默认 `ltr` |
| `version` | text | 版本，1–40，当前 `1.0.0` / `0.1.0-stub` |
| `status` | text | `active` / `stub`，默认 `active` |
| `fallback` | text | 可空，自引用 `registry(code) ON DELETE SET NULL`，禁止等于自身 |
| `capabilities` | jsonb | 8 项能力声明，默认 `{}` |
| `metadata` | jsonb | 扩展信息，默认 `{}` |
| `created_at` / `updated_at` | timestamptz | 默认 `now()`，更新时间由触发器维护 |

索引：`idx_language_registry_status(status)`。

当前数据：

| code | name | status | version | fallback | UI keys | content | adapters |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `en` | English | active | 1.0.0 | — | 163 | 302 | 1 |
| `zh` | Chinese | active | 1.0.0 | — | 163 | 0 | 1 |
| `ja` | Japanese | stub | 0.1.0-stub | `zh` | 14 | 0 | 1 |

`capabilities` 的每个 value 为：

```json
{"level": "full", "notes": "stress, linking, weak forms", "version": null}
```

`level ∈ full/partial/minimal/stub/none`。

### 2.2 `language.learner_languages`

学习者语言库，一行一个 `(owner, language, role)`。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK，默认 `gen_random_uuid()` |
| `user_id` | uuid | 可空，`users(id) ON DELETE CASCADE` |
| `anonymous_id` | uuid | 可空，匿名学习者 |
| `language` | text | `registry(code) ON DELETE RESTRICT` |
| `role` | text | `base` / `target` |
| `proficiency` | text | `beginner` / `elementary` / `intermediate` / `upper_intermediate` / `advanced` / `native`，默认 `intermediate` |
| `is_primary` | boolean | 默认 `false` |
| `since` | timestamptz | 默认 `now()` |
| `created_at` / `updated_at` | timestamptz | 默认 `now()` |

约束与索引：

- `CHECK ((user_id IS NULL) <> (anonymous_id IS NULL))`：必须且只能归属用户或匿名 ID。
- `UNIQUE (user_id, language, role) WHERE user_id IS NOT NULL`。
- `UNIQUE (anonymous_id, language, role) WHERE anonymous_id IS NOT NULL`。
- `UNIQUE (user_id, role) WHERE is_primary AND user_id IS NOT NULL`。
- `UNIQUE (anonymous_id, role) WHERE is_primary AND anonymous_id IS NOT NULL`：每个 owner 每个 role 至多一个主语言。

多根基、多目标由多行表达；`settings.base_language` / `target_language` 指向当前主语言，完整列表从本表读取。

### 2.3 `language.settings`

每个 owner 一行语言选择。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `user_id` | uuid | 可空，`users(id) ON DELETE CASCADE` |
| `anonymous_id` | uuid | 可空 |
| `ui_language` | text | `registry(code)`，默认 `zh` |
| `base_language` | text | `registry(code)`，默认 `zh` |
| `target_language` | text | `registry(code)`，默认 `en` |
| `explanation_language` | text | `registry(code)`，默认 `zh` |
| `content_language` | text | `registry(code)`，默认 `en` |
| `metadata` | jsonb | 默认 `{}` |
| `created_at` / `updated_at` | timestamptz | 默认 `now()` |

索引：`uq_language_settings_user(user_id) WHERE user_id IS NOT NULL`、`uq_language_settings_anon(anonymous_id) WHERE anonymous_id IS NOT NULL`。

首次 `GET /settings` 时按需创建默认行与两条 learner_languages（zh base native primary、en target intermediate primary）；已有匿名 ID 不迁移个人数据，直接得到默认值。

### 2.4 `language.ui_messages`

版本化 UI 文案。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `language` | text | `registry(code) ON DELETE CASCADE` |
| `version` | text | 1–40，与包版本对应 |
| `key` | text | 1–160 |
| `value` | text | 文案 |
| `status` | text | `active` / `deprecated`，默认 `active` |
| `source` | text | `seed` / `human` / `import`，默认 `seed` |
| `created_at` / `updated_at` | timestamptz | 默认 `now()` |

约束与索引：

- `UNIQUE (language, version, key)`。
- `idx_language_ui_messages_lookup(language, version, status)`。
- 解析时同一语言同一 key 取 `version DESC` 的最新 active 文案。

当前行数：zh 163、en 163、ja 14，共 340。

### 2.5 `language.content_tags`

内容语言标签，out-of-band 关联既有内容，不改 `public` 表。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `content_type` | text | 8 类：`material`、`segment`、`lexeme`、`phrase`、`transcript`、`reading_document`、`writing_prompt`、`speaking_segment` |
| `content_id` | text | 1–160，源表 ID 的文本形式 |
| `language` | text | `registry(code) ON DELETE CASCADE` |
| `is_primary` | boolean | 默认 `true` |
| `source` | text | `seed` / `human` / `import`，默认 `seed` |
| `metadata` | jsonb | 默认 `{}` |
| `created_at` | timestamptz | 默认 `now()` |

约束与索引：

- `UNIQUE (content_type, content_id, language)`：同一内容同一语言只一条。
- `idx_language_content_type_lang(content_type, language)`。
- `idx_language_content_lang(language)`。

当前 302 条，全部 `en`：

| content_type | 数量 | 来源 |
| --- | --- | --- |
| lexeme | 275 | `core.lexemes` |
| writing_prompt | 17 | `writing.prompts` |
| phrase | 3 | `core.phrases` |
| transcript | 3 | `core.transcripts` |
| material | 1 | `core.materials` |
| segment | 1 | `segments` |
| reading_document | 1 | `reading.documents` |
| speaking_segment | 1 | `speaking.segments` |

`scripts/seed_language.py` 按源表 ID 幂等 upsert；不删除其他语言标签。

### 2.6 `language.assessment_adapters`

评估适配器注册表，仅接口，不含评分实现。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `language` | text | `registry(code) ON DELETE CASCADE` |
| `adapter_key` | text | 1–120 |
| `version` | text | 1–40 |
| `status` | text | `active` / `stub`，默认 `stub` |
| `capabilities` | text[] | 默认 `{}` |
| `config` | jsonb | 默认 `{}` |
| `created_at` / `updated_at` | timestamptz | 默认 `now()` |

约束与索引：

- `UNIQUE (language, adapter_key)`。
- `idx_language_adapters_language(language, status)`。

当前 3 条：`rule-baseline-en`（active）、`rule-baseline-zh`（stub）、`noop-ja`（stub）。

### 2.7 `language.events`

语言设置、切换与缺失 key 事件，append-only。

| 字段 | 类型 | 约束 / 说明 |
| --- | --- | --- |
| `id` | uuid | PK |
| `seq` | bigint | `GENERATED ALWAYS AS IDENTITY UNIQUE`，追加顺序 |
| `user_id` | uuid | 可空 |
| `anonymous_id` | uuid | 可空 |
| `owner_key` | text | 8–120，`user:<id>` 或 `anonymous:<id>` |
| `client_event_id` | text | 8–80 |
| `event_type` | text | `settings_update` / `language_switch` / `missing_key` / `content_filter` / `registry_view` / `pack_view` / `ui_resolve` / `adapter_view` |
| `language` / `base_language` / `target_language` | text | 可空，事件上下文 |
| `payload` | jsonb | 默认 `{}`，记录 from/to、key、role 等 |
| `created_at` | timestamptz | 默认 `now()` |

约束与索引：

- `UNIQUE (owner_key, client_event_id)`：重试幂等。
- `CHECK (user_id IS NOT NULL OR anonymous_id IS NOT NULL)`。
- `idx_language_events_type_time(event_type, created_at DESC)`。
- `idx_language_events_owner_time(owner_key, created_at DESC)`。
- 触发器 `trg_language_events_immutable BEFORE UPDATE OR DELETE` 调用 `forbid_mutation()`。

当前 API 实际写入：`settings_update`（PUT 设置）、`language_switch`（POST 切换）、`missing_key`（前端登记）。其余类型为后续观测预留。

## 3. 解析规则

### 3.1 回退链

`resolve_chain(code, base)` 去重返回 `[code, base, zh]`；默认 base 为 `zh`。例如：

- `zh` + base `zh` → `[zh]`。
- `en` + base `zh` → `[en, zh]`。
- `ja` + base `zh` → `[ja, zh]`。

UI 合并按反向链 `zh → base → code`，exact 最后覆盖；`key_sources` 记录来源；`fallback_count` 统计来源不等于请求语言的 key。

### 3.2 能力解析

`GET /api/v1/language/packs/{code}` 对每项能力沿链找第一个 `full/partial/minimal`；`stub/none` 跳过。响应给出 `declared_level`、`resolved`、`resolved_language`、`effective_level`、`version`、`fallback`。

### 3.3 设置规范化

- base/target 列表去重；为空时保留原值或默认值；主语言必须在列表中，否则取第一个。
- explanation 必须在 base 列表中，否则回退主 base。
- `POST /switch` 的 base 切换会把 explanation/ui 从旧主 base 跟随；target 切换会把 content 从旧主 target 跟随。
- 所有写入校验语言存在于 registry；未知语言返回 422。

## 4. 迁移与兼容

- `upgrade()` 创建 schema/表/索引/触发器；`downgrade()` 仅 `DROP SCHEMA IF EXISTS language CASCADE`，不触碰其他 schema。
- 迁移不修改 `public` 35 表，不改 `LICENSE`。
- 种子脚本幂等：registry upsert、ui_messages 按 `(language, version, key)` upsert、adapters upsert、content_tags 按 `(content_type, content_id, language)` upsert。
- 旧内容默认 `en`；旧听力/阅读/写作/字幕 API 的 `language` 查询参数可选，缺省不过滤。
- 旧匿名用户首次读取设置得到 zh base/en target；不批量回填 `learner_languages`，避免为不活跃用户创建行。

## 5. 数据质量与验证

- `verify.sql` / health `database`：`public` 35 表、迁移 head `0010_language_foundation`。
- health `data`：66 cues / 701 occurrences / 275 words / 13 pauses，timing 与 FTS 不变。
- 语言测试 `tests/test_language_api.py` 10 项：注册表 3 包/8 能力、包解析与 ja stub 回退、UI 回退与 key_sources、默认设置、更新多语言库、切换级联、内容过滤 302/0、适配器、缺失 key 幂等。
- Playwright：`stage7-checks.json` 38/38，多根基/多目标最终落库为 base zh+en、target en+ja，missing_key 事件按 zh/en/ja 三种语言可查。
