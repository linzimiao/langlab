# 字幕来源与可信度流程（预留）

> 状态：本文档记录**当前事实**与**未来流程**。未来流程本轮**未实现**；当前所有全片字幕文本都是未认证的 AI 输出。

## 1. 当前事实

- 全片唯一的外部字幕源是夸克下载的剪映 AI 双语 SRT（1,314 块 = 657 条英文 + 657 条中文机翻）。原始文件保留在 `/data/shared/langlab-incoming/2026-12-12/quark-2026-12-12/`，sha256 `c4ed331d…`。
- 它不是人工官方字幕：英文是自动识别，中文是机器翻译；仓库审计 `artifacts/cut-2-2026-12-12/audit-2.2/AUDIT-2.2.md` 记录了两侧的识别/翻译错误。
- 因此仓库不再使用 “official / 官方字幕 / 权威” 来描述这些文本。

## 2. 资产结构（每种语言一份母本）

| 角色 | 文件 | 说明 |
| --- | --- | --- |
| 英文母本 | `data/seed/master_en.srt` | 657 cue；剪映自动识别；`verification=unverified` |
| 中文母本 | `data/seed/master_zh.srt` | 657 cue；剪映机翻；`verification=unverified` |
| 派生对齐 | `data/seed/full_master_alignment.json` | 208 句译文 + 4,455 词时间 + 66 句人工修正 overlay；**不是第三份字幕** |
| 人工修正片段 | `data/seed/seg01_verbatim_words.json` | 前 224.6 s / 66 cue / 701 词；10 处修正、3 处不确定 |

- 双语配对不单独保存文件：中英 cue 时间一一对应，按 cue 顺序即可配对。
- `full_master_alignment.json` 的 `human_corrections` 段保留 66 句修正后的 cue 文本、10 条 corrections 与 3 条 uncertain；词级时间仍以 `seg01_verbatim_words.json` 为准。
- 母本文本**不被 66 句修正改写**：修正只作为 overlay 参与对齐/审校，避免把局部人工结果冒充全片认证。

## 3. 字段约定

- `subtitle_versions.metadata.verification`：`unverified`（默认）或 `human_corrected`（仅 66 句片段）。
- `subtitle_versions.metadata.source`：`jianying_ai_subtitles`、`faster_whisper_asr`、`faster_whisper_asr_draft`。
- 中文译文额外标 `machine_translated=true`、`translation_verification=unverified`。
- `subtitle_versions.is_authoritative` 是 legacy 字段，仅为兼容保留；**当前全部为 false**，不得据此宣称权威。
- `subtitle_versions` 的内容字段不可变；任何文本修订都必须新增版本，不能原地改。

## 4. 未来可信度流程（未实现）

目标：一边学习一边提问，问题经 AI 回答并由人工确认后，逐步提升句子/词条的可信度，最终形成可公开的权威版本。预留流程：

1. **提问**：学习者针对某句/某词提出问题，记录目标 `segment_uid`、时间范围与问题文本。
2. **AI 回答**：回答必须引用具体音频时间与字幕版本，明确标注 “AI 生成、未确认”。
3. **人工确认**：人工核对音频/上下文后，将结论标记为 `human_confirmed`，记录确认人、时间、依据（音频时间点、截图或外部资料）。
4. **提升可信度**：只对已确认的句子/词条提升状态；整段/整片仍保持 `unverified`，直到覆盖率达到定义阈值。
5. **发布权威版本**：当全片逐句完成确认后，生成新的字幕版本并标记 `verification=human_confirmed`；旧 AI 版本保留为历史，不删除。

在流程落地前：

- 不新增 “权威/官方” 文案或徽标；
- 不把 `is_authoritative` 当作可信度；
- 任何人工修正都作为独立 overlay/新版本记录，便于回滚与审计。

## 5. 迁移与回滚

- `migrations/versions/0021_subtitle_provenance.py` 负责把既有行改指母本、软退役 cleaned 参考副本与双语合并资产、清零 authoritative 标记，并清理 JSON 元数据中的旧措辞。
- 迁移前先备份数据库（本地与 staging 均先 `pg_dump`），迁移后重跑 `db/seed_full_ai_subtitles.py`、`db/seed_full_translations.py` 与工作台 seeds。
- 回滚优先使用数据库备份；`alembic downgrade 0020_workbench_cut_2` 可恢复 `source_path`、`is_authoritative` 与软删除状态，但不会撤销新插入的内容版本。
