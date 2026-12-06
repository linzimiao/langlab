# artifacts/ · 对外交付物

## 1. 定位

`artifacts/` 存放**可直接交付、需要版本管理**的成果：字幕、词级 JSON、质检报告、音频、单文件 HTML、验收截图。它们应满足：

- 可独立分发，不依赖内部 `work/` 临时文件；
- 有明确版本与校验和；
- 可由 `MANIFEST.yaml` 追溯到上游数据与脚本；
- 不包含 cookie、token、签名 URL、未授权素材。

> v0.1 尚未搬迁：真实文件仍在 `/data/shared/media-lab/`。未来路径见下表 `future_path`。

## 2. 当前交付物

| 台账 ID | 当前文件 | 大小 | MD5 | 未来路径 | 备注 |
| --- | --- | ---: | --- | --- | --- |
| `FIN-004` | `out/seg01_verbatim.srt` | 6,690 B | `911b62a81fcc9c1d794eeab8204f1abe` | `artifacts/seg01/seg01_verbatim.srt` | 逐字稿，66 条，13 处停顿 |
| `FIN-005` | `out/seg01_verbatim_words.json` | 151,009 B | `b1eb174f72475a1557fe4ea6a6f89918` | `artifacts/seg01/seg01_verbatim_words.json` | 701 词，3 处不确定，10 处修正 |
| `DOC-002` | `out/seg01_qc_report.md` | 8,469 B | `2539c22cb0583667536575945cc7d578` | `docs/reports/seg01_qc_report.md` | 中文质检报告 |
| `DOC-001` | `out/seg01_crosscheck_burnedin.md` | 5,503 B | `07414c312686a7e5d01d03b2cbc403f4` | `docs/reports/seg01_crosscheck_burnedin.md` | 烧录字幕交叉核对 |
| `FIN-002` | `out/seg01_cleaned_reference_only.srt` | 6,530 B | `c002d1207e07f628a40c6a0bee95ee3c` | `artifacts/seg01/seg01_cleaned_reference_only.srt` | 仅参考，不作为逐字稿 |
| `FIN-001` | `audio/seg01_16k_mono.wav` | 7,187,278 B | `84fefcbab249c8a462c18873b6a745bd` | `artifacts/seg01/audio/seg01_16k_mono.wav` | 16 kHz 单声道 PCM，224.6 s |
| `FIN-003` | `out/seg01_prototype.html` | 7,259,279 B | `a5468dd556cbf2b28f486169c01f99c1` | `artifacts/seg01/seg01_prototype.html` | 单文件交互原型 |
| `EVD-008` | `out/prototype_desktop.png` | 396,239 B | `aa6db2e8586a00697c3f8abe370f447e` | `artifacts/seg01/prototype_desktop.png` | 桌面验收截图 1440×1388 |
| `EVD-009` | `out/prototype_mobile.png` | 298,409 B | `468b95bad932a7c3348d7b100ba986b1` | `artifacts/seg01/prototype_mobile.png` | 移动验收截图 390×2184 |

7 项主要交付物 = 上述前 7 行（6 个数据/文档 + 1 个 HTML）；另 2 张截图为验收证据。

`work/proto_media.mp4` **不是交付物**：它是临时视频，`temp / delete-after-acceptance`，仅因 HTML 内嵌其副本而暂时保留。不要把 MP4 当唯一视频源分发。

## 3. 版本与命名

- 当前文件为 `v1`，文件名暂不带 `_v1`；manifest `version: v1`。
- 新版本用 `_v2` 后缀，例如 `seg01_verbatim_v2.srt`；旧版标 `archived`，不删除。
- 交付物名称必须能看出“片段 + 内容 + 变体”：`seg01_verbatim`、`seg01_verbatim_words`、`seg01_cleaned_reference_only`、`seg01_qc_report`。
- 不覆盖旧版；需要修订时新增版本并更新 manifest 的 `derived_from`/`used_by`。
- 清理版必须保留 `_reference_only` 后缀，防止被误当逐字稿。

## 4. 发布前检查

1. `md5sum` 与 `MANIFEST.yaml` 的 `checksum` 一致；
2. SRT 能被播放器/解析器打开，条数与 JSON cues 一致；
3. JSON 通过 `python3 -m json.tool`，词数/停顿/修正数与 QC 报告一致；
4. WAV `ffprobe` 为 16 kHz / mono / s16le / 224.6 s；
5. HTML 双击可打开，无外部请求，无控制台错误，视频/字幕/切换/搜索可用；
6. 截图与当前 HTML 版本匹配，不遮挡关键 UI；
7. 不含 cookie、token、签名 URL、绝对临时路径；
8. 文件大小与 manifest 的 `size_bytes` 一致；
9. 更新 `MANIFEST.yaml` 后运行 `python3 scripts/build_ledger.py`；
10. 发布包只包含 `artifacts/` 中的交付物与必要文档。

## 5. 打开原型

```bash
# 桌面环境直接双击，或：
google-chrome /data/shared/media-lab/out/seg01_prototype.html
# 或
microsoft-edge /data/shared/media-lab/out/seg01_prototype.html
```

无需服务器。HTML 约 7.26 MB，内嵌 224.6 s 视频与字幕数据；首次打开可能短暂解码。不要用文本编辑器修改 HTML；修改 `work/page_template.html` 与 `work/build_page.py` 后重新构建。

## 6. 大文件与 Git

- `seg01_prototype.html` 约 7.26 MB，`seg01_16k_mono.wav` 约 7.19 MB，超过普通 Git 对象的舒适区。
- 建议 Git LFS 或发布附件/对象存储；manifest 记录 `checksum` 与 `size_bytes`，不依赖 Git 历史保真。
- 不把 `proto_media.mp4`、模型缓存、截图帧放入 `artifacts/`。
- 若使用 LFS，至少跟踪 `artifacts/seg01/*.html`、`artifacts/seg01/*.png`、`artifacts/seg01/audio/*.wav`；具体 `.gitattributes` 在首次建仓时添加。

## 7. 交付物与证据的边界

- `final`：对外承诺的内容，必须版本化、可校验；
- `doc`：解释与质检，随交付物保留；
- `evidence`：支撑结论的截图/原始输出，放 `data/evidence/`，不进入发布包；
- `temp`：验收后删除，不进入发布包。

如果某个截图被写进 README/QC 报告，它仍是 evidence，不是 final；发布包可选择性附带，但 manifest 分类不变。
