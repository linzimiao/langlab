# 听力 MVP 演示手册（v0.2）

> 状态：baseline · 最后校验：2026-12-06 · 负责人角色：工程
> 适用：本机 / 单机沙箱演示；不构成生产部署指南。
> 许可提醒：演示媒体版权状态为 `unknown_public`，**未经法律确认不得公开发布截图、音频或视频**；内部演示可以。

## 1. 演示目标（5 分钟能讲清什么）

1. 四域解耦：听力/口语/阅读/写作各自可访问，能力边界可见；
2. 真实材料：Segment 01 的音频、视频、字幕三路同步；
3. 多粒度：词/块/句/现象四级标注，点击即定位、可循环；
4. 双字幕：标准文本 vs 口语还原（连读/弱读/缩约）；
5. 预看：概览/结构/小测/思维导图/词汇，可跳过并记录原因；
6. 数据沉淀：行为事件入库，可还原一次完整学习会话。

## 2. 环境准备

前置：Python 3.12、PostgreSQL 14+、Node.js 20+、npm。媒体文件已在 `web/public/media/demo/seg01/`（不入库）。

```bash
cd /data/shared/langlab

# 1) 数据库（已存在可跳过）
make db-create
make migrate
make seed              # Segment 01 基础语料
make seed-listening    # 对齐/预看/听力域
make seed-domains      # 阅读/写作/口语骨架
make verify

# 2) 后端
make run               # http://127.0.0.1:8000

# 3) 前端（另开终端）
make web-setup         # 首次
make web-dev           # http://127.0.0.1:5173
```

打开：**http://127.0.0.1:5173/#/listening**

> Vite 已配置 `/api` 与 `/media` 代理到 `:8000`；若直接访问后端，媒体由 FastAPI `StaticFiles` 提供。

### 2.1 健康自检

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/api/v1/listening/capabilities | python3 -m json.tool
curl -fsS http://127.0.0.1:8000/api/v1/listening/segments | python3 -m json.tool
```

期望：

- `/health`：`status=ok`，`tables=113`、`views=12`、`schemas=9`（`public` 35 个应用表不变，0017 新增 6 张 `core` 工作台表）；
- capabilities：`status=mvp`、`maturity=demo-ready`；
- segments：1 条，`preview_ready=true`、`alignment_ready=true`、`sentence_count=66`。

## 3. 演示脚本（逐步）

### 3.1 预看（约 60 秒）

1. 进入 `#/listening`，看到“可理解性预看”卡片；
2. 依次点 **概览 / 结构 / 小测 / 思维导图 / 词汇**：
   - 概览：一句话总结 + 建议观看顺序；
   - 结构：按时间分段的 6 个部分；
   - 小测：3 题，选择后立即显示对错与解释；
   - 思维导图：6 个分支；
   - 词汇：8 个关键词。
3. 点 **跳过预看**，选择“只想直接听声音”，确认；
4. 点 **看完了，开始精听**（或跳过后的“开始精听”）。

**观察点：** 底部“学习会话”状态从“准备中”变为 `active`；事件已入队。

### 3.2 播放器（约 2 分钟）

1. 媒体默认视频；点“音频”可切换纯音频（同一时间轴）；
2. 速度：点 `1.5x`，确认音频变快、字幕仍同步；再点 `1x`；
3. 字幕模式：标准 / 口语还原 / 双字幕 / 关闭，逐一切换；
4. 层级：词 / 块 / 句 / 现象，观察字幕下方标签变化；
5. 点击一个 **词**（如 `commitment`）：
   - 播放头跳到该词起点；
   - 出现循环范围（精确到 0.1 s，如 `0:56.5–0:57.2`）；
   - 循环计数递增；
6. 点击一个 **句**：整句循环，计数递增；
7. 点击一个 **现象**（如 `that you → that'cha`）：跳到跨词区间。

**观察点：** 循环 chip 的计数从 ×1 增长；暂停/继续不丢失位置；切换视频/音频不重置进度。

### 3.3 数据闭环（约 60 秒）

