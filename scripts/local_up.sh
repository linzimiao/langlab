#!/usr/bin/env bash
# LangLab local one-command runner: PostgreSQL check, migrations, demo seed
# check, API (:8000) and web (:5173). Binds loopback only.
#
# Usage: scripts/local_up.sh {start|stop|restart|status|logs}
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ -f "$ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi

API_HOST="${API_HOST:-127.0.0.1}"
API_PORT="${API_PORT:-8000}"
WEB_HOST="${WEB_HOST:-127.0.0.1}"
WEB_PORT="${WEB_PORT:-5173}"
DATABASE_URL="${DATABASE_URL:-postgresql:///langlab}"
export DATABASE_URL
export APP_BASE_URL="${APP_BASE_URL:-http://${API_HOST}:${API_PORT}}"

LOG_DIR="$ROOT/logs"
API_LOG="$LOG_DIR/api.log"
WEB_LOG="$LOG_DIR/web.log"
API_PID_FILE="$LOG_DIR/api.pid"
WEB_PID_FILE="$LOG_DIR/web.pid"
APP_URL="http://${WEB_HOST}:${WEB_PORT}"
API_URL="http://${API_HOST}:${API_PORT}"

say() {
  printf '[langlab] %s\n' "$*"
}

die() {
  printf '[langlab] 错误：%s\n' "$*" >&2
  exit 1
}

pid_on_port() {
  local port=$1
  ss -ltnpH "sport = :$port" 2>/dev/null |
    sed -n 's/.*pid=\([0-9]\+\).*/\1/p' |
    sort -u |
    head -n 1
}

is_project_pid() {
  local pid=$1 cwd cmd
  cwd="$(readlink "/proc/$pid/cwd" 2>/dev/null || true)"
  cmd="$(tr '\0' ' ' <"/proc/$pid/cmdline" 2>/dev/null || true)"
  [[ "$cwd" == "$ROOT"* || "$cmd" == *"$ROOT"* ]]
}

find_project_pid() {
  local port=$1 pid
  for pid in $(ss -ltnpH "sport = :$port" 2>/dev/null | sed -n 's/.*pid=\([0-9]\+\).*/\1/p' | sort -u); do
    if is_project_pid "$pid"; then
      printf '%s\n' "$pid"
      return 0
    fi
  done
  return 1
}

service_pid() {
  local pidfile=$1 port=$2 pid
  if [[ -f "$pidfile" ]]; then
    pid="$(cat "$pidfile" 2>/dev/null || true)"
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null && is_project_pid "$pid"; then
      printf '%s\n' "$pid"
      return 0
    fi
    rm -f "$pidfile"
  fi
  find_project_pid "$port"
}

wait_http() {
  local url=$1 name=$2 tries=${3:-60} i
  for ((i = 1; i <= tries; i++)); do
    if curl -fsS --max-time 3 "$url" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  say "$name 在 ${tries}s 内未就绪：$url"
  return 1
}

ensure_database() {
  if ! pg_isready -q -d "$DATABASE_URL" 2>/dev/null; then
    say "PostgreSQL 未响应，尝试启动本机服务…"
    if command -v service >/dev/null 2>&1; then
      service postgresql start >/dev/null 2>&1 || true
    fi
  fi
  pg_isready -q -d "$DATABASE_URL" 2>/dev/null ||
    die "数据库不可达（$DATABASE_URL）。请确认 PostgreSQL 已启动。"

  local db_name maint_url
  db_name="$(
    python3 - "$DATABASE_URL" <<'PY'
import sys
import urllib.parse

raw = sys.argv[1].replace("postgresql+psycopg://", "postgresql://")
url = urllib.parse.urlparse(raw)
print(url.path.lstrip("/") or "langlab")
PY
  )"
  maint_url="$(
    python3 - "$DATABASE_URL" <<'PY'
import sys
import urllib.parse

raw = sys.argv[1].replace("postgresql+psycopg://", "postgresql://")
url = urllib.parse.urlparse(raw)
if url.netloc:
    print(f"{url.scheme}://{url.netloc}/postgres")
else:
    print("postgres")
PY
  )"
  [[ "$db_name" =~ ^[A-Za-z0-9_]+$ ]] || die "无法识别数据库名：$db_name"
  if ! psql -d "$maint_url" -tAc \
    "SELECT 1 FROM pg_database WHERE datname='$db_name'" | grep -q 1; then
    say "创建数据库 $db_name"
    psql -d "$maint_url" -v ON_ERROR_STOP=1 -c "CREATE DATABASE \"$db_name\""
  fi

  say "应用数据库迁移…"
  (cd "$ROOT" && python3 -m alembic upgrade head)

  local seeded
  seeded="$(
    psql "$DATABASE_URL" -Atc "
      SELECT CASE
        WHEN (SELECT count(*) FROM segments) > 0
         AND (SELECT count(*) FROM listening.previews) > 0
         AND (SELECT count(*) FROM reading.documents) > 0
         AND (SELECT count(*) FROM guidance.knowledge_entries) > 0
         AND (SELECT count(*) FROM writing.prompts) > 0
         AND (SELECT count(*) FROM language.registry) > 0
        THEN 1 ELSE 0 END"
  )"
  if [[ "$seeded" != "1" ]]; then
    say "演示数据不完整，执行 make seed（幂等，稍等）…"
    (cd "$ROOT" && make seed)
  fi
}

