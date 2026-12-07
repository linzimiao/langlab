# ADR 0020 · 全局词元/词形最小参考层

- 状态：accepted
- 日期：2026-12-07
- 决策者角色：工程负责人（用户已确认推荐方案，2B 先做词元与词形）
- 关联：ADR 0011、ADR 0018、`docs/data-model.md`、迁移 `0016_envelope_lexicon (文件 0016_research_envelope_lexicon.py)`

## 背景

`public.words` 以 `(language, normalized)` 全局唯一，但 seed 使用 `seg01:<word>` 派生 UUID：第二份素材出现同一个词时会用新 UUID 插入，撞上 `words_language_normalized_key`。同时 `words.lemma` 只是文本列，没有可被 `word_occurrences` 挂接的稳定词元/词形实体，也没有位置存放规则集版本或模型版本。

后续发音、词形分析、跨素材词汇统计需要一个全局、稳定、可重复运行的参考层；音素/字素/GPC 的数据来源与授权尚未确定，2B 不建这些表。

## 选项

1. **继续只改 seed ID**：把 `seg01:` 前缀去掉即可跨素材复用。改动最小，但词元/词形仍是文本，无法挂规则版本或词形特征。
2. **直接重构 words 为词元/词形两表**：语义最纯，但会破坏现有 `word_id` 外键、阅读/发音查询与旧进程。
3. **保留 words + 新增全局 lemma/word_form 参考层**：words 继续作为兼容词条，新增稳定 UUID 的词元与词形实体，`word_occurrences` 增加 `word_form_id`；seed 按 `(language, normalized)` 解析复用。

## 决策

采用 **选项 3**，范围限定为词元与词形。

### 新增表

| 表 | 关键列 | 约束 |
| --- | --- | --- |
| `core.lemmas` | `id uuid`、`language`、`lemma`、`normalized`、`part_of_speech`、`frequency`、`metadata`、`rule_set_version`、`model_version`、时间戳 | `UNIQUE(language, normalized)` |
| `core.word_forms` | `id uuid`、`lemma_id`、`language`、`form`、`normalized`、`features jsonb`、`frequency`、`metadata`、`rule_set_version`、`model_version`、时间戳 | `UNIQUE(language, normalized)`、`lemma_id` 外键 |

- UUID 使用固定 namespace 的 UUIDv5：lemma 为 `lemma:<language>:<normalized>`，word form 为 `form:<language>:<normalized>`，新词条为 `word:<language>:<normalized>`。同一词跨素材、跨进程、重复 seed 都得到同一 ID。
- `words` 新增可空 `lemma_id`、`word_form_id` 外键；`word_occurrences` 新增可空 `word_form_id` 外键与索引。原 `word_id`、唯一键与查询全部保留。
- 迁移 0016 为现有 275 个词回填 lemma/form，并把 701 条 occurrence 挂到对应词形；回填词元标记 `rule_set_version='baseline-v1'`。
- seed 改为先按 `(language, normalized)` 解析既有 word，再确保 lemma/form，最后写 occurrence 的 `word_form_id`；重复运行不新增行。第二份素材出现同一个词时复用同一 word/lemma/form。
- `rule_set_version`、`model_version` 预留在 lemma/form 上，当前只写 `seed-v1`/`baseline-v1` 或 NULL；不建 `phonemes`、`graphemes`、`gpc_rules` 表。

### 兼容与回滚

- `words` 不删列、不改唯一键；旧进程继续按 `word_id` 读写，新增列可空。
- 新代码与 seed 通过 `api.platform.lexicon` / `db.seed_lexicon` 的 helper 解析或创建词元/词形；旧进程不写新列时，后续 seed 或回填可补齐。
- `downgrade()` 删除 `word_occurrences.word_form_id`、`words.lemma_id/word_form_id` 与两张新表；`words` 和 occurrence 原数据保留。
- 迁移前的 seed 路径检测 `core.lemmas` 是否存在，不存在时退回旧的 `seg01:<word>` ID 逻辑，保证“先 seed 后迁移”的测试/恢复流程仍可运行。

## 后果与限制

- 当前最小模型假设一个 normalized surface 对应一个 lemma/form；同形异义词（bank）与不规则词形（go/went）暂不拆分，需要后续词典或规则集版本扩展。
- `core.lexemes` 仍是 `words` 上的兼容视图；新规范层是 `core.lemmas` + `core.word_forms`，两者在 2B 并存。
- 发音/字素/GPC 与音素表未建立；`rule_set_version`/`model_version` 为后续接入预留。
- 第二份素材的复用通过测试中的合成 segment 验证，不改变现有 66 句语料与计数。
