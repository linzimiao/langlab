# Preview 垂直切片：结构画布 + 任意层级锚点 + 状态保持

- 状态：实现规格 v1.0（2026-12-09 用户确认开工）
- 目标：只证明一件事——**这三件事能同时跑通**，不是完整工作台
- 前置：`PRODUCT.md` §8 已确认取舍；`DOMAIN.md` §4 表契约；`INTERACTION.md` §1–§5
- 边界：仅 Preview 镜头；不做 Learn/Review/Recite/Create

## 1. 目标与非目标

| 要证明 | 判定 |
| --- | --- |
| 结构画布是主视觉 | 首屏无视频居中、无字幕列表、无营销卡；画布 ≥60% 宽 |
| 任意层级锚点 | 摘要/章/段/句/语块/词/字母组合都能选中、定位、笔记、掩码 |
| 状态保持 | 刷新、切镜头、切回后，视口/选择/播放头/笔记/掩码不丢 |
| 个人层不污染 canonical | 个人切分/合并只引用 canonical；导出/删除可用；旧版有标记 |

| 明确不做 | 原因 |
| --- | --- |
| 首访/Discovery/测评/计划 | 切片只验证工作台表面 |
| 外部素材、上传、版权处理 | 先用一段真实素材 |
| 自由拖拽节点/布局模式 | 后续增强；预留 `node_positions` |
| 公开提交/审核流/协作 | Preview 只产生 personal |
| Learn/Review/Recite/Create 完整功能 | 状态可切换，功能后置 |
| 全量 AI 摘要/出题/评分 | 结构可先用规则/人工种子 |

## 2. 素材

| 项 | 值 |
| --- | --- |
| 素材 | Segment 01《开场与“好销售员”的特质》，A 级候选 |
| 时长 | 224.6s（3:44），符合 3–5 分钟 |
| 媒体 | `web/public/media/demo/seg01/proto_media.mp4` + `seg01_16k_mono.wav`，同长 224.6s |
| 转写 | `data/seed/seg01_verbatim.srt`，66 句 / 701 词，已人工校对口径 |
| 结构 | 章/段由规则切分，句用 utterances，语块按词边界规则分组，词用 word_occurrences；页面标“演示结构” |
| 定义 | 为 5 个词根/字母组合条目建 KnowledgeEntryVersion；15 个字母组合 occurrence 用 `definition_ref` 钉住当时的版本 |
| 标注 | 若素材/转写状态未达 A 级，页面必须显示“演示素材/演示结构”，不得冒充正式内容 |

## 3. 主视觉与舞台

| 区域 | 契约 |
| --- | --- |
| 画布 | 主区域；树/思维导图：分支、层级、折叠；**不是缩进列表**；自动布局 |
| 舞台 | 右侧停靠：视频小窗 + 音频波形 + 文字轨；视频可在场但不占中心、不自动隐藏 |
| 三轨 | 视频/音频/文字各自独立开关；刷新后保持；`V` 只切视频 |
| 检查器 | 选中什么显示什么；无选择显示空态与操作说明，不显示卡片墙 |
| 状态条 | 底部：当前镜头、选择层级、版本、保存状态、旧版标记 |

## 4. 画布与语义缩放

| 能力 | 契约 |
| --- | --- |
| 布局 | 根在左、层级向右；分支/父子边/折叠；折叠只隐藏子树，不压缩兄弟位置 |
| 语义缩放 | 连续链：**摘要 → 章 → 段 → 句 → 语块 → 词 → 字母组合**，同一画布不换页 |
| LOD 阈值 | L0 0.20–0.55 / L1 0.55–1.10 / L2 1.10–2.20 / L3 2.20–4.40 / L4 4.40–8.00 |
| 视口记忆 | 按 `(viewer, material, lens)` 保存；首次进入目标镜头继承当前视口；返回原镜头恢复原视口 |
| 方向感 | 面包屑 + 小地图 + 选中钉；聚焦时其余节点降透明度，不弹窗 |
| 命中 | 指针位置 → 当前 LOD 最深对象；`Alt+点击` 上跳父级；点击空白清空选择 |
| 规模 | 本切片实际 1,010 个节点（4 章 / 12 段 / 66 句 / 210 语块 / 701 词 / 15 字母组合）；1k 内保持 60fps 基线 |

