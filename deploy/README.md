# 服务器部署（Ubuntu 24.04 单机）

目标：一台全新 Ubuntu 24.04，Nginx 终止 TLS，uvicorn 只监听 `127.0.0.1:8000`，静态前端由 Nginx 提供，PostgreSQL 16 + pgvector 本机运行。所有脚本均可在空机上重复执行。

约定：

| 项 | 值 |
| --- | --- |
| 代码目录 | `/opt/langlab` |
| 运行用户 | `langlab`（systemd 用户，无登录 shell） |
| 环境文件 | `/etc/langlab/langlab.env`（0600，root） |
| API | `127.0.0.1:8000`，systemd `langlab-api.service` |
| 前端 | `/opt/langlab/web/dist`，Nginx 站点 `langlab.conf` |
| 备份 | `/opt/langlab/.backups`，`langlab-backup.timer` 每日 03:15 |

## 0. 前置条件

- Ubuntu 24.04，root 或 sudo；至少 2 GB 内存、10 GB 空闲磁盘（仓库 + Node 依赖 + 备份）。
- 域名 A/AAAA 记录已指向服务器公网 IP；安全组/防火墙放行 22、80、443。
- 首次安装约 10–15 分钟，主要耗时在 apt、pip、npm 下载。

## 0.1 登录密钥（腾讯云轻量）

在腾讯云控制台「轻量应用服务器 → SSH 密钥」导入 `~/.ssh/langlab_hk_deploy.pub` 的整行公钥；创建实例时选择「密钥登录」并选中该密钥，已创建的实例可在实例详情中绑定/重置密钥。

只能用密码登录时，登录服务器后手工写入：

```bash
install -d -m 0700 /root/.ssh
printf '%s\n' '<粘贴 langlab_hk_deploy.pub 的整行内容>' >> /root/.ssh/authorized_keys
chmod 600 /root/.ssh/authorized_keys
```

本地连接（默认 22 端口，非默认时加 `-p <PORT>`）：

```bash
ssh -i ~/.ssh/langlab_hk_deploy -o IdentitiesOnly=yes root@<SERVER_IP>
```

## 1. 基础环境

```bash
sudo deploy/bootstrap.sh
```

安装 Python 3.12、Node 22（NodeSource）、PostgreSQL 16 + `postgresql-16-pgvector`、Nginx、certbot、ufw；创建 `langlab` 用户与目录，启用 `postgresql`/`nginx`，放行 OpenSSH 与 Nginx Full。

## 2. 获取代码

```bash
sudo git clone <repo-url> /opt/langlab
```

`bootstrap.sh` 只创建空的 `/opt/langlab`，因此可直接 clone；日志、备份、导出目录由 `deploy_app.sh` 创建。

或在开发机同步（不要带 `.git`、`node_modules`、`.venv`、`logs`、`.backups`）：

```bash
rsync -av \
  --exclude .git --exclude node_modules --exclude .venv \
  --exclude logs --exclude .backups --exclude web/dist \
  ./ root@<server>:/opt/langlab/
```

## 3. 环境文件

```bash
sudo install -d -m 0750 /etc/langlab
sudo install -m 0600 deploy/langlab.env.example /etc/langlab/langlab.env
sudo editor /etc/langlab/langlab.env
```

至少替换：

- `DATABASE_URL` 中的密码（建议 `openssl rand -hex 24`，避免 URL 转义问题）。
- `APP_BASE_URL=https://<域名>`。
- `RESEARCH_PII_KEY`（`python3 -c "import secrets; print(secrets.token_urlsafe(32))"`）。
- 需要真实邮件登录时，把 `EMAIL_ADAPTER` 改为 `smtp` 并填写 SMTP 段；默认 `console` 会把登录链接写入 `/opt/langlab/logs/magic_links.log`。

环境文件含数据库密码，权限保持 `0600`，不要提交到 Git。

## 4. 建库与扩展

```bash
sudo deploy/init_db.sh
```

按 `DATABASE_URL` 创建/更新 `langlab` 角色、创建数据库，并以 postgres 超级用户安装 `pgcrypto`、`citext`、`pg_trgm`、`unaccent`、`vector`。脚本幂等；重复执行只会重设角色密码。

## 5. 演示媒体

`web/public/media/` 被 `.gitignore` 排除，不会随 `git clone` 下来。构建前从开发机同步（约 12 MB）：

```bash
sudo install -d -o langlab -g langlab /opt/langlab/web/public/media
sudo rsync -av web/public/media/ root@<server>:/opt/langlab/web/public/media/
```

缺少媒体时页面仍能打开，但听力/工作台的音频与视频请求会 404。

## 6. 安装 systemd 单元

```bash
sudo install -m 0644 deploy/systemd/production/langlab-api.service \
  deploy/systemd/production/langlab-backup.service \
  deploy/systemd/production/langlab-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable langlab-api.service
```

## 7. 首次部署

```bash
sudo RUN_SEED=1 deploy/deploy_app.sh
```

