#!/usr/bin/env bash
# Pre-merge gate for LangLab.
#
# Runs the merge checklist on a clean feature branch. Evidence is written only
# when every gate passes. Full logs stay in logs/pre-merge/ (gitignored); the
# committed evidence is docs/audit/merges/<date>-<branch>.md.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

REVIEWER="self-review only (no second executor)"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --reviewer)
      [[ $# -ge 2 ]] || { echo "--reviewer needs a value" >&2; exit 2; }
      REVIEWER="$2"
      shift 2
      ;;
    -h|--help)
      echo "usage: scripts/pre_merge_check.sh [--reviewer NAME]"
      exit 0
      ;;
    *)
      echo "unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

BRANCH="$(git branch --show-current)"
if [[ -z "$BRANCH" ]]; then
  echo "detached HEAD; switch to a feature branch first" >&2
  exit 2
fi
if [[ "$BRANCH" == "master" || "$BRANCH" == "main" ]]; then
  echo "run the gate on a feature branch, not $BRANCH" >&2
  exit 2
fi
if [[ -n "$(git status --porcelain)" ]]; then
  echo "working tree is not clean; commit or stash changes before running the gate" >&2
  git status --short >&2
  exit 2
fi

DATE="$(date -u +%F)"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
SLUG="${BRANCH//\//-}"
LOG_DIR="logs/pre-merge/${STAMP}-${SLUG}"
EVIDENCE="docs/audit/merges/${DATE}-${SLUG}.md"
mkdir -p "$LOG_DIR" "$(dirname "$EVIDENCE")"

COMMIT="$(git rev-parse HEAD)"
SHORT="$(git rev-parse --short HEAD)"
BASE="$(git merge-base HEAD master 2>/dev/null || true)"
SUBJECT="$(git log -1 --pretty=%s)"
DIFFSTAT="$(git diff --stat "${BASE:-HEAD}"...HEAD 2>/dev/null | tail -n 1 || true)"

STEP_NAMES=()
STEP_CMDS=()
STEP_RCS=()
STEP_LOGS=()

run_step() {
  local name="$1"
  shift
  local log="$LOG_DIR/${name}.log"
  printf '\n==> %s: %s\n' "$name" "$*"
  set +e
  "$@" >"$log" 2>&1
  local rc=$?
  set -e
  tail -n 8 "$log" | sed 's/^/    /'
  STEP_NAMES+=("$name")
  STEP_CMDS+=("$*")
  STEP_RCS+=("$rc")
  STEP_LOGS+=("$log")
  if (( rc != 0 )); then
    printf '\nFAILED: %s (exit %s)\nlog: %s\n' "$name" "$rc" "$log" >&2
    return 1
  fi
}

STEPS=(
  "verify|make verify"
  "lint|make lint"
  "test|make test"
  "web-test|make web-test"
  "mutation|make mutation"
  "health|make health"
  "secrets|make secrets"
  "build|make web-build"
)

FAILED_STEP=""
for spec in "${STEPS[@]}"; do
  name="${spec%%|*}"
  command="${spec#*|}"
  read -r -a argv <<<"$command"
  if ! run_step "$name" "${argv[@]}"; then
    FAILED_STEP="$name"
    break
  fi
done

if [[ -n "$FAILED_STEP" ]]; then
  printf '\nPRE-MERGE FAILED: %s\n' "$FAILED_STEP" >&2
  printf 'No evidence written. Logs: %s\n' "$LOG_DIR" >&2
  exit 1
fi

SUMMARY="$(python3 - <<'PY'
import json
from pathlib import Path