start_api() {
  local pid other
  if pid="$(service_pid "$API_PID_FILE" "$API_PORT")"; then
    say "后端已在运行（pid $pid）"
    return 0
  fi
  other="$(pid_on_port "$API_PORT" || true)"
  if [[ -n "$other" ]]; then
    die "端口 $API_PORT 被其他进程占用（pid $other），未做处理。"
  fi
  say "启动后端 $API_URL …"
  (
    cd "$ROOT"
    nohup python3 -m uvicorn api.main:app \
      --host "$API_HOST" --port "$API_PORT" >>"$API_LOG" 2>&1 &
    echo $! >"$API_PID_FILE"
  )
  if ! wait_http "$API_URL/health" "后端" 60; then
    tail -n 30 "$API_LOG" >&2 || true
    die "后端启动失败，日志：$API_LOG"
  fi
}

start_web() {
  local pid other
  if pid="$(service_pid "$WEB_PID_FILE" "$WEB_PORT")"; then
    say "前端已在运行（pid $pid）"
    return 0
  fi
  other="$(pid_on_port "$WEB_PORT" || true)"
  if [[ -n "$other" ]]; then
    die "端口 $WEB_PORT 被其他进程占用（pid $other），未做处理。"
  fi
  [[ -x "$ROOT/web/node_modules/.bin/vite" ]] ||
    die "前端依赖未安装，请先运行：make web-setup"
  say "启动前端 $APP_URL …"
  (
    cd "$ROOT/web"
    nohup node node_modules/.bin/vite \
      --host "$WEB_HOST" --port "$WEB_PORT" --strictPort >>"$WEB_LOG" 2>&1 &
    echo $! >"$WEB_PID_FILE"
  )
  if ! wait_http "$APP_URL/" "前端" 60; then
    tail -n 30 "$WEB_LOG" >&2 || true
    die "前端启动失败，日志：$WEB_LOG"
  fi
}

stop_service() {
  local name=$1 pidfile=$2 port=$3 pid
  pid="$(service_pid "$pidfile" "$port" || true)"
  if [[ -z "$pid" ]]; then
    say "$name 未在运行"
    rm -f "$pidfile"
    return 0
  fi
  say "停止 $name（pid $pid）…"
  kill "$pid" 2>/dev/null || true
  for _ in $(seq 1 20); do
    kill -0 "$pid" 2>/dev/null || break
    sleep 0.5
  done
  if kill -0 "$pid" 2>/dev/null; then
    kill -9 "$pid" 2>/dev/null || true
  fi
  rm -f "$pidfile"
}

cmd_start() {
  mkdir -p "$LOG_DIR"
  ensure_database
  start_api
  start_web
  say "启动完成"
  printf '\n  应用入口： %s/#/listening\n' "$APP_URL"
  printf '  登录/账号： %s/login （可选；本地版登录链接写入 logs/magic_links.log）\n' "$API_URL"
  printf '  健康检查： %s/health\n' "$API_URL"
  printf '  日志：     %s   %s\n' "$API_LOG" "$WEB_LOG"
  printf '  停止：     %s/scripts/local_up.sh stop\n\n' "$ROOT"
}

cmd_stop() {
  stop_service "前端" "$WEB_PID_FILE" "$WEB_PORT"
  stop_service "后端" "$API_PID_FILE" "$API_PORT"
}

cmd_status() {
  local pid code
  if pid="$(service_pid "$API_PID_FILE" "$API_PORT")"; then
    code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "$API_URL/health" || true)"
    printf '后端  running  pid=%-7s http=%s  %s/health\n' "$pid" "${code:-000}" "$API_URL"
  else
    printf '后端  stopped  %s/health\n' "$API_URL"
  fi
  if pid="$(service_pid "$WEB_PID_FILE" "$WEB_PORT")"; then
    code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "$APP_URL/" || true)"
    printf '前端  running  pid=%-7s http=%s  %s/\n' "$pid" "${code:-000}" "$APP_URL"
  else
    printf '前端  stopped  %s/\n' "$APP_URL"
  fi
  if pg_isready -q -d "$DATABASE_URL" 2>/dev/null; then
    printf '数据库 ready   %s\n' "$DATABASE_URL"
  else
    printf '数据库 unreachable  %s\n' "$DATABASE_URL"
  fi
}

cmd_logs() {
  mkdir -p "$LOG_DIR"
  printf '===== %s (last 40) =====\n' "$API_LOG"
  tail -n 40 "$API_LOG" 2>/dev/null || true
  printf '\n===== %s (last 40) =====\n' "$WEB_LOG"
  tail -n 40 "$WEB_LOG" 2>/dev/null || true
}

case "${1:-start}" in
  start) cmd_start ;;
  stop) cmd_stop ;;
  restart)
    cmd_stop
    cmd_start
    ;;
  status) cmd_status ;;
  logs) cmd_logs ;;
  *)
    printf '用法：%s {start|stop|restart|status|logs}\n' "$0" >&2
    exit 2
    ;;
esac
