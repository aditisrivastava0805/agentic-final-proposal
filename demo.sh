#!/usr/bin/env bash
# End-to-end demo: split the sushi dinner, crash the runner in window C,
# resume, and show the service recorded each payment request exactly once.
# Then repeat against a service with dedup disabled to show the duplicate.
#
# Usage: ./demo.sh [--keep] [--port N]
#   --keep     keep the work folder (databases, logs) and print its path
#   --port N   port for the service (default 8765, or $DEMO_PORT). Both rounds
#              use it, so one browser tab on the inbox works for the whole demo.
#              If it is busy, a free port is used instead and printed.
#
# See DEMO.md for what each step shows and why.

set -u

ROOT="$(cd "$(dirname "$0")" && pwd)"
FIXTURE="$ROOT/tests/fixtures/sushi_dinner.json"
CRASH_STEP=3

KEEP=0
PORT="${DEMO_PORT:-8765}"
while [ $# -gt 0 ]; do
    case "$1" in
        --keep) KEEP=1 ;;
        --port)
            [ $# -ge 2 ] || { echo "usage: $0 [--keep] [--port N]" >&2; exit 2; }
            PORT="$2"; shift ;;
        *) echo "usage: $0 [--keep] [--port N]" >&2; exit 2 ;;
    esac
    shift
done
case "$PORT" in
    ''|*[!0-9]*) echo "port must be a number, got: $PORT" >&2; exit 2 ;;
esac

if [ -x "$ROOT/.venv/bin/python" ]; then
    PY="$ROOT/.venv/bin/python"
else
    PY="python3"
fi

WORK="$(mktemp -d)"
SERVICE_PID=""

stop_service() {
    if [ -n "$SERVICE_PID" ]; then
        kill "$SERVICE_PID" 2>/dev/null
        wait "$SERVICE_PID" 2>/dev/null
        SERVICE_PID=""
    fi
}

