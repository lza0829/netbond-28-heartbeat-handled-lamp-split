#!/usr/bin/env bash
# 心跳超时夹具公共 harness：起服、调接口、断言。每个脚本独立起一次性后端（临时库），可复跑。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$ROOT/.venv/bin/python"
[ -x "$PY" ] || PY="python3"
PORT="${HB_PORT:-12631}"
BASE="http://127.0.0.1:$PORT/api"
TMPD="$(mktemp -d)"
DB="$TMPD/hb.db"
SRV_PID=""

PASS=0
FAIL=0

hb_start() {
  ( cd "$ROOT/backend" && NETBOND_DB="$DB" "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" >"$TMPD/uv.log" 2>&1 ) &
  SRV_PID=$!
  for _ in $(seq 1 100); do
    if curl -sf "$BASE/健康" >/dev/null 2>&1; then return 0; fi
    sleep 0.1
  done
  echo "!! 后端未就绪"; tail -20 "$TMPD/uv.log" || true; exit 1
}

hb_stop() { [ -n "$SRV_PID" ] && kill "$SRV_PID" 2>/dev/null || true; }
trap hb_stop EXIT

# 若外部已起服务（NETBOND_BASE 指定），则复用而不自起
if [ -n "${NETBOND_BASE:-}" ]; then BASE="$NETBOND_BASE"; SRV_PID=""; else hb_start; fi

req() { # req METHOD PATH [JSON]
  local m="$1" p="$2" d="${3:-}"
  if [ -n "$d" ]; then
    curl -s -X "$m" "$BASE$p" -H 'Content-Type: application/json' -d "$d"
  else
    curl -s -X "$m" "$BASE$p"
  fi
}

J() { jq -r "$1"; }

say()  { printf '%s\n' "$*"; }
ok()   { PASS=$((PASS+1)); say "  ✓ $*"; }
bad()  { FAIL=$((FAIL+1)); say "  ✗ $*"; }

# assert_eq <实际> <期望> <说明>
assert_eq() {
  if [ "$1" == "$2" ]; then ok "$3 （=$2）"; else bad "$3 （期望 $2，实得 $1）"; fi
}
# assert_ne <实际> <非期望> <说明>
assert_ne() {
  if [ "$1" != "$2" ]; then ok "$3 （!= $2）"; else bad "$3 （不应为 $2）"; fi
}
# assert_has <文本> <子串> <说明>
assert_has() {
  case "$1" in *"$2"*) ok "$3 （含 $2）";; *) bad "$3 （应含 $2，实得 $1）";; esac
}

# mk_online_device <名称> <序列> ->  echoes device_id（已入网·灯亮·凭证有效·有心跳）
mk_online_device() {
  local name="$1" serial="$2" did sid
  did=$(req POST /待入网册 "{\"name\":\"$name\",\"serial\":\"$serial\"}" | J .id)
  sid=$(req POST /配网闸/开闸 "{\"device_id\":$did}" | J .id)
  req POST /凭证匣/下发 "{\"device_id\":$did,\"session_id\":$sid}" >/dev/null
  req POST /握手轨/推进一步 "{\"session_id\":$sid,\"ok\":true}" >/dev/null
  req POST /握手轨/推进一步 "{\"session_id\":$sid,\"ok\":true}" >/dev/null
  req POST /握手轨/推进一步 "{\"session_id\":$sid,\"ok\":true}" >/dev/null
  echo "$did"
}

# set_hb <秒> <臂>
set_hb() { req POST /配网规 "{\"hb_sec\":$1,\"hb_timeout_arm\":\"$2\"}" >/dev/null; }

# view <did> <jq-expr>
view() { req GET "/心跳/状态/$1" | J "$2"; }

summary() {
  say ""
  say "断言：$PASS 过 / $FAIL 挂"
  [ "$FAIL" -eq 0 ]
}
