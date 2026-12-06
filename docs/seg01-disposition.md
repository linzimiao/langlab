# Segment 01 处置建议

> **只给建议，不执行。** 本文不删除、不移动、不覆盖任何文件；所有“删除”均为待批准动作。  
> 数据源：`MANIFEST.yaml`（2026-12-06 实测 247 个文件 + 1 条缺失记录）。  
> 盘点范围：`/data/shared/media-lab/` 下 209 个项目文件（131.2 MiB）与 38 个模型缓存文件（4.45 GiB）。

## 0. 结论

| 处置 | 文件数 | 大小 | 说明 |
| --- | ---: | ---: | --- |
| **长期保留** | 9 | 14.61 MiB | 5 个 final + 2 个 doc + 2 张验收截图 |
| **归档留版本** | 147 | 79.50 MiB | 源音频、全片 WAV、证据、脚本、模板 |
| **验收后删除** | 53 | 37.06 MiB | 临时视频/音频/测试帧/凭据等 |
| **可重建（属性）** | — | — | 不是第四份拷贝；见第 4 节，可重建 ≠ 可删除 |

合计：9 + 147 + 53 = 209 个项目文件；14.61 + 79.50 + 37.06 ≈ 131.2 MiB。

**临时 MP4（重点）：**

- 路径：`/data/shared/media-lab/work/proto_media.mp4`
- 大小：**5,316,138 B**
- md5：`23448263187a388f39928baa8d5ac40c`
- 状态：`TMP-044` · `temp / delete-after-acceptance`
- 事实：它是目前唯一独立视频片段；`seg01_prototype.html` 内含其 base64 副本。删除前必须确认 HTML 可正常播放；若需要独立视频交付，应改判为归档而不是删除。

## 1. 长期保留（9 项，14.61 MiB）

| ID | 文件 | 大小 | 理由 |
| --- | --- | ---: | --- |
| `FIN-004` | `out/seg01_verbatim.srt` | 6,690 B | 逐字稿主交付；版本化保留 |
| `FIN-005` | `out/seg01_verbatim_words.json` | 151,009 B | 词级主数据；下游 SRT/HTML/检索的源头 |
| `DOC-002` | `out/seg01_qc_report.md` | 8,469 B | 质检结论、ASR 配置、局限与不确定项 |
| `DOC-001` | `out/seg01_crosscheck_burnedin.md` | 5,503 B | 烧录字幕差异证据；解释修正依据 |
| `FIN-002` | `out/seg01_cleaned_reference_only.srt` | 6,530 B | 参考字幕；保留但明确“仅参考” |
| `FIN-001` | `audio/seg01_16k_mono.wav` | 7,187,278 B | 交付音频；ASR/试听/验收基线 |
| `FIN-003` | `out/seg01_prototype.html` | 7,259,279 B | 单文件原型；内含视频/封面/字幕数据 |
| `EVD-008` | `out/prototype_desktop.png` | 396,239 B | 桌面验收截图；随 HTML 版本保留 |
| `EVD-009` | `out/prototype_mobile.png` | 298,409 B | 移动验收截图；随 HTML 版本保留 |

保留规则：不删除；新版验收后旧版标 `archived`，不覆盖。截图随 HTML 版本更新，旧图归档。

## 2. 归档留版本（147 项，79.50 MiB）

### 2.1 源与中间件（5 项，69.9 MiB（73,250,110 B））

| ID | 文件 | 大小 | 建议 | 理由 |
| --- | --- | ---: | --- | --- |
| `SRC-001` | `src/audio_raw.m4s` | 27,043,276 B | 归档 | 唯一音频母本；重取依赖公开视频/接口 |
| `SRC-002` | `work/page_template.html` | 48,838 B | 归档 | 原型模板；HTML 重建能力 |
| `INT-001` | `audio/full_16k_mono.wav` | 45,948,096 B | 归档 | 全片 16 kHz 母版；可从源音频重建 |
| `INT-004` | `work/poster.jpg` | 41,722 B | 归档 | HTML 封面帧；MP4 删除后仍是独立封面 |
| `INT-005` | `work/probe_0_600.json` | 168,178 B | 归档 | 选段/语速证据；小文件，保留成本低 |

### 2.2 证据（130 项，约 9.6 MiB）