脚本会：修正目录属主 → 创建 `.venv` 并安装 `requirements.txt` → `npm ci` + 构建前端 → `alembic upgrade head` → 首次导入演示数据 → 重启 API 并轮询 `/health`。后续更新不要带 `RUN_SEED=1`。

迁移只通过 Alembic 执行；不要在生产直接跑 `db/schema.sql`。

## 8. Nginx 与 TLS

```bash
DOMAIN=example.com envsubst '${DOMAIN}' < deploy/nginx/langlab.conf.template \
  | sudo tee /etc/nginx/sites-available/langlab.conf >/dev/null
sudo ln -sf /etc/nginx/sites-available/langlab.conf /etc/nginx/sites-enabled/langlab.conf
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx

DOMAIN=example.com EMAIL=ops@example.com sudo -E deploy/certbot.sh
```

`certbot --nginx` 申请证书并把 80 端口重定向到 HTTPS。DNS 未生效或 80 端口不可达时 certbot 会失败；先修网络再重试。

## 8.1 仅 IP 内测（无域名、无 HTTPS）

没有域名时可以直接用公网 IP 内测，只监听 80：

```bash
# /etc/langlab/langlab.env
APP_BASE_URL=http://<公网IP>
COOKIE_SECURE=false          # HTTP 下 Secure cookie 不会被浏览器回传

DOMAIN=<公网IP> envsubst '${DOMAIN}' < deploy/nginx/langlab.conf.template \
  | sudo tee /etc/nginx/sites-available/langlab.conf >/dev/null
sudo ln -sf /etc/nginx/sites-available/langlab.conf /etc/nginx/sites-enabled/langlab.conf
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
```

不要执行 `certbot.sh`：Let's Encrypt 需要域名解析到本机。此模式下的限制：

- 浏览器安全上下文 API 不可用。前端已为 UUID 生成提供回退，但口语录音用的 `navigator.mediaDevices.getUserMedia` 必须等 HTTPS。
- 登录邮件仍是 `console` 适配器，登录链接写入 `/opt/langlab/logs/magic_links.log`。
- 等域名就绪后，改回 `APP_BASE_URL=https://<域名>`、`COOKIE_SECURE=true`，再按第 8 节申请证书。

## 9. 验收

```bash
curl -fsS https://example.com/health
curl -fsS -o /dev/null -w '%{http_code}\n' https://example.com/workbench
curl -fsS -o /dev/null -w '%{http_code}\n' https://example.com/login
```

预期：`/health` 返回 `status=ok`、`tables=114`、`views=12`、`schemas=9`；`/workbench` 与 `/login` 均为 200。浏览器再走一遍登录、听力页与 `/workbench` 的循环/选择交互。

## 10. 备份

```bash
sudo systemctl enable --now langlab-backup.timer
sudo systemctl start langlab-backup.service
systemctl list-timers langlab-backup.timer
ls -lh /opt/langlab/.backups
```

每日 03:15（±15 分钟）全库 `pg_dump`，保留 7 天，日志 `logs/backup.log`。恢复演练与限制见 `docs/operations/backup-restore.md`；未演练的备份不算备份。

## 11. 更新与回滚

```bash
cd /opt/langlab
sudo git pull --ff-only
sudo deploy/deploy_app.sh
```

如果目标目录是用 rsync 同步的（没有 `.git`），在开发机重跑第 2 节的 rsync 命令覆盖文件，再到服务器执行 `sudo deploy/deploy_app.sh`。覆盖前用 `rsync --dry-run` 或目录副本确认不会丢掉服务器侧改动。

有 schema 变更时先手动备份：

```bash
sudo systemctl start langlab-backup.service
```

回滚应用：`git checkout <上一个提交>` 后重新执行 `deploy/deploy_app.sh`。数据库回滚需单独授权：先备份，再 `alembic downgrade <revision>`，不要直接改 `alembic_version`。

## 12. 常见问题

| 现象 | 排查 |
| --- | --- |
| API 起不来 | `systemctl status langlab-api`、`journalctl -u langlab-api`、`/opt/langlab/logs/api.log` |
| `/health` 503 | `pg_isready`、`psql "$DATABASE_URL" -c 'select 1'`、扩展与 Alembic head |
| 页面 404/空白 | `ls web/dist/index.html`；确认 Nginx root 与 `npm run build` 成功 |
| 媒体 404 | `web/public/media/` 是否在构建前同步；`/media/...` 由 Nginx 直接提供 |
| 登录链接无效 | `APP_BASE_URL` 必须是外部 HTTPS 域名；检查 `logs/magic_links.log` 或 SMTP |
| certbot 失败 | DNS 是否指向本机、80 端口是否放行、`nginx -t` 是否通过 |

## 13. 安全边界

- API 只绑定回环地址；公网只暴露 Nginx 的 80/443。
- 环境文件与备份目录不入 Git；`langlab` 用户无登录 shell。
- 首次上线后尽快把 `EMAIL_ADAPTER` 切到 SMTP/Resend，并替换所有 `CHANGE_ME`。
- 当前为单机部署：无 WAL 归档、无异地主备、无集中监控；这些是后续生产化事项。