health = json.loads(Path("docs/health/health-snapshot.json").read_text(encoding="utf-8"))
mutation = json.loads(Path("docs/health/mutation.json").read_text(encoding="utf-8"))
coverage = json.loads(Path("docs/health/coverage.json").read_text(encoding="utf-8"))
gate = health["gate"]
tests = health["evidence"]["tests"]
confidence = health["confidence"]
findings = health["findings"]["counts_by_status"]
print(
    "|".join(
        [
            str(gate["status"]),
            f"{gate['passed']}/{gate['total']}",
            str(confidence["score"]),
            str(confidence.get("level", "")),
            str(confidence.get("raw", "")),
            str(tests.get("total", "")),
            str(tests.get("failures", "")),
            f"{coverage['totals']['percent_covered']:.1f}",
            str(mutation.get("score", "")),
            str(mutation.get("killed", "")),
            str(mutation.get("survived", "")),
            str(mutation.get("status", "")),
            str(findings.get("fixed", "")),
            str(findings.get("blocked", "")),
            str(findings.get("planned", "")),
            str(health.get("production_evidence", {}).get("status", "")),
        ]
    )
)
PY
)"
IFS='|' read -r GATE_STATUS GATE_COUNT CONF_SCORE CONF_LEVEL CONF_RAW TEST_TOTAL TEST_FAIL COVERAGE MUT_SCORE MUT_KILLED MUT_SURVIVED MUT_STATUS FIXED BLOCKED PLANNED PROD_STATUS <<<"$SUMMARY"
DIRTY="$(git status --porcelain)"

{
  echo "# Pre-merge evidence — ${BRANCH}"
  echo
  echo "- 执行时间（UTC）：${STAMP}"
  echo "- 分支：\`${BRANCH}\`"
  echo "- HEAD：\`${COMMIT}\` (${SHORT}) — ${SUBJECT}"
  echo "- merge-base：\`${BASE:-n/a}\`"
  echo "- 范围：${DIFFSTAT:-n/a}"
  echo "- 复核：${REVIEWER}"
  echo
  echo "## Gate 结果"
  echo
  echo "| 步骤 | 命令 | 退出码 |"
  echo "| --- | --- | ---: |"
  for i in "${!STEP_NAMES[@]}"; do
    echo "| ${STEP_NAMES[$i]} | \`${STEP_CMDS[$i]}\` | ${STEP_RCS[$i]} |"
  done
  echo
  echo "**结论：PASS — allowed to merge（8/8 门禁通过）。**"
  echo
  echo "## 关键数字"
  echo
  echo "- Health Gate：${GATE_STATUS} ${GATE_COUNT}"
  echo "- Confidence：${CONF_SCORE}/100 ${CONF_LEVEL}（raw ${CONF_RAW}）"
  echo "- Production Evidence：${PROD_STATUS}"
  echo "- Tests：${TEST_TOTAL} passed / ${TEST_FAIL} failed"
  echo "- Coverage：${COVERAGE}%"
  echo "- Mutation：${MUT_SCORE}%（${MUT_KILLED} killed / ${MUT_SURVIVED} survived；status ${MUT_STATUS}）"
  echo "- Findings：${FIXED} fixed / ${BLOCKED} blocked / ${PLANNED} planned"
  echo
  echo "## 日志摘要"
  for i in "${!STEP_NAMES[@]}"; do
    echo
    echo "### ${STEP_NAMES[$i]}"
    echo
    echo '```text'
    tail -n 4 "${STEP_LOGS[$i]}" || true
    echo '```'
  done
  echo
  echo "## 门禁后的工作树"
  echo
  echo '```text'
  echo "${DIRTY:-clean}"
  echo '```'
  echo
  echo "> 允许的变更：\`docs/health/\` 生成物与本次证据文件；提交前更新 MANIFEST。"
  echo
  echo "## 证据文件"
  echo
  echo "- \`docs/health/health-snapshot.json\` / \`.md\`"
  echo "- \`docs/health/pytest.xml\`"
  echo "- \`docs/health/coverage.json\`"
  echo "- \`docs/health/mutation.json\`"
  echo "- 完整命令日志：\`${LOG_DIR}\`（gitignored）"
} >"$EVIDENCE"

printf '\nPRE-MERGE PASS: 8/8 gates\n'
printf 'Evidence: %s\n' "$EVIDENCE"
printf 'Logs: %s\n' "$LOG_DIR"
printf 'Next: register/update MANIFEST for evidence + docs/health changes, commit them, then merge with --no-ff.\n'