## 5. 选择、检查器与动作

| 对象 | 可做 |
| --- | --- |
| 摘要/章/段/句/语块/词 | 选中、定位、播放范围、循环、笔记、掩码、提问入口（可禁用并说明） |
| 字母组合/词根词缀 | 同上；显示 `definition_ref` 指向的定义版本与来源 |
| 任意对象 | 笔记/掩码共用 `annotations + annotation_targets`，不设句子专利 |
| 选择总线 | 画布、文字轨、检查器、小地图三处同步高亮；一处选择，多处 ≤50ms 反映 |
| 播放头 | 独立状态；选择默认 seek 并暂停；手动 seek 后关闭跟随 |

## 6. 数据（切片最小集）

| 实体 | 表 | 切片用法 |
| --- | --- | --- |
| Material | `core.content_items` + `public.segments` | 现有 Segment 01 身份 |
| Asset | `public.video_sources` / `media_assets` | 本地 mp4/wav/poster |
| Segment | **`core.structure_segments`** | 树；稳定 `segment_uid`；版本绑定 |
| Transcript | `public.utterances` + `subtitle_versions` | 句级文本/时间；不新建整轨版本 |
| Token/Occurrence | `public.word_occurrences` + 词级 Segment | 词时间、字符区间；字母组合用字符区间 |
| Annotation | **`core.annotations` + `core.annotation_targets`** | 笔记/掩码/切分/合并共用锚点 |
| KnowledgeEntryVersion | **`core.content_versions(kind='knowledge_entry')`** | 定义 payload；occurrence `definition_ref` 钉住 |
| PersonalOverlay | **`core.personal_overlays`** | 四字段 + 视口/切分/导出/删除 |
| ViewerState | **`core.viewer_states`** | 视口按镜头、选择、播放头、轨道、折叠 |
| EventLog | `core.activity_events`（扩展 event_type） | 打开/镜头/选择/视口/笔记/掩码/切分/导出 |

## 7. 状态保持

| 状态 | 键 | 恢复 |
| --- | --- | --- |
| 视口 | `(viewer, material, lens)` | 返回镜头恢复；无记录继承当前 |
| 选择 | `(viewer, material)` | 解析 exact/moved/missing；missing 显示幽灵 |
| 播放头 | `(viewer, material)` | 恢复但暂停，不自动播放 |
| 折叠 | `(viewer, material)` | 恢复折叠集合 |
| 三轨显隐 | `(viewer, material)` | 恢复；视频不得自动隐藏 |
| 笔记/掩码 | annotations | 按版本解析；刷新后仍在 |
| 个人切分/合并 | personal_overlays | `base_version_id` 过期标“基于旧版本” |

## 8. 演示脚本（7 步）

| # | 操作 | 应看到 |
| --- | --- | --- |
| 1 | 打开 `/workbench` | 结构画布居中，视频在右 dock，不是视频中心 |
| 2 | 滚轮从摘要缩到字母组合 | 同一画布连续换 LOD，不换页、不丢选择 |
| 3 | 依次点词/语块/句/段 | 每次 seek + 画布/文字轨/检查器三处高亮 |
| 4 | 给语块加笔记，刷新 | 笔记还在，角标 +1，锚点版本正确 |
| 5 | Preview→Learn→Preview | 选择/播放头/笔记不丢；回到 Preview 恢复原视口 |
| 6 | 关视频轨、开音频/文字 | 视频不自动隐藏；三轨各自独立；刷新保持 |
| 7 | 句上切分→导出→删除；模拟 canonical 升版 | canonical 不变；导出有 JSON；删除恢复；旧切分标“基于旧版本” |

## 9. 验收测试（P-01–P-08）

