# data/ · 原始与中间数据

## 1. 定位

`data/` 存放**原始数据、中间件、证据与日志**：公开媒体流、转码 WAV、ASR 原始输出、VAD/说话人结果、烧录字幕截图、运行日志等。这些文件体积大、可再生成或含临时敏感信息，默认不进入 Git。

> v0.1 尚未搬迁：真实文件仍在 `/data/shared/media-lab/`。未来路径见 `MANIFEST.yaml` 的 `future_path`，当前路径见 `path`。

## 2. 当前数据概览

| 类别 | 代表文件 | 数量/大小 | 台账 ID 示例 | 说明 |
| --- | --- | ---: | --- | --- |
| 源音频 | `src/audio_raw.m4s` | 27,043,276 B | `SRC-001` | 公开 DASH 音频流；唯一音频母本 |
| 全片 WAV | `audio/full_16k_mono.wav` | 45,948,096 B | `INT-001` | 16 kHz 单声道，1435.88 s；可重建 |
| 段落 WAV | `audio/seg01_16k_mono.wav` | 7,187,278 B | `FIN-001` | 交付音频，224.6 s；同时在 `artifacts` 口径 |
| ASR 原始输出 | `work/asr_large_v3_pass1.json` 等 | 3 个，约 207 KB | `EVD-010`… | 逐词输出，证据归档 |
| VAD/说话人 | `work/vad_seg01*.json`、`work/diar_seg_k2.json`、`work/silences.json` | 5 个，约 5 KB | `EVD-014`、`EVD-030`、`EVD-132`… | 停顿与说话人标注依据 |
| 烧录字幕截图 | `work/subs/s_001.png`…`s_090.png`、`sheet_00.png`…`sheet_08.png` | 99 个，约 8.6 MiB（9,003,827 B） | `EVD-033`… | 原视频已删除，不可本地重建 |
| 关键帧/质检帧 | `work/frames/k_*.jpg`、`qc_*.png`、`work/check_frame_129.jpg` | 16 个，约 0.6 MB | `EVD-015`… | 校对报告引用 |
| 试听片段 | `work/spot_certain.wav`、`spot_youknow.wav` | 2 个，约 0.23 MB | `EVD-…` | 定点复核证据 |
| 日志 | `logs/*.log`、`*.done` | 7 个，约 0.6 KB | — | 运行证据；2 个 0 B 日志待清理 |
| 测试/临时 | `work/proto_media.mp4`、`ch_L/R.wav`、`check_mp4.wav` 等 | 53 个，37.06 MiB | `TMP-…` | 验收后清理；MP4 见下方警告 |

原视频 `src/video_raw.m4s`（原 20,012,193 B）已删除，记录为 `MIS-001`。因此 90 张字幕截图、关键帧、临时 MP4 **不能从本地原视频重建**，应优先归档。

## 3. 未来目录约定

```text
data/
└── seg01/
    ├── source/        # 公开音频流等源材料
    ├── audio/         # 全片/段落 WAV（中间件）
    ├── asr/
    │   ├── passes/    # pass1 / pass2 / medium.en
    │   ├── vad/       # VAD 结果与 silences
    │   └── diar/      # 说话人聚类
    ├── evidence/
    │   ├── subs/      # 90 帧 + 9 张联系表
    │   ├── frames/    # 关键帧/质检帧
    │   └── audio/     # 定点试听片段
    ├── logs/          # 运行日志
    └── temp/          # 临时文件；不进入 Git
```

## 4. 存储与 Git

- `data/` 默认不进入 Git；`.gitignore` 已忽略 `data/` 下除 `README.md` 外的内容。
- 超过 5 MB 的文件优先放对象存储/发布附件，manifest 记录 `path`、`checksum`、`size_bytes`。
- 不把模型缓存放进 `data/`；模型在 `models/`，manifest 中 `scope: environment`。
- 不把 cookie、token、签名 URL 写入 manifest 的 `notes` 或 Git；只记录“存在敏感文件”与清理建议。
- 迁移时按 `future_path` 逐批执行，同步更新 `path`、`checksum` 与引用。

## 5. 数据质量检查

```bash
# WAV 参数
ffprobe -v error -show_entries stream=codec_name,sample_rate,channels \
  -show_entries format=duration,size -of json audio/seg01_16k_mono.wav

# JSON 语法
python3 -m json.tool out/seg01_verbatim_words.json > /dev/null

# SRT 条数与首条
grep -c '^[0-9]\+$' out/seg01_verbatim.srt

# 文件校验和
md5sum audio/seg01_16k_mono.wav out/seg01_verbatim.srt
```

已知基线：`seg01_16k_mono.wav` 为 PCM s16le / 16 kHz / 1 channel / 224.6 s；`seg01_verbatim_words.json` 为 66 cues / 701 words / 13 pauses / 3 uncertain / 10 corrections。

## 6. 清理与保留

| 处理 | 文件 | 条件 |
| --- | --- | --- |
| 归档保留 | 源音频、全片 WAV、ASR/VAD/说话人、烧录字幕截图、关键帧、非空日志 | 项目归档或证据保留期满；截图类不可重建，优先保留 |
| 验收后删除 | `proto_media.mp4`、`fallback_audio.m4a`、`check_mp4.wav`、`ch_L/R.wav`、`test_0_120.wav/json`、探索性抽帧、0 B 日志 | Segment 01 验收通过；删除 MP4 前确认 HTML 内嵌副本可播放 |
| 立即清理 | `cookies*.txt`、`*_url.txt`、`view.json`、`playurl*.json` | 敏感/过期；本次治理只标记，不执行 |

**不要直接执行清理**：先查 `MANIFEST.yaml` 的 `used_by` 与 `delete_when`，再按 `docs/file-lifecycle.md` 第 8 节流程处理。

## 7. 模型缓存

`/data/shared/media-lab/models/` 共 38 个文件、4,782,898,913 B（约 4.45 GiB），包括 large-v3、medium.en、pyannote、3D-Speaker、WeSpeaker 与 tiny 缓存残留。它们不是项目资产：

- 不进入项目 Git；
- manifest 中 `scope: environment`，记录用途与 md5；
- 需要时用 `work/dl_model.py` 从上游重新下载；
- 不在 `data/` 下再复制一份。