在浏览器 DevTools → Network 过滤 `events`，能看到批量 POST；或直接查库：

```bash
# 最近会话
psql -d langlab -c "
SELECT id, preview_mode, status, started_at
FROM listening.sessions ORDER BY started_at DESC LIMIT 3;"

# 事件时间线
psql -d langlab -c "
SELECT seq, event_type, level, round(position_ms/1000.0,2) AS pos_s,
       round(start_ms/1000.0,2) AS start_s, round(end_ms/1000.0,2) AS end_s,
       loop_count, playback_rate
FROM listening.events
WHERE session_id = '<上一步的 session_id>'
ORDER BY seq;"

# 预看跳过原因
psql -d langlab -c "
SELECT skip_reason_code, skip_reason, dwell_ms
FROM listening.preview_views
WHERE session_id = '<session_id>';"
```

**讲解点：** 同一 `client_event_id` 重传不会重复计数；`session_end` 在关闭页面时仍会到达（keepalive）。

### 3.4 四域（约 60 秒）

- 顶部导航切到 **阅读**：1 篇 816 词文章，可调字号，右侧有阅读方法；
- **写作**：题目 + rubric 权重（0.4/0.35/0.25）+ 字数统计；提交按钮显示“阶段 2 开放”；
- **口语**：12 条影子跟读提示，来自已核对句锚点；页面明确标注“阶段 2 开放录音”。

**讲解点：** 四域只共享 `core` 视图与能力包络，不互相直接依赖；未实现功能显式标注，不伪装完成。

### 3.5 对齐编辑器（可选，约 1 分钟）

对齐修正需要登录 + CSRF。演示只读时跳过；要验证写路径：

```bash
# 1) 请求魔法链接（开发适配器写 logs/magic_links.log）
curl -fsS -X POST http://127.0.0.1:8000/api/v1/auth/magic-link/request \
  -H 'content-type: application/json' -d '{"email":"demo@example.com"}'
tail -n 1 logs/magic_links.log     # 取 verify 链接

# 2) 浏览器打开链接，完成登录；从 Cookie 取 langlab_csrf
# 3) 调 PATCH（unit_id 从 player/alignments 取；至少提供一个可改字段）
curl -fsS -X PATCH http://127.0.0.1:8000/api/v1/listening/alignments/<unit_id> \
  -H 'content-type: application/json' \
  -H "X-CSRF-Token: <csrf>" \
  -b 'langlab_session=<session>; langlab_csrf=<csrf>' \
  -d '{"spoken_text": "I am", "is_verified": true}'
```

> 不要在演示中修改真实语料；如需演示，改完再改回，或使用副本数据库。只传 `is_verified` 不会通过校验（必须至少改一个内容/时间字段）。

## 4. 截图与证据

截图目录：`artifacts/listening/`（约 0.3–0.5 MB/张）。

| 文件 | 内容 |
| --- | --- |
| `01-preview.png` | 预看卡片 + 概览 |
| `02-player.png` | 播放器全页（含控制区） |
| `02-player-viewport.png` | 播放器首屏（避免 sticky 顶栏拼接伪影） |
| `03-preview-quiz.png` | 预看小测反馈 |
| `04-player-viewport.png` | 播放器 + 词级标注 |
| `05-player-loop.png` | 循环中的单词/句子 + 计数 |
| `06-reading.png` | 阅读页 |
| `06-writing.png` | 写作页 |
| `06-speaking.png` | 口语页 |
| `07-audio-loop.png` | 音频模式 + 循环 |
| `08-word-level.png` | 词级对齐总览（701 行） |
| `09-mobile-preview.png` | 390 px 移动端预看与四域导航 |

> 全页截图时 sticky 顶栏可能出现在滚动位置而非顶部，这是 Playwright 拼接行为，不是页面 bug；以 viewport 截图为准。

### 4.1 重新生成截图（可选）

```bash
python3 - <<'PY'
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/chromium",
                          args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required"])
    page = b.new_page(viewport={"width": 1440, "height": 900})
    page.goto("http://127.0.0.1:5173/#/listening", wait_until="networkidle")
    page.screenshot(path="artifacts/listening/01-preview.png", full_page=False)
    b.close()
PY
```