| 组 | 数量 | 大小 | 代表 ID | 建议 | 理由 |
| --- | ---: | ---: | --- | --- | --- |
| 烧录字幕截图 + 联系表 | 99 | 8.59 MiB | `EVD-033`… | **优先归档** | 原视频已删除，**不可从本地重建**；是字幕差异的唯一影像证据 |
| 关键帧/质检帧 | 16 | 0.59 MiB | `EVD-015`… | 归档 | 校对报告引用；不可从本地重建 |
| ASR 原始输出 | 3 | 0.20 MiB | `EVD-010`…`EVD-012` | 归档 | 逐词证据；可重跑但耗时 |
| VAD/说话人/静音 | 5 | 6 KB | `EVD-014`、`EVD-030`、`EVD-132`… | 归档 | 停顿/说话人标注依据；可重跑 |
| 定点试听 | 2 | 0.23 MiB | `EVD-…` | 归档 | “You know,” / “certain, like” 复核证据；可从段落 WAV 重建 |
| 非空日志 | 5 | 564 B | `logs/asr_probe.log` 等 | 归档 | 运行 provenance；体积极小 |

**特别说明**：截图类是“原视频删除”后唯一影像证据，虽然不进入发布包，但不应按普通临时帧清理。若未来重取原视频，可再评估。

### 2.3 脚本（12 项，约 38 KB）

| ID | 文件 | 状态 | 建议 | 理由 |
| --- | --- | --- | --- | --- |
| `SCR-001`–`SCR-012` | `work/*.py` | active/archived/deprecated | 归档/保留 | 重建 ASR、输出、原型、验收的能力；`build_outputs.py` 已 deprecated |

脚本不占空间，保留成本低；迁移到 `scripts/seg01/` 时同步更新 `future_path`。

## 3. 验收后删除（53 项，37.06 MiB）

| 组 | 数量 | 大小 | 代表 ID/文件 | 理由 | 前置条件 |
| --- | ---: | ---: | --- | --- | --- |
| 临时视频 | 1 | 5.07 MiB | `TMP-044` `work/proto_media.mp4` | HTML 已内嵌；独立 MP4 非交付物 | 确认 HTML 可播放；如需独立视频则改归档 |
| 声道拆分 | 2 | 18.31 MiB | `INT-002/003` `ch_L/R.wav` | 分析完成，最终未使用；可从全片 WAV 重建 | 无 |
| MP4 校验音频 | 1 | 6.85 MiB | `TMP-002` `check_mp4.wav` | A/V 偏移已测得 0 ms；可重建 | 保留 `check_frame_129.jpg` 等证据 |
| 测试音频 | 1 | 3.66 MiB | `TMP-046` `test_0_120.wav` | 管线测试用，无交付价值 | 无 |
| 备用音轨 | 1 | 1.73 MiB | `TMP-005` `fallback_audio.m4a` | 生成后未使用 | 无 |
| 探索性抽帧 | 36 | 1.39 MiB | `work/frames/f_*`、`crop_*`、`ocr_test*` 等 | 调试图，未进入最终证据链 | 如担心误删，可先归档 30 天 |
| 测试 JSON | 1 | 3,974 B | `work/test_0_120.json` | 管线测试输出 | 无 |
| cookies | 2 | 409 B | `work/cookies.txt`、`cookies2.txt` | 含会话值，敏感 | **立即**；确认无需复现登录态 |
| 签名 URL | 3 | 2,087 B | `work/audio_url.txt`、`video_url*.txt` | 已过期，敏感 | **立即** |
| API 响应 | 3 | 30,380 B | `work/view.json`、`playurl*.json` | 含一次性签名 URL/过期响应 | **立即** |
| 空日志 | 2 | 0 B | `logs/dl_medium.log`、`dl_model2.log` | 无信息量 | 无 |

删除顺序建议：先 cookies/URL/API → 空日志 → 测试 JSON/音频 → 声道拆分/校验音频/备用音轨 → 探索性帧 → 最后处理临时 MP4（先验收 HTML）。

## 4. 可重建性矩阵

“可重建”是属性，不是第四份拷贝；可重建的文件也可能因成本/证据价值而保留。

