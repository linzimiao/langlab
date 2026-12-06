# scripts/ · 脚本与生成器

## 1. 目录职责

`scripts/` 存放可复用的治理与构建脚本：台账生成、审计、未来的 Segment 02 管线。脚本必须可读、可重跑、无破坏性默认行为；不存放模型、媒体、cookie、token。

当前只有 `build_ledger.py`；Segment 01 的历史构建/测试脚本仍在 `/data/shared/media-lab/work/`，未来按 `future_path` 迁入 `scripts/seg01/`。

## 2. build_ledger.py

### 2.1 用途

读取 `MANIFEST.yaml`，生成：

- `MANIFEST.md`：逐文件可读台账（209 个项目文件 + 38 个环境缓存）；
- `file-ledger.html`：自包含交互台账（搜索、类别/状态筛选、派生谱系、文件详情、缺失提示）。

### 2.2 使用

```bash
cd /data/shared/langlab
python3 scripts/build_ledger.py
```

依赖：Python 3.12、PyYAML 6.0.3。无网络请求，无前端依赖。

输出示例（字节数随 MANIFEST 内容变化）：

```text
wrote /data/shared/langlab/MANIFEST.md (118,000 B 左右)
wrote /data/shared/langlab/file-ledger.html (201,000 B 左右)
files=247 missing=1
```

### 2.3 输入约束

- `MANIFEST.yaml` 必须含 `files`、`missing`、`totals`、`counts`；
- 每个文件条目含 `id/path/category/purpose/source/owner/derived_from/used_by/format/version/status/retention/delete_when/rebuildable/rebuild_note/checksum/size_bytes/notes/scope/future_path`；
- `status` 使用 `active/archived/temp/deprecated/missing`；
- 缺失记录单列 `missing`，不计入 `totals.total_files`；
- 派生关系用台账 ID，不用路径。

### 2.4 生成规则

- `MANIFEST.md` 的逐文件表按 ID 排序；路径显示为相对 `media-lab` 的路径；
- `file-ledger.html` 内嵌 JSON 数据，无外部 `<script src>`/`<link>`/http(s) 请求；
- HTML 默认只显示项目文件，勾选“显示环境缓存”后显示 38 个模型文件；
- 缺失记录 `MIS-001` 固定显示在表格中，状态为“缺失”；
- 生成物不手工编辑；改完 YAML 重新运行即可。

### 2.5 验证

```bash
cd /data/shared/langlab
python3 scripts/build_ledger.py
python3 - <<'PY'
import yaml
d = yaml.safe_load(open('MANIFEST.yaml'))
assert len(d['files']) == 247
assert len(d['missing']) == 1
print(d['totals'])
print(d['counts'])
PY
python3 - <<'PY'
from pathlib import Path
h = Path('file-ledger.html').read_text()
assert '__DATA__' not in h and '__STATS__' not in h
assert 'http://' not in h and 'https://' not in h
print('html ok', len(h.encode()), 'bytes')
PY
```

## 3. Segment 01 历史脚本（仍在 media-lab/work）

| 脚本 | 用途 | 状态 | 备注 |
| --- | --- | --- | --- |
| `asr_main.py` | faster-whisper 主转写，支持 large-v3/medium.en 与 VAD 开关 | active | 生成 ASR 证据 |
| `asr_probe.py` | 按起点/时长试转写全片 WAV | active | 用于 0–600 s 选段 |
| `diar_seg.py` | pyannote + 3D-Speaker 离线说话人分离 | active | 生成 2 人分段 |
| `diar_test.py` | 说话人嵌入/聚类阈值探索 | archived | 已被 `diar_seg.py` 取代 |
| `dl_model.py` | 从 hf-mirror 下载 large-v3 | active | 需要网络；模型不入 Git |
| `build_outputs.py` | 从 ASR 输出构建逐词 JSON 与逐字 SRT | **deprecated** | 断言 698 词，最终 701 词；重跑前必须修正 |
| `build_cleaned.py` | 生成清理版参考 SRT | active | 输出名与交付名不一致，见下 |
| `build_page.py` | 打包单文件 HTML 原型 | active | 依赖模板/JSON/MP4/封面 |
| `shots.py` | Playwright 桌面/移动截图 | active | 系统 Chromium，file:// |
| `test_page.py` | 原型早期交互检查 | archived | 已被 `test_final.py` 覆盖 |
| `test_details.py` | 逐词/版本/搜索专项检查 | archived | 已被 `test_final.py` 覆盖 |
| `test_final.py` | 最终验收：66 cues、701 词、无外部请求、交互与时间保持 | active | 最终验证脚本 |

### 3.1 已知脚本漂移

1. `build_outputs.py` 内部 `assert len(W) == 698`，交付 JSON 为 701 词；直接重跑会失败。该脚本标记 `deprecated`，最终 701 词版本含人工修订。
2. `build_cleaned.py` 输出 `out/seg01_cleaned_reference.srt`，交付文件为 `out/seg01_cleaned_reference_only.srt`；重跑会新增文件，不会覆盖交付物。
3. `build_page.py` 的 `ROOT` 硬编码 `/data/shared/media-lab`；迁移到 `langlab/artifacts` 后必须改路径。
4. `shots.py`/`test_*.py` 依赖 `/usr/bin/chromium` 与 Playwright；环境缺失时无法执行。

修脚本前先查 `MANIFEST.yaml` 的 `notes` 与 `docs/seg01-disposition.md`，不要用“重跑覆盖”掩盖差异。

## 4. 编写规则

- **无破坏性默认**：脚本默认只读或写入明确输出路径；不默认删除、覆盖、`rm -rf`、`git reset`。
- **路径显式**：用参数或 `Path(__file__)` 推导；不依赖当前工作目录的隐式相对路径（历史脚本例外，已在 README 说明）。
- **不写秘密**：不把 cookie/token/签名 URL 写入日志、异常、manifest、Git；敏感值从环境变量/临时文件读取，用完清理。
- **可重跑**：相同输入产生相同输出；输出先写临时文件再原子替换，避免半成品。
- **编码固定**：UTF-8；JSON `ensure_ascii=False`；SRT 用 LF。
- **校验和**：生成交付物后计算 md5/大小，更新 manifest，再重建台账。
- **失败可见**：断言失败给出具体文件/字段；不要 `except: pass`。
- **依赖最小**：优先标准库；新增依赖写入 README 与运行环境说明。

## 5. 未来脚本

建议在 Segment 02 前补充（非 v0.1 范围）：

- `audit_manifest.py`：全量核对路径、大小、md5、缺失与双向血缘；
- `promote_artifact.py`：按 `future_path` 迁移并更新 manifest；
- `verify_html.py`：无外部请求、关键交互、截图一致性的一键验收。

新增脚本前先在 `MANIFEST.yaml` 登记 `category: script`，写清 `purpose`、`used_by`、`retention`，并在本 README 增加一行。
