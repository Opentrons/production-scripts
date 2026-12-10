#!/usr/bin/env bash
# Smoke test for the AI-ABR staging host. Runs inside the container (make staging-test).
#
#   STAGING_ROBOT_IP=10.x.x.x make staging-test
#   STAGING_ROBOT_IP="10.x.x.x 10.y.y.y" make staging-up   # boot + ask about each robot
#
# Everything goes through nginx at /ai-abr/, the same way a browser reaches production.
set -uo pipefail

REMOTE_ROOT="${STAGING_REMOTE_ROOT:-/opt/production-platform}"
AI_ABR_ROOT="$REMOTE_ROOT/apps/ai-abr"
STATE_DIR="${AI_ABR_STATE_DIR:-/var/lib/production-platform/ai-abr}"
BASE="http://127.0.0.1:${STAGING_HTTP_PORT:-8080}/ai-abr"
# One IP, or several separated by spaces/commas (STAGING_ROBOT_IPS is an alias).
ROBOT_IPS_RAW="${STAGING_ROBOT_IP:-${STAGING_ROBOT_IPS:-}}"
CHAT_TIMEOUT="${STAGING_CHAT_TIMEOUT:-180}"
JAR="$(mktemp)"
TMP="$(mktemp -d)"
trap 'rm -rf "$JAR" "$TMP"' EXIT

failures=0
pass() { printf 'PASS  %s\n' "$1"; }
fail() { printf 'FAIL  %s\n' "$1"; failures=$((failures + 1)); }
skip() { printf 'SKIP  %s\n' "$1"; }
warn() { printf 'WARN  %s\n' "$1"; }
check() { # check "name" command...
    local name="$1"
    shift
    if "$@" >/dev/null 2>&1; then pass "$name"; else fail "$name"; fi
}
refuses() { # refuses "name" command...  (the command must fail)
    local name="$1"
    shift
    if "$@" >/dev/null 2>&1; then fail "$name"; else pass "$name"; fi
}
api() { curl --silent --show-error --max-time 30 -b "$JAR" -c "$JAR" -H 'Content-Type: application/json' "$@"; }

# Streams a chat turn to $TMP/chat.sse and returns the HTTP status.
chat() { # chat "prompt" [robot]
    local prompt="$1" robot="${2:-}"
    local body
    body="$(jq -cn --arg id "staging-$(date +%s%N)" --arg text "$prompt" --arg robot "$robot" '
        {id: $id, messages: [{id: "m1", role: "user", parts: [{type: "text", text: $text}]}]}
        + (if $robot == "" then {} else {robot: $robot} end)')"
    api --no-buffer --max-time "$CHAT_TIMEOUT" -o "$TMP/chat.sse" -w '%{http_code}' -X POST "$BASE/api/chat" -d "$body"
}
sse_has() { grep -q "$1" "$TMP/chat.sse"; }

# Reachability, fleet add, live status, and an agent question that must use tools.
check_robot() { # check_robot <ip>
    local ip="$1" robot added code
    echo "-- Robot $ip --"
    check "$ip HTTP API :31950/health" curl -fsS --max-time 10 -H 'Opentrons-Version: *' "http://$ip:31950/health"
    check "$ip ODD CDP :9223/json/version" curl -fsS --max-time 10 "http://$ip:9223/json/version"
    code="$(api -o "$TMP/fleet.json" -w '%{http_code}' -X POST "$BASE/api/fleet" -d "{\"ip\":\"$ip\"}")"
    robot="$(jq -r '.robot // empty' "$TMP/fleet.json" 2>/dev/null)"
    added="$(jq -r '.added // false' "$TMP/fleet.json" 2>/dev/null)"
    if [ "$code" = "200" ] && [ -n "$robot" ]; then
        pass "POST /api/fleet found robot '$robot' at $ip"
        check "GET /api/fleet/$robot/live" api -f "$BASE/api/fleet/$robot/live"
        code="$(chat "What is the current status of $robot? Use your tools to check it live, then answer in one sentence." "$robot")"
        if [ "$code" != "200" ]; then
            fail "robot chat for $robot returned HTTP $code"
        elif sse_has '"type":"error"'; then
            fail "robot chat for $robot reported an error: $(grep -o '"errorText":"[^"]*"' "$TMP/chat.sse" | head -1)"
        elif sse_has '"type":"tool-output-available"'; then
            pass "chat used tools against $robot ($ip)"
        else
            fail "robot chat for $robot answered without calling a tool"
        fi
        if [ "$added" = "true" ]; then
            api -o /dev/null -X DELETE "$BASE/api/fleet/$robot" || true
            echo "      removed $robot from the staging fleet (added by this run)"
        fi
    else
        fail "POST /api/fleet for $ip returned HTTP $code: $(head -c 300 "$TMP/fleet.json")"
    fi
}

echo "== Front door (nginx /ai-abr/) =="
check "GET /ai-abr/api/health through nginx" curl -fsS --max-time 10 "$BASE/api/health"
redirect="$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' "http://127.0.0.1:${STAGING_HTTP_PORT:-8080}/ai-abr")"
case "$redirect" in
    "301 "*/ai-abr/ | "301 /ai-abr/") pass "/ai-abr redirects to /ai-abr/" ;;
    *) fail "/ai-abr redirect ($redirect)" ;;
