# 对象存储 v0.1

数据库只保存对象**元数据与引用**，不保存音频、视频、HTML、截图等二进制。v0.1 使用本地文件系统作为对象存储后端，接口按 S3/MinIO 的方式设计，后续可平滑切换。

## 1. 存储模型

`media_assets` 表的关键字段：

| 字段 | 含义 | 示例 |
|---|---|---|
| `storage_backend` | 后端类型：`local` / `s3` / `minio` / `gcs` | `local` |
| `storage_root` | 挂载根目录或 bucket 前缀 | `/data/shared` |
| `object_key` | 相对根目录的稳定键 | `media-lab/audio/seg01_16k_mono.wav` |
| `uri` | 逻辑 URI，不保证可直接 curl | `local://media-lab/audio/seg01_16k_mono.wav` |
| `sha256` | 文件内容哈希，用于去重/校验 | 64 位小写十六进制 |
| `bytes` | 字节数 | `7187278` |
| `mime_type` | MIME 类型 | `audio/wav` |
| `width` / `height` | 图片/视频尺寸（可空） | `1600` / `1000` |
| `duration_seconds` | 音视频时长（可空） | `224.6` |
| `segment_id` | 片段级对象；源视频级对象为空 | 片段 01 |

约束：`UNIQUE (storage_backend, object_key)` 防止同一后端重复登记；`sha256` 必须为 64 位小写十六进制。

v0.1 的 `uri` 是逻辑地址，不是公开下载链接。读取方应使用 `storage_backend + storage_root + object_key` 解析真实路径；不要假设 `local://` 能被浏览器直接打开。

## 2. 本地布局

当前根目录为 `/data/shared`，对象键沿用已有媒体目录，避免复制或移动原文件：

```text
/data/shared/
├── media-lab/
│   ├── src/audio_raw.m4s
│   ├── audio/seg01_16k_mono.wav
│   └── out/seg01_verbatim.srt
│       ├── seg01_cleaned_reference_only.srt
│       ├── seg01_verbatim_words.json
│       ├── seg01_prototype.html
│       ├── prototype_desktop.png
│       └── prototype_mobile.png
└── langlab/                  # 平台代码/文档，不放入媒体对象
```

建议的未来对象键规范（新对象使用，不迁移旧文件）：

```text
videos/{video_uuid}/source/audio.m4s
videos/{video_uuid}/derived/seg01_16k_mono.wav
videos/{video_uuid}/subtitles/verbatim.v1.srt
videos/{video_uuid}/artifacts/prototype.v1.html
```

`object_key` 一经写入不要修改；需要新版本时新增键并在元数据中记录 `version`/`role`。所有对象登记前计算 sha256 和字节数，禁止只凭文件名判断内容。

## 3. S3 / MinIO 适配

生产环境建议使用 S3 兼容对象存储（AWS S3、MinIO、Cloudflare R2 等）。适配方式：

1. `storage_backend` 改为 `s3` 或 `minio`；
2. `storage_root` 存 bucket 名（如 `langlab-prod`），不要放密钥；
3. `object_key` 保持同样的相对键；
4. `uri` 改为 `s3://{bucket}/{key}` 或 `minio://{bucket}/{key}`；
5. 访问凭据只从环境变量/密钥管理读取，绝不写入数据库、日志或仓库；
6. 上传时设置 `Content-Type`、`Cache-Control` 和服务端加密；下载前做权限校验；
7. 公开资源使用短期签名 URL，不把长期密钥放进前端；
8. 用 `sha256` 做上传后校验；大文件用分片上传并记录 ETag 作为辅助。

本地与 S3 的差异只在解析层，API/表结构不需要改。`media_assets` 不保存 bucket 凭据、签名 URL 或临时 token。

## 4. 生命周期与删除

| 对象类型 | 建议保留 | 删除触发 |
|---|---|---|
| 源音频/视频 | 按 `video_sources.retention_policy`；当前 `metadata_and_derived_audio` 仅保留派生音频 | 下架、版权请求、保留期到期 |
| 片段 WAV | 与片段生命周期一致 | 片段删除/重建 |
| 字幕/词级 JSON | 长期（可直接重建则保留版本） | 版本废弃且无引用 |
| HTML/截图 | 作为验收证据保留 | 验收结束后可转归档 |
| 临时转码/中间文件 | 短期 | 任务成功或失败后按 TTL 清理 |

删除对象前先检查 `media_assets` 引用、`processing_jobs` 输入输出和 `subtitle_versions`；数据库行使用 `deleted_at` 软删除，二进制删除必须单独审批并记录审计。`sha256` 可用于确认删除的是正确对象，也用于备份恢复后的完整性校验。

当前临时 MP4 `media-lab/work/proto_media.mp4` 未登记为 `media_assets`，仍按文件治理清单作为临时文件管理；验收后按 TMP-044 的规则处理。

## 5. 一致性检查

```sql
-- 登记但文件缺失、或文件大小不一致
SELECT id, object_key, bytes, sha256
FROM media_assets
WHERE deleted_at IS NULL
ORDER BY object_key;

-- 按哈希找重复对象
SELECT sha256, count(*), array_agg(object_key)
FROM media_assets
WHERE deleted_at IS NULL
GROUP BY sha256
HAVING count(*) > 1;
```

离线校验脚本应遍历 `storage_root/object_key`，重算 sha256 并与数据库比对；发现不一致时先标记资产异常，不要直接覆盖。切换 S3/MinIO 后，同样的校验逻辑通过 SDK 读取对象流完成。

## 6. 已知限制

- v0.1 没有上传 API、签名 URL、权限代理或 CDN；
- 本地路径依赖云电脑挂载，换机器后需要重新挂载 `/data/shared`；
- `uri` 是逻辑地址，不是用户可访问链接；
- 没有自动清理任务；临时文件删除仍需人工/脚本审批；
- 未做服务端加密和跨区域复制。