> 需要本机已安装 `playwright` Python 包与 Chromium；未安装时截图目录已有历史版本，可直接引用。

## 5. 自动化验证

```bash
# 后端
make test                 # 143 passed（2026-12-06 基线）

# 前端
make web-test             # 14 passed
make web-build            # tsc --noEmit + vite build

# 健康门禁
make health               # Gate + 证据 + 快照 + 看板
```

关键测试文件：

| 文件 | 覆盖 |
| --- | --- |
| `tests/test_listening_api.py` | 播放载荷、预看、会话、事件幂等/校验/越权、汇总、对齐 PATCH |
| `tests/test_domain_contracts.py` | 四域能力包络与字段 |
| `tests/test_contract.py` | OpenAPI 路径/方法快照 |
| `tests/test_api.py` | 既有 API 回归 |
| `web/src/core/lib.test.ts` | 时间格式、当前 cue/词、字幕行、标签 |

## 6. 常见问题

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 打开页面 404 / 预看空白 | API 进程仍是旧代码 | 重启 `make run`；确认 `/api/v1/listening/capabilities` 返回 `mvp` |
| 媒体 404 | `web/public/media/` 缺失（不入库） | 运行 `make demo-media`；确认 `web/public/media/demo/seg01/` 三个文件存在 |
| 视频不自动播放 | 浏览器自动播放策略 | 演示时先点击播放；Playwright 用 `--autoplay-policy=no-user-gesture-required` |
| 点击词不循环 | 媒体未加载/未开始 | 先点一次播放；确认 `loadedmetadata` 后 `duration` 正常 |
| 循环计数一直是 0 | `requestAnimationFrame` 未启动 | 刷新页面重试；确认 `MediaStage` 已挂载（不是预看层） |
| 字幕与声音差半秒 | 浏览器解码/蓝牙延迟 | 属播放环境问题；用有线耳机、关闭省电模式复测 |
| 事件表没有记录 | 会话未创建/队列未 flush | 看 Network 的 `POST /sessions` 与 `/events`；确认匿名 ID 存在 |
| `session_end` 缺失 | 浏览器直接杀进程 | 属预期边界；用最后事件时间兜底，状态标 `abandoned` |
| 健康检查失败 `tracked files not in MANIFEST` | 新增文件未登记 | 在 `MANIFEST.yaml` 增加条目后 `make build-ledger` |

## 7. 演示边界（必须说明）

1. **版权**：`license_status=unknown_public`；截图/媒体仅内部演示，公开分发需法律确认。
2. **认证**：邮箱魔法链接为开发适配器（日志取链接），不是生产邮件；无 2FA/OIDC。
3. **数据库**：本地 PostgreSQL；无 RLS；多用户隔离在应用层。
4. **口语/阅读/写作**：骨架只读，不录音、不提交、不评分。
5. **推荐/自适应**：尚未上线；当前只沉淀数据与规则输入。
6. **性能**：单段、单机；未做并发/大文件/移动网络验证。
7. **可访问性**：键盘可操作、颜色对比达标；未做完整 WCAG 审计。

## 8. 演示结束后的清理

```bash
# 停止前端/后端：各自终端 Ctrl+C
# 可选：清理演示会话（保留结构，不删用户数据）
psql -d langlab -c "
DELETE FROM listening.events WHERE session_id IN (
  SELECT id FROM listening.sessions WHERE anonymous_id IS NOT NULL
    AND started_at < now() - interval '7 days'
);"
# 不要删除 listening.sessions 之外的语料/对齐/用户数据
```

## 9. 相关文档

- 架构决策：`docs/architecture/four-domain-architecture.md`
- 数据模型：`docs/data-model-v0.2.md`
- 对齐设计：`docs/architecture/multi-granularity-alignment.md`
- 数据沉淀：`docs/product/learning-data-sedimentation.md`
- API 契约：`docs/architecture/domain-api-contracts.md`
- 运行手册：`docs/operations/runbook.md`