esac
curl -fsS --max-time 10 "$BASE/" -o "$TMP/index.html"
grep -q '/ai-abr/' "$TMP/index.html" && pass "index.html is built with base path /ai-abr/" || fail "index.html lacks /ai-abr/ asset paths"
asset="$(grep -oE '/ai-abr/assets/[^"]+\.js' "$TMP/index.html" | head -1)"
if [ -n "$asset" ]; then
    check "built asset is served ($asset)" curl -fsS --max-time 10 "http://127.0.0.1:${STAGING_HTTP_PORT:-8080}$asset"
else
    fail "no /ai-abr/assets/*.js referenced by index.html"
fi

echo "== Service environment (same as the systemd unit) =="
pid="$(pgrep -f 'uvicorn abr_orchestrator.api:app' | head -1)"
if [ -n "$pid" ]; then
    env_dump="$(tr '\0' '\n' < "/proc/$pid/environ")"
    for expected in ABR_SANDBOX_USER=abr-sandbox ABR_EMBED_RUNNER=1 "ABR_STATE_DIR=$STATE_DIR" "ABR_REPO=$AI_ABR_ROOT"; do
        printf '%s\n' "$env_dump" | grep -qx "$expected" && pass "service env has $expected" || fail "service env missing $expected"
    done
else
    fail "uvicorn is not running"
fi

echo "== Sandbox isolation (abr-sandbox) =="
check "abr-sandbox user exists" id -u abr-sandbox
check "sudoers drop-in is valid" visudo -cf /etc/sudoers.d/abr-sandbox
check "sandbox user can write scratch" sudo -u abr-sandbox sh -c "touch '$STATE_DIR/scratch/.smoke' && rm '$STATE_DIR/scratch/.smoke'"
refuses "sandbox user cannot list the state dir" sudo -u abr-sandbox ls "$STATE_DIR"
refuses "sandbox user cannot read .env" sudo -u abr-sandbox cat "$AI_ABR_ROOT/.env"
for db in "$STATE_DIR"/*.db; do
    [ -e "$db" ] || continue
    refuses "sandbox user cannot read $(basename "$db")" sudo -u abr-sandbox cat "$db"
done
if (cd "$AI_ABR_ROOT" && ABR_SANDBOX_USER=abr-sandbox ABR_STATE_DIR="$STATE_DIR" PYTHONPATH="$AI_ABR_ROOT" \
    .venv/bin/python tests/test_sandbox.py >"$TMP/test_sandbox.out" 2>&1); then
    pass "tests/test_sandbox.py"
else
    fail "tests/test_sandbox.py"
    sed 's/^/      /' "$TMP/test_sandbox.out" | tail -20
fi

echo "== Account =="
username="staging-$(date +%s)"
code="$(api -o "$TMP/register.json" -w '%{http_code}' -X POST "$BASE/api/users" -d "{\"username\":\"$username\",\"password\":\"staging-pass-$RANDOM$RANDOM\"}")"
[ "$code" = "200" ] && pass "register $username" || fail "register returned HTTP $code"
check "GET /api/me with session cookie" api -f "$BASE/api/me"

echo "== Chatbot =="
code="$(chat 'Reply with the single word: pong')"
if [ "$code" = "503" ]; then
    fail "chat: model is not configured. Set OPENAI_API_KEY in apps/ai-abr/.env, then make staging-up"
elif [ "$code" != "200" ]; then
    fail "chat returned HTTP $code ($(head -c 300 "$TMP/chat.sse"))"
else
    if sse_has '"type":"error"'; then
        fail "chat stream reported an error: $(grep -o '"errorText":"[^"]*"' "$TMP/chat.sse" | head -1)"
    elif sse_has '"type":"text-delta"' && sse_has '\[DONE\]'; then
        pass "chat turn streamed a model reply (sandbox created for the turn)"
    else
        fail "chat stream had no model text"
    fi
fi
code="$(chat 'Run `whoami` in your shell tool and tell me exactly what it printed.')"
if [ "$code" = "200" ] && sse_has 'abr-sandbox'; then
    pass "agent shell runs as abr-sandbox"
else
    warn "could not confirm the agent shell user from the model reply (model-dependent; sandbox checks above are authoritative)"
fi

echo "== Robot =="
# Split on commas and/or whitespace so both "a,b" and "a b" work.
ROBOT_IPS="$(printf '%s' "$ROBOT_IPS_RAW" | tr ',;' ' ' | xargs)"
if [ -z "$ROBOT_IPS" ]; then
    skip "set STAGING_ROBOT_IP to check robot reachability, fleet add, live status and chat tools"
else
    for ip in $ROBOT_IPS; do
        check_robot "$ip"
    done
fi

echo
if [ "$failures" -eq 0 ]; then
    echo "Staging smoke test passed."
else
    echo "Staging smoke test: $failures check(s) failed."
fi
exit $((failures > 0))