cleanup() {
    stop_service
    if [ "$KEEP" = 1 ]; then
        echo
        echo "work folder kept: $WORK"
    else
        rm -rf "$WORK"
    fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM

pause() {
    echo
    read -r -p "--- press Enter: $1 " _ || true
    echo
}

fail() {
    echo "DEMO FAILED: $1" >&2
    exit 1
}

# The fixture wraps the event in {"description", "input", "expected"}; the
# runner rejects unknown keys, so hand it just the "input" part.
"$PY" - "$FIXTURE" "$WORK/event.json" <<'EOF' || fail "could not extract the event"
import json, sys
with open(sys.argv[1]) as f:
    event = json.load(f)["input"]
with open(sys.argv[2], "w") as f:
    json.dump(event, f, indent=2)
EOF

# pick_port WANTED: print WANTED if it can be bound now, else a free port.
pick_port() {
    "$PY" -c 'import socket, sys
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # same as the service
try:
    s.bind(("127.0.0.1", int(sys.argv[1])))
except OSError:
    s.close(); s = socket.socket(); s.bind(("127.0.0.1", 0))
print(s.getsockname()[1]); s.close()' "$1"
}

# start_service DIR [--no-dedup]
start_service() {
    local dir="$1"; shift
    local port
    port="$(pick_port "$PORT")"
    if [ "$port" != "$PORT" ]; then
        echo "  port $PORT is busy; using $port instead"
    fi
    URL="http://127.0.0.1:$port"
    "$PY" "$ROOT/service.py" --db "$dir/service.db" --port "$port" "$@" \
        > "$dir/service.log" 2>&1 < /dev/null &
    SERVICE_PID=$!
    local i
    for i in $(seq 1 50); do
        if grep -q "service listening" "$dir/service.log" 2>/dev/null; then
            sed 's/^/  [service] /' "$dir/service.log"
            return 0
        fi
        kill -0 "$SERVICE_PID" 2>/dev/null || break
        sleep 0.1
    done
    cat "$dir/service.log" >&2
    fail "service did not start"
}

# run_runner DIR  (extra env vars go before the call)
run_runner() {
    "$PY" "$ROOT/runner.py" --db "$1/runner.db" --event "$WORK/event.json" \
        --service-url "$URL" 2>&1 | sed 's/^/  [runner]  /'
    return "${PIPESTATUS[0]}"
}

# check_count DIR EXPECTED: print the service's count; stop if it is not EXPECTED
check_count() {
    local n
    n="$("$PY" -c 'import sqlite3, sys
conn = sqlite3.connect(sys.argv[1])
print(conn.execute("SELECT COUNT(*) FROM payment_requests").fetchone()[0])' "$1/service.db")"
    echo "  service payment_requests count: $n"
    [ "$n" = "$2" ] || fail "expected $2 payment requests, found $n"
}

print_steps() {
    "$PY" - "$1/runner.db" <<'EOF'
import sqlite3, sys
conn = sqlite3.connect(sys.argv[1])
print("  runner steps table:")
rows = conn.execute(
    "SELECT position, payer, payee, amount_cents, status, token FROM steps ORDER BY position"
)
for pos, payer, payee, cents, status, token in rows:
    print(f"    payment {pos}: {payer:>6} -> {payee:<5} ${cents / 100:>6.2f}"
          f"  {status:<11}  token={token or '-'}")
EOF
}

print_requests() {
    "$PY" - "$1/service.db" <<'EOF'
import sqlite3, sys
from collections import Counter
conn = sqlite3.connect(sys.argv[1])
rows = conn.execute(
    "SELECT id, payer, payee, amount_cents, idempotency_key FROM payment_requests ORDER BY id"
).fetchall()
keys = Counter(key for _, _, _, _, key in rows)  # same rule as the inbox page
print("  requests recorded by the service:")
for rid, payer, payee, cents, key in rows:
    mark = "   <-- DUPLICATE" if keys[key] > 1 else ""
    print(f"    #{rid}  {payer:>6} -> {payee:<5} ${cents / 100:>6.2f}  key={key}{mark}")
EOF
}

print_replays() {
    if grep -q "REPLAY" "$1/service.log"; then
        echo "  service log:"
        grep "REPLAY" "$1/service.log" | sed 's/^/    /'
    else
        echo "  service log: no REPLAY lines (the service never returned a saved response)"
    fi
}

# round LABEL FINAL_COUNT [--no-dedup]
round() {
    local label="$1" final="$2"; shift 2
    local dir="$WORK/$label"
    mkdir -p "$dir"
    local code

    echo
    echo "=================================================================="
    echo " ROUND: $label"
    echo "=================================================================="

    pause "1. start the service ($label) with a fresh database"
    start_service "$dir" "$@"
    echo
    echo "  inbox: $URL/inbox"
    echo "         (open it beside the terminal; it refreshes itself every 2 seconds)"

    pause "2. run the runner, crashing on payment $CRASH_STEP after the service applied it"
    CRASH_AT=after_effect CRASH_ON_STEP=$CRASH_STEP run_runner "$dir"
    code=$?
    echo "  runner exit code: $code (7 = killed by the crash injector)"
    [ "$code" = 7 ] || fail "expected exit code 7, got $code"
    echo
    print_steps "$dir"

    pause "3. how many payment requests does the service have?"
    check_count "$dir" "$CRASH_STEP"

    pause "4. resume the runner, no crash variables"
    run_runner "$dir"
    code=$?
    echo "  runner exit code: $code"
    [ "$code" = 0 ] || fail "expected exit code 0, got $code"

    pause "5. count again, and each person's request"
    check_count "$dir" "$final"
    print_requests "$dir"
    print_replays "$dir"

    stop_service
    echo
    echo "  service stopped"
}

echo "Event: tests/fixtures/sushi_dinner.json (7 people, one receipt paid by Alex)"
echo "Work folder: $WORK"

round "dedup-on" 6
pause "now the same thing against a service with deduplication DISABLED"
echo "  Round 2 starts a new service with a new, empty database on the same port."
echo "  If the inbox tab shows an error while the service is down, reload it once"
echo "  round 2's service is up; it should then say Dedup: OFF."
round "no-dedup" 7 --no-dedup

echo
echo "=================================================================="
echo " Same crash, same retry with the same token:"
echo "   dedup on:  6 requests, one per payment (the retry got a REPLAY)"
echo "   no-dedup:  7 requests, payment $CRASH_STEP was sent twice"
echo " Exactly-once = at-least-once retries by the runner"
echo "              + deduplication by the service."
echo "=================================================================="
