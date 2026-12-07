# ADR 0017 · 字幕与对齐快照版本化

- 状态：accepted
- 日期：2026-12-07
- 决策者角色：工程负责人（用户已确认推荐方案）
- 关联：ADR 0011、ADR 0013、`docs/data-model.md`、迁移 `0014_subtitle_versioning (文件 0014_subtitle_alignment_versioning.py)`

## 背景

`public.subtitle_versions` 已经用 `kind/format/version` 区分字幕产物，但 seed 仍按固定 UUID upsert，会原地改写同一行的 `content`/`content_sha256`；`core.alignment_units` 每个 segment 只有一套 `(segment_id, level, ordinal)` 唯一记录，seed 还会删除并重建 rule 单元。结果是：

- 同一 segment 的历史字幕内容不可复现；
- 同一 segment 无法并存“seed 基线”“人工修订”“替代对齐算法”等多套对齐；
- 学习事件只保存 `alignment_unit_id`，一旦单元被改写或删除，事件就无法解析回原内容；
- 字幕/对齐的编辑没有不可变边界，无法审计“当时学到的是什么”。

## 选项

1. **继续原地 upsert，仅加审计日志**：改动小；但旧内容仍被覆盖，事件无法稳定回指，不能满足可复现。
2. **按 segment 分版本**：粒度细，但第 1 段是整轨字幕；同一 segment 内再切分会让版本号爆炸，且跨 segment 对齐（整轨时间轴）难以表达。
3. **按整轨快照 + 内容哈希去重 + 不可变行**：每次内容变化生成一条新的整轨版本；未变化时复用既有版本；旧行永不改写。实现与查询都简单，事件可稳定回指旧单元。

## 决策

采用 **选项 3**。

### 字幕快照

- `public.subtitle_versions` 新增：
  - `content_hash char(64) NOT NULL`：`sha256(content UTF-8)`，用于判断“内容是否真的变化”；
  - `is_baseline boolean NOT NULL DEFAULT false`：迁移时把现有 3 条字幕标记为基线。
- 现有唯一索引保留 `(video_source_id, segment_id, kind, language, version)`；另加内容唯一索引 `(video_source_id, segment_id, kind, language, content_hash)`，同一内容只允许一条。
- seed 改为“按内容哈希查找，存在即复用，不存在才插入”，新版本号取同 scope 下最大的 `vN` 加一。
- `subtitle_versions` 内容列不可变：触发器阻止修改 `content/content_hash/content_sha256/version/kind/language/format/source_path/cue_count/word_count` 以及删除整行；`metadata`、`is_authoritative`、`deleted_at` 仍可更新。相同值的 no-op upsert 不受影响，旧代码可继续运行。

### Utterances 归属

- `public.utterances` 新增 `subtitle_version_id uuid REFERENCES public.subtitle_versions(id)`。
- 迁移把现有 66 条 utterance 回填到该 segment 的权威 verbatim 字幕版本。
- 原 `UNIQUE(segment_id, idx)` 替换为两个部分唯一索引：无版本的历史行仍按 `(segment_id, idx)` 唯一；有版本的行按 `(subtitle_version_id, idx)` 唯一。
- 2A 只做“utterance 集合归属”，不做 utterance 文本的再分割/再版本化。若 seed 检测到既有 utterance 文本与新字幕不一致，会显式报错而不是静默改写基线；utterance/word_occurrence 级别的快照留待后续。

### 对齐快照

- 新增 `core.alignment_versions`：
  - `id`、`segment_id`、`subtitle_version_id`、`version text`、`content_hash char(64)`、`source`、`is_baseline`、`metadata`、`created_at`；
  - `UNIQUE(segment_id, version)` 与 `UNIQUE(segment_id, content_hash)`。
- `core.alignment_units` 新增 `alignment_version_id uuid REFERENCES core.alignment_versions(id)`。
- 迁移为每个已有 segment 创建一条 `baseline-v1` 版本，哈希覆盖按 `(level, ordinal)` 排序的单元内容与来源字幕 `content_hash`，并把现有 1089 个单元挂到该版本。
- 原 `UNIQUE(segment_id, level, ordinal)` 替换为两个部分唯一索引：无版本历史行仍按原键唯一；有版本行按 `(alignment_version_id, level, ordinal)` 唯一。这样同一 segment 可并存多套对齐，但版本内唯一。
- seed 计算“单元内容 + 来源字幕版本哈希”：
  - 已有相同哈希 → 复用，不新增单元；
  - 哈希变化 → 新建 `vN` 版本，整轨复制单元并使用新 UUID，父指针与词链接同步重映射；旧版本及其单元原样保留。
- 编辑接口对已版本化单元改为“复制整轨生成新版本”，旧版本仍可查询；未版本化的手工单元保留原地编辑兼容路径。

### 旧事件与旧记录

- 所有旧 `listening.events.alignment_unit_id`、`reading.tokens.alignment_unit_id`、`speaking.*.target_unit_id` 等外键指向的旧单元不会被删除或改写，因此仍能解析到 `baseline-v1`。
- 新事件指向新版本的单元；跨版本统计需要显式带 `alignment_version_id`，避免把同一 segment 的多套对齐混算。

## 兼容与回滚

- 迁移只加列、加表、加部分唯一索引，并把旧行挂到 baseline；旧进程写入不带新列仍然合法（`subtitle_version_id`、`alignment_version_id` 可空）。
- 迁移 `downgrade()`：删除触发器与函数、删除新索引并恢复原唯一约束、删除 `alignment_units.alignment_version_id`、删除 `alignment_versions`、删除 `utterances.subtitle_version_id`、删除 `subtitle_versions.content_hash/is_baseline`。回滚前需确认没有多个版本共存，否则恢复原唯一约束会失败并显式报错。
- seed 重复运行幂等：内容不变时不会新增字幕或对齐版本。

## 后果与限制

- 每次字幕内容变化会产生一条整轨字幕版本；每次对齐变化会产生一份完整单元快照，存储随版本数线性增长，可接受（第 1 段 1089 单元/版本）。
- 2A 不处理 utterance 文本再分割与 `word_occurrences` 版本化；这需要单独的迁移与回填，已在后续计划中单列。
- 查询默认返回最新对齐版本：听力 player/list-alignments、阅读 pipeline、口语练习目标、写作 learned-items 已按 `alignment_version_id` 过滤，避免看到多版本重复；需要显式读取历史版本或跨版本统计的 API 参数留待 2B 扩展。