| ID | Given | When | Then |
| --- | --- | --- | --- |
| P-01 | 打开素材 | 首屏渲染 | 画布 ≥60% 宽；无视频居中/字幕列表；画布是分支树 |
| P-02 | 摘要 LOD | 连续缩放到字母组合 | 经过章/段/句/语块/词，无页面跳转；选择不丢 |
| P-03 | 任一层级对象 | 点击词/语块/句/段 | 播放头 seek；画布/文字轨/检查器同对象高亮 |
| P-04 | 语块 | 加笔记并刷新 | 笔记存在；锚点 `content_version_id` 正确；角标 +1 |
| P-05 | Preview 已设视口/选择 | 切 Learn 再切回 | 选择/播放头/笔记保持；Preview 视口恢复原值 |
| P-06 | 三轨默认开 | 关视频轨、开音频/文字、刷新 | 视频不自动隐藏；三轨状态独立且持久 |
| P-07 | canonical 句 | 个人切分/合并、导出、删除 | canonical 行不变；导出 JSON 只含引用；删除恢复原树 |
| P-08 | 已发布 v1 | 发布 v2 后打开旧笔记/旧切分 | 旧引用仍读 v1；UI 标“基于旧版本”；不静默重挂 |

> P-01–P-08 是 `ACCEPTANCE.md` A-01/A-05/A-06/A-07/A-08/A-12/A-13 的 Preview 子集；实现时以本表为准，A-xx 保留全量。

## 10. 实施顺序

| 步 | 内容 | 完成信号 |
| --- | --- | --- |
| 1 | 迁移 + 种子：结构树、词/字母组合、定义版本、演示素材 | 树 API 返回 1,010 节点、时间齐全 |
| 2 | 画布：布局、LOD、视口记忆、小地图/面包屑 | P-01/P-02 通过 |
| 3 | 选择总线 + 舞台三轨 + 检查器 | P-03/P-06 通过 |
| 4 | 笔记/掩码任意锚点 + viewer state | P-04/P-05 通过 |
| 5 | 个人切分/合并 + 导出/删除 + 旧版标记 | P-07/P-08 通过 |
| 6 | pytest + Playwright + healthcheck + 公网验证 | 8/8 通过，零 console error |

## 11. 完成定义

- P-01–P-08 全部通过（API pytest + Playwright 各覆盖）。
- 演示脚本 7 步可现场走通；桌面 1440×900 与移动 390×844 可用。
- 迁移 additive、迁移前全量备份；不改现有页面/接口；不 push、不合并 master。
- 页面明确标注“演示素材/演示结构”；已知限制写入回报。

## 12. 实现记录（2026-12-09）

| 项 | 结果 |
| --- | --- |
| 迁移 | `0017_workbench_slice` additive 建 6 表（content_versions/structure_segments/annotations/annotation_targets/personal_overlays/viewer_states）+ `activity_events` 扩展列；迁移前全量备份 `.backups/langlab-20261209T135150Z.dump` |
| 种子 | 1,010 节点（4 章/12 段/66 句/210 语块/701 词/15 字母组合）、5 个知识条目版本；页面标“演示素材/演示结构” |
| API 测试 | `pytest tests/test_workbench_api.py`：6/6 通过 |
| 浏览器验收 | `scripts/workbench_acceptance.js`：P-01–P-08 全部通过，零 console/page error；结果 `artifacts/preview-slice/acceptance-results.json` |
| 公网 | 生产构建经 5181 单源代理与 Cloudflare quick tunnel 发布；`/workbench` HTTP 200，桌面 1440×900 与移动 390×844 截图零控制台错误 |
| 产物 | `artifacts/preview-slice/final-desktop-1440x900.png`、`final-mobile-390x844.png`、`personal-overlay-export.json` |

已知限制：只实现 Preview 与 Learn 镜头切换；startIntent/问 AI/轻反馈/完整 Learn 不在本切片；文字轨为句级同步；仅一段演示素材；匿名 viewer 以 UUID 标识；quick tunnel URL 为临时地址。
