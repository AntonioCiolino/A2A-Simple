#!/usr/bin/env bash
# Scripted real run of Phases 7-10, split into independent sections so one broken part does not block the rest.
#   scripts/real_run_phases_7_10.sh [a|b|c|d|all ...]     default: all
#   a = graph UI + /topology, b = external agent down/queue/drain, c = live Laya routing, d = orchestrator step events
# Each section starts its own core on a fresh DB, has a time limit (SECTION_TIMEOUT, default 180 s), writes
# docs/real-run/<section>.md, and cleans up its own processes. The sections are then assembled into
# docs/real-run-phases-7-10.md. A lock stops two runs at once (they would share ports 8000/9300).
cd "$(dirname "$0")/.." || exit 1
UV=$(command -v uv || echo /Library/Frameworks/Python.framework/Versions/3.10/bin/uv)
export UI_PORT=8000 BACKOFF_BASE=0.5 MAX_RETRIES=3 EXTERNAL_PARK_RETRY=1 BUS_BACKEND=sqlite
STUB_RULES='{"price":"grocery_price","add":"funds","remove":"funds"}'
URL=http://127.0.0.1:$UI_PORT; EXT=http://127.0.0.1:9300
OUT=docs/real-run; DOC=docs/real-run-phases-7-10.md
SECTION_TIMEOUT=${SECTION_TIMEOUT:-180}