| 资产 | 可重建 | 重建来源/方式 | 成本与限制 |
| --- | --- | --- | --- |
| `SRC-001` 源音频 | 仅公开源 | Bilibili 公开视频/接口重新获取 | 需网络；可能 412；未登录/未绕过付费 |
| `INT-001` 全片 WAV | 是 | `ffmpeg` 从源音频转码 | 约 1 分钟；需 ffmpeg |
| `FIN-001` 段落 WAV | 是 | 从全片 WAV 裁切 0–224.6 s | 秒级 |
| ASR pass1/pass2/medium | 是 | `asr_main.py` + large-v3/medium.en | 每轮数分钟 CPU；模型 4.45 GiB |
| VAD/说话人/静音 | 是 | `asr_main.py` / `diar_seg.py` | 数分钟；依赖 sherpa-onnx |
| `FIN-005` 词级 JSON | **部分** | ASR 输出 + 人工校对/修正 | 698→701 词含人工修订，未完全脚本化 |
| `FIN-004` 逐字 SRT | **部分** | 从 JSON 生成 + 人工核对 | `build_outputs.py` 断言漂移 |
| `FIN-002` 清理版 SRT | 是 | `build_cleaned.py` 从 JSON 生成 | 输出名与交付名不一致，需改名/改脚本 |
| `FIN-003` HTML | 是（有条件） | JSON + SRT + MP4 + 封面 + 模板 + `build_page.py` | MP4 删除后需从 HTML 提取或重取原视频 |
| `EVD-008/009` 截图 | 是 | `shots.py` 对 HTML 截图 | 需 Playwright + Chromium |
| 烧录字幕截图 99 张 | **否** | 原视频已删除 | 唯一影像证据；优先归档 |
| 关键帧/质检帧 16 张 | **否** | 原视频已删除 | 同上 |
| `TMP-044` 临时 MP4 | **否（本地）** | 只能重取原视频或从 HTML 提取 | 重取需公开源；提取有转码损失 |
| QC/校对报告 | 否 | 人工撰写 | 依赖当时证据与判断 |
| `MANIFEST.md`/`file-ledger.html` | 是 | `scripts/build_ledger.py` | 秒级；依赖 YAML |

## 5. 建议执行顺序（供负责人批准，不在本次执行）

1. **先验收 HTML**：双击 `out/seg01_prototype.html`，确认视频/字幕/切换/搜索正常，记录时间点。
2. **处理敏感临时文件**：cookies、签名 URL、API 响应；确认无复现需求后清理。
3. **清理无争议临时件**：0 B 日志、测试 JSON、测试音频、备用音轨。
4. **处理大件临时件**：声道拆分、`check_mp4.wav`、探索性帧；保留必要证据帧。
5. **最后评估临时 MP4**：若 HTML 内嵌副本可播放且无需独立视频，按 `temp` 删除；否则改判归档。
6. **归档截图类证据**：烧录字幕 99 张 + 关键帧 16 张；即使不迁移，也应在 manifest 保持 `archived`。
7. **重建台账**：`python3 scripts/build_ledger.py`，核对删除后的统计与缺失记录。

## 6. 本次盘点发现的不一致

1. **完整原视频缺失**：`src/video_raw.m4s` 不存在（原 20,012,193 B）；`src/` 仅剩 `audio_raw.m4s`。`MIS-001` 已记录影响。
2. **临时 MP4 仍在**：`work/proto_media.mp4` 5,316,138 B，尚未删除；用户要求标记 pending-delete。
3. **构建脚本词数漂移**：`build_outputs.py` 断言 698 词，最终 JSON 701 词；脚本已标 `deprecated`。
4. **清理版文件名漂移**：`build_cleaned.py` 输出 `seg01_cleaned_reference.srt`，交付文件为 `seg01_cleaned_reference_only.srt`；重跑会新增文件。
5. **敏感文件未清理**：2 个 cookies、3 个 URL 文本、3 个 API 响应仍保留；均标记 `immediate`。
6. **空日志**：`logs/dl_medium.log`、`logs/dl_model2.log` 为 0 B。
7. **模型缓存体积**：38 个文件 4.45 GiB；已记录 md5，但全量校验耗时（3 GB 模型约 3 分钟），建议按需校验。
8. **截图不可重建**：原视频删除后，99 张字幕截图 + 16 张关键帧是唯一影像证据；这是“归档优先于删除”的核心原因。

## 7. 明确不执行

- 不删除、不移动、不覆盖任何现有文件；
- 不清理 cookies/URL/API 响应；
- 不删除临时 MP4、声道拆分、测试音频、探索性帧；
- 不迁移到 `future_path`；
- 不修改任何交付物内容。

以上动作需负责人批准后，按 `docs/file-lifecycle.md` 第 8 节流程执行，并同步更新 `MANIFEST.yaml`。
