#!/usr/bin/env bash
# Scripted run of PLAN.md demo steps 1-6. Usage: scripts/demo.sh   (step 6 needs docker; skipped if absent)
cd "$(dirname "$0")/.." || exit 1
UV=$(command -v uv || echo /Library/Frameworks/Python.framework/Versions/3.10/bin/uv)
# Routing needs the planner: PLANNER=laya (default, Laya on :9931) or PLANNER=openai. Steps 7-8 (graph, external agent) are manual, see README.
export UI_PORT=8000 BACKOFF_BASE=0.5 MAX_RETRIES=3
URL=http://127.0.0.1:$UI_PORT
PY=$("$UV" run python -c "import sys;print(sys.executable)")  # run python directly so kill -9 hits the server itself
WORK=$(mktemp -d); LOG=$WORK/server.log; PID=
banner() { printf '\n==== %s ====\n' "$*"; }
start() { A2A_DB=$WORK/$1.db "$PY" -m src.main >>"$LOG" 2>&1 & PID=$!
  for _ in $(seq 60); do curl -sf $URL/agents >/dev/null && return; sleep 0.5; done; echo "server failed"; cat "$LOG"; exit 1; }
stop() { [ -n "$PID" ] && kill "$PID" 2>/dev/null; wait "$PID" 2>/dev/null; PID=; }
cleanup() { stop; [ -n "$COMPOSE" ] && docker compose down >/dev/null 2>&1; rm -rf "$WORK"; }
trap cleanup EXIT
# ask "<text>": POST /messages, wait for the result, print it
send() { curl -s -X POST $URL/messages -H 'content-type: application/json' -d "{\"text\":\"$1\"}" | python3 -c 'import sys,json;print(json.load(sys.stdin)["message_id"])'; }
wait_result() { for _ in $(seq ${2:-60}); do r=$(curl -s $URL/results/$1)
    echo "$r" | grep -q '"done":true' && { echo "$r"; return 0; }; sleep 0.5; done; echo "NO RESULT for $1"; return 1; }
ask() { echo "\$ ask: $1"; wait_result "$(send "$1")"; }
agents() { curl -s $URL/agents | python3 -c 'import sys,json
for a in json.load(sys.stdin): print(" agent",a["id"][:8],a["spec"]["skills"],"port",a["port"],a["status"])'; }
dead() { curl -s $URL/dead; echo; }
run_step5() { # $1 = db name
  ask "enqueue seed item" >/dev/null
  IDS=(); for i in $(seq 8); do IDS+=("$(send "enqueue item $i")"); done
  echo "published 8 messages, now kill -9 the server"; kill -9 "$PID"; wait "$PID" 2>/dev/null
  echo "server killed. restarting"; start "$1"; agents
  ok=0; for id in "${IDS[@]}"; do wait_result "$id" 120 >/dev/null && ok=$((ok+1)); done
  echo "messages completed after restart: $ok/8"
  ask "drain the queue"; [ $ok = 8 ] && echo "STEP PASS" || echo "STEP FAIL"; }

banner "STEP 1: 'price of milk' (no agent exists, factory spawns one)"
start sqlite; echo "agents before:"; agents
ask "price of milk"; echo "agents after:"; agents
banner "STEP 2: route a call (second agent spawns)"
ask "route call to sales"; agents
banner "STEP 3: add and remove funds"
ask "add 50 to alice"; ask "remove 20 from alice"
banner "STEP 4: error skill: retry, dead letter, replay"
ID=$(send "throw an error retry"); echo "sent $ID (retryable error)"; wait_result "$ID" 10 || true
for _ in $(seq 40); do [ "$(dead)" != "[]" ] && break; sleep 0.5; done
echo "dead letters:"; dead
echo "events for this message (attempts/retries):"; curl -s "$URL/events?once=true" | grep "$ID" | sed 's/^data: //' | cut -c1-220
D=$(dead | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d[0]["id"] if d else "")')
echo "replaying dead message $D"; curl -s -X POST $URL/dead/$D/replay; echo
sleep 6; echo "dead letters after replay (fails again, back in dead because the error is permanent):"; dead
banner "STEP 5: kill -9 mid-queue (sqlite bus), restart, messages complete"
run_step5 sqlite; stop
banner "STEP 6: BUS_BACKEND=redis (docker compose redis), repeat step 5"
if docker info >/dev/null 2>&1; then
  COMPOSE=1; docker compose up -d redis 2>&1 | tail -3
  for _ in $(seq 20); do docker compose exec -T redis redis-cli ping 2>/dev/null | grep -q PONG && break; sleep 1; done
  echo "redis: $(docker compose exec -T redis redis-cli ping)"
  export BUS_BACKEND=redis; start redis
  ask "price of milk"; ask "enqueue seed"; run_step5 redis; stop
else echo "STEP 6 NOT RUN: docker unavailable"; fi
echo; echo "DEMO COMPLETE"