# ---------- helpers (used inside one section process) ----------
banner() { printf '\n## %s\n\n' "$*"; }
fence() { echo '```'; cat; echo '```'; }
send() { curl -s -m 5 -X POST $URL/messages -H 'content-type: application/json' -d "{\"text\":\"$1\"}" | python3 -c 'import sys,json;print(json.load(sys.stdin)["message_id"])'; }
wait_result() { for _ in $(seq ${2:-60}); do r=$(curl -s -m 5 $URL/results/$1); echo "$r" | grep -q '"done":true' && { echo "$r"; return 0; }; sleep 0.5; done; echo "NO RESULT for $1"; return 1; }
ask() { echo "\$ ask: $1"; wait_result "$(send "$1")"; }
agents() { curl -s -m 5 $URL/agents | python3 -c 'import sys,json
for a in json.load(sys.stdin): print("agent %-22s kind=%-8s status=%-5s queued=%s skills=%s" % (a["id"],a["kind"],a["status"],a["queued"],a["spec"]["skills"]))'; }
ext_queued() { curl -s -m 5 $URL/agents | python3 -c 'import sys,json;print(sum(a["queued"] for a in json.load(sys.stdin) if a["kind"]=="external"))'; }
dead() { curl -s -m 5 $URL/dead; echo; }
dead_count() { curl -s -m 5 $URL/dead | python3 -c 'import sys,json;print(len(json.load(sys.stdin)))'; }
balance() { "$PY" -c "import sqlite3;r=sqlite3.connect('$A2A_DB').execute(\"select balance from funds where account='alice'\").fetchone();print('alice balance:', r[0] if r else None)"; }
start_core() { "$PY" -m src.main >>"$WORK/server.log" 2>&1 & SPID=$!
  for _ in $(seq 60); do curl -sf -m 2 $URL/agents >/dev/null && return; sleep 0.5; done; echo "FAIL: core did not start"; cat "$WORK/server.log"; exit 1; }
start_ext() { "$PY" -m src.agents.external funds --port 9300 >>"$WORK/ext.log" 2>&1 & EPID=$!
  for _ in $(seq 40); do curl -sf -m 2 $EXT/.well-known/agent-card.json >/dev/null && return; sleep 0.5; done; echo "FAIL: external agent did not start"; cat "$WORK/ext.log"; exit 1; }
port_free() { ! lsof -nP -iTCP:$1 -sTCP:LISTEN >/dev/null 2>&1; }

# ---------- sections ----------
section_a() {
  export PLANNER=stub PLANNER_STUB_RULES=$STUB_RULES
  banner "(a) App, graph UI, /topology (PLANNER=stub)"
  start_core
  echo '```'; for f in "" static/graph.js static/d3.v7.min.js; do
    printf 'GET /%s -> HTTP %s, %s bytes\n' "$f" "$(curl -s -o /dev/null -w '%{http_code}' $URL/$f)" "$(curl -s $URL/$f | wc -c | tr -d ' ')"; done; echo '```'
  echo; echo "index.html script tags (d3 is served locally, no CDN):"; curl -s $URL/ | grep -i '<script' | fence
  echo; echo "/topology before any agent (core nodes only):"; curl -s $URL/topology | python3 -m json.tool --compact | fence
  echo; ask "price of milk" | fence
  echo "/topology after the factory created an agent from that message:"; curl -s $URL/topology | python3 -m json.tool | fence
}
section_d() {
  export PLANNER=stub PLANNER_STUB_RULES=$STUB_RULES
  banner "(d) event.orchestrator.step during a request (PLANNER=stub)"
  start_core
  ID=$(send "what is the price of bread")
  echo "\$ ask: what is the price of bread -> $(wait_result $ID)"; echo
  echo "event.orchestrator.step messages on the bus for message $ID (events row id, node, phase):"
  curl -s "$URL/events?once=true" | grep '^data: ' | sed 's/^data: //' | python3 -c '
import sys,json
mid=sys.argv[1]
for l in sys.stdin:
    e=json.loads(l); b=json.loads(e["body"]) if isinstance(e["body"],str) else e["body"]
    if isinstance(b,dict) and b.get("topic")=="event.orchestrator.step" and b["payload"].get("message_id")==mid:
        print(e["id"], b["payload"]["node"], b["payload"]["phase"])' "$ID" | fence
}
section_b() {
  export PLANNER=stub PLANNER_STUB_RULES=$STUB_RULES
  banner "(b) External agent: down, queue, drain (PLANNER=stub)"
  start_core; start_ext; echo "external funds agent started on :9300 (pid $EPID)"
  echo; echo '$ POST /agents/external'; curl -s -X POST $URL/agents/external -H 'content-type: application/json' -d "{\"url\":\"$EXT\"}"; echo
  echo; ask "add 100 to alice" | fence; balance
  echo; echo "Killing the external agent (kill -9)."; kill -9 $EPID; wait $EPID 2>/dev/null; EPID=
  for _ in $(seq 20); do agents | grep -q 'kind=external status=down' && break; sleep 1; done
  echo "health check marked it:"; agents | fence
  N=4; IDS=(); for i in $(seq $N); do IDS+=("$(send "add 10 to alice")"); done
  for _ in $(seq 30); do [ "$(ext_queued)" = $N ] && break; sleep 1; done
  echo "sent $N messages while it is down; agents:"; agents | fence
  echo "dead letters: $(dead_count) (expected 0)"
  echo; echo "Restarting the external agent."; start_ext
  for _ in $(seq 60); do [ "$(ext_queued)" = 0 ] && break; sleep 1; done
  ok=0; for id in "${IDS[@]}"; do wait_result $id 60 >/dev/null && ok=$((ok+1)); done
  for _ in $(seq 20); do agents | grep -q 'kind=external status=up' && break; sleep 1; done
  echo "results delivered: $ok/$N"; echo "agents after restart (health check marked it up again):"; agents | fence
  echo "expected alice = 100 + $N*10 = $((100+N*10)) (each message applied once):"; balance
  echo "dead letters after drain: $(dead_count) (expected 0)"
}
section_c() {
  banner "(c) Routing with live Laya (PLANNER=laya)"
  health=$(curl -s -m 3 http://127.0.0.1:9931/health)
  if [ -z "$health" ]; then echo "Laya NOT reachable on :9931: section skipped, no live-Laya routing was exercised."; return; fi
  echo "Laya health: $health. Texts are routed only by Laya noul scores (LAYA_THRESHOLD=${LAYA_THRESHOLD:-0.3}); an external funds agent is up."
  export PLANNER=laya; unset PLANNER_STUB_RULES
  start_core; start_ext
  curl -s -X POST $URL/agents/external -H 'content-type: application/json' -d "{\"url\":\"$EXT\"}" >/dev/null
  for t in "price of milk" "how much does a litre of milk cost" "what is the price of bread" "add 10 to alice" \
           "put 5 dollars into alice's account" "route call to sales" "paint the moon"; do
    ID=$(send "$t"); r=$(wait_result $ID 30)
    d=$(curl -s $URL/dead | python3 -c 'import sys,json;m=sys.argv[1];print(" ".join(x["last_error"] for x in json.load(sys.stdin) if x["payload"].get("message_id")==m))' "$ID")
    printf '%-38s -> %s %s\n' "$t" "$(echo "$r" | python3 -c 'import sys,json
try: print(json.loads(json.load(sys.stdin)["body"])["text"])
except Exception: print("no result")')" "${d:+[dead: $d]}"
  done | fence
}

# ---------- one section in its own process, with cleanup ----------
run_section() {  # $1 = section letter; stdout = markdown
  PY=$("$UV" run python -c "import sys;print(sys.executable)")
  WORK=$(mktemp -d); export A2A_DB=$WORK/run.db; SPID=; EPID=
  cleanup() { for p in $EPID $SPID; do kill $p 2>/dev/null; done; wait 2>/dev/null; rm -rf "$WORK"; }
  trap cleanup EXIT; trap 'echo; echo "FAIL: section timed out after ${SECTION_TIMEOUT}s"; exit 124' ALRM; trap 'exit 130' INT TERM
  for p in 8000 9300; do port_free $p || { echo "FAIL: port $p already in use"; exit 1; }; done
  "section_$1"
}
if [ -n "$RR_SECTION" ]; then run_section "$RR_SECTION"; exit $?; fi  # child mode

# ---------- driver ----------
LOCK=/tmp/real_run_phases_7_10.lock
mkdir "$LOCK" 2>/dev/null || { echo "another run is active ($LOCK); remove it if stale"; exit 1; }
trap 'rmdir "$LOCK"' EXIT
mkdir -p "$OUT"
SECTIONS=("$@"); [ ${#SECTIONS[@]} = 0 ] || [ "$1" = all ] && SECTIONS=(a b c d)
for s in "${SECTIONS[@]}"; do
  case $s in a|b|c|d) ;; *) echo "unknown section '$s' (a|b|c|d|all)"; continue;; esac
  start=$(date +%s)
  # perl alarm = per-section timeout (macOS has no `timeout`); the child cleans up its own processes on ALRM
  RR_SECTION=$s perl -e 'alarm shift; exec @ARGV' "$SECTION_TIMEOUT" bash "$0" > "$OUT/$s.md" 2>"$OUT/$s.err"
  rc=$?; [ -s "$OUT/$s.err" ] || rm -f "$OUT/$s.err"
  printf 'section %s: rc=%s in %ss -> %s\n' "$s" "$rc" "$(( $(date +%s) - start ))" "$OUT/$s.md"
  echo "rc=$rc" > "$OUT/$s.rc"
done
{ echo "# Real run, Phases 7-10"; echo
  echo "Generated by \`scripts/real_run_phases_7_10.sh\` on $(date -u +%FT%TZ). Bus: sqlite (Redis is exercised by the pytest suite, not this run)."
  echo "Each section ran on its own fresh DB and core. Rerun one with \`scripts/real_run_phases_7_10.sh b\`."
  for s in a d b c; do [ -f "$OUT/$s.md" ] && { cat "$OUT/$s.md"; echo; echo "_section $s exit: $(cat "$OUT/$s.rc" 2>/dev/null)_"; }; done
} > "$DOC"
echo "assembled $DOC"
