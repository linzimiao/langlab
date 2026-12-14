# Host 环境契约 · local-windows

> 最后验证：2026-12-14（TRAE / DeepSeek-V4.1-Flash）
> 遵循模板：`docs/ops/hosts/_TEMPLATE.md`
> 本文件记录**本机实际状态**，不是理想状态。任何字段改动都要同步提交。

## 1. 身份

| 项 | 值 |
| --- | --- |
| 标识 | local-windows (TRAE) |
| 操作系统 | Windows |
| 角色 | 开发（唯一能连库执行迁移的环境） |
| 仓库路径 | `D:\UnifiedPlatform\projects\langlab` |
| 最后验证 | 2026-12-14 |

## 2. 工具链版本

| 项 | 实际 | CI 基准 | 一致 |
| --- | --- | --- | --- |
| Python | **3.14.7** | 3.12 | ❌ 见 §8 |
| Node | **v25.2.1** | 见 `ci.yml` | 待对齐 |
| npm | 11.6.2 | | |
| PostgreSQL 服务端 | **16（Docker `pgvector/pgvector:pg16`）** | 16 | ✅ |
| PostgreSQL 客户端 | 18.7（本机原生） | — | 仅客户端 |
| pgvector | **1.0.0**（镜像内置） | 有 | ✅ |

## 3. 数据库

| 项 | 值 |
| --- | --- |
| 来源 | Docker 容器 `langlab-pg` |
| 主机与端口 | `127.0.0.1:5433`（**不是 5432**） |
| 数据库名 | `langlab` |
| 迁移版本 | `0021_subtitle_provenance` |
| 与仓库 head 一致 | ✅ |

**为什么用 Docker 而不是本机 PG 18**：Windows 上 pgvector 没有预编译包，需 MSVC + nmake 从源码编译，而本机无 MSVC。本机 PG 18 无法安装 `vector` 扩展，`db/schema.sql` 的 `CREATE EXTENSION vector` 会直接失败。Docker 镜像是唯一零编译路径。

## 4. Seed 步骤清单

| 命令 | 跑了没 | 结果 |
| --- | --- | --- |
| `alembic upgrade head` | ✅ | 21 个版本，到 `0021_subtitle_provenance` |
| `python db/seed_seg01.py` | ✅ | 66 句 / 701 词 / 275 词形 / 2 字幕版本 |
| `python scripts/seed_language.py` | ✅ | 3 packs / 340 UI messages / 3 adapters / 282 tags |
| `python scripts/seed_workbench.py` | ❌ 未跑 | 需要时再跑 |

> **`seed_language.py` 是必需步骤**。漏跑会导致 `GET /api/v1/language/settings` 返回 500 `ForeignKeyViolation`（2026-12-14 实测定性：环境差异，非代码缺陷）。已加入 `env_selfcheck.py` 的 `seed_language_*` 断言。

## 5. 媒体与外部资产

| 资产 | 在位 | 缺失后果 |
| --- | --- | --- |
| `web/public/media/demo/` | ❌ **空** | 依赖媒体的 seed 会 SKIP；前端无法播放视频 |
| 原始母本 720p（823 MB，SHA256 `67cd402b…`） | 在 `D:\Downloads\HQTS播客空间_…_v1\`，未归位 | 无真实音视频验收 |
| 原始母本 1080p（926 MB，SHA256 `f41fec24…`） | 仅云端 | 同上 |

## 6. `.env` 键名（不含值）

```
DATABASE_URL, LANGLAB_ALLOWED_ORIGINS, LANGLAB_AUDIO_DIR, LANGLAB_BACKUP_DIR,
LANGLAB_COOKIE_SECURE, LANGLAB_ENV, LANGLAB_EVIDENCE_DIR, LANGLAB_INSPECTION_DIR,
LANGLAB_MAGIC_LINK_REDIRECT, LANGLAB_PROJECT_ROOT, LANGLAB_PUBLIC_DOMAIN,
LANGLAB_REVIEW_EMAILS, LANGLAB_SECRET_KEY, LANGLAB_SEED_PATH, LANGLAB_SESSION_DOMAIN,
LANGLAB_SMTP_FROM, LANGLAB_SMTP_HOST, LANGLAB_SMTP_PASSWORD, LANGLAB_SMTP_PORT,
LANGLAB_SMTP_USER, LANGLAB_TOKEN_FILE, LANGLAB_VIDEO_DIR
```

`.env` 已被 `.gitignore:36` 忽略，不入库。

## 7. 自检输出（2026-12-14 原始粘贴）

```text
[PASS] refspec                    full (1 rule)
[PASS] branch                     master
[PASS] head                       91672d9
[PASS] behind_origin_master       0
[WARN] dirty_files                3
[PASS] migration_head_repo        0021_subtitle_provenance
[PASS] migration_head_db          0021_subtitle_provenance
[PASS] migration_head_match       db=0021_subtitle_provenance repo=0021_subtitle_provenance
[PASS] health                     tables=114 views=12
[PASS] health_schema              0021_subtitle_provenance
[WARN] python                     3.14.7 (CI=3.12)
[PASS] node                       v25.2.1
[PASS] web_node_modules           present
[PASS] seed_segments              1
[PASS] seed_word_occurrences      701
[PASS] seed_language_registry     3
[PASS] seed_language_ui_messages  340
[WARN] media_demo                 0 file(s), 0.0 MB -> seeds that need media will SKIP
[PASS] env_keys                   22 keys

summary: PASS=16 WARN=3 FAIL=0 SKIP=0
```

## 8. 已知差异与绕行

| 差异 | 原因 | 绕行 | 风险 |
| --- | --- | --- | --- |
| Python 3.14.7 ≠ CI 3.12 | 本机全局 Python 较新 | 暂不降级；`env_selfcheck` 标 WARN | 可能出现"本地绿、CI 红"；出现即定位到此处 |
| DB 端口 5433 ≠ 5432 | Docker 映射，避开本机 PG 18 | `.env` 的 `DATABASE_URL` 已指向 5433 | 切换环境时容易忘；已在 §3 显著标注 |
| pgvector 靠 Docker | Windows 无预编译包、无 MSVC | 保留容器；`docker start langlab-pg` | 容器删了要重建（数据在 volume `langlab-pgdata`） |
| media/demo 为空 | 母本未归位 | 需要时从 Downloads 或云端取 | 静默 SKIP 会被误当"通过" |

## 9. 启动命令（本机实跑验证过）

```powershell
# 1) 容器
docker start langlab-pg          # 或首次：python start_langlab_pg.py

# 2) 加载 .env（PowerShell 不会自动读）
Get-Content .env | ForEach-Object {
  if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
    [Environment]::SetEnvironmentVariable($matches[1].Trim(), $matches[2].Trim(), 'Process')
  }
}
$env:PYTHONPATH = "."

# 3) 后端
python -m uvicorn api.main:app --port 8000 --host 127.0.0.1

# 4) 前端（另一个终端，必须非沙箱，Vite 要写临时文件）
cd web; npm run dev

# 5) 自检
python scripts/env_selfcheck.py
python scripts/repo_sync_status.py --strict
```
