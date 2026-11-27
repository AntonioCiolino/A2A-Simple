# Phases 7-10 open points (resolved by evidence)

## 1. Laya server
- Binary: `/Volumes/FastDisk/AI/laya/llama.cpp/build/bin/llama-server` (llama.cpp fork, has `/v1/systemone`; source `tools/server/server-decision.cpp`). No scripts dir; flags recovered from `server.log` (4 slots, 8192 ctx per slot, 127.0.0.1:9931).
- Start command (started in background by this step, log `/tmp/laya-server.log`):
  `cd /Volumes/FastDisk/AI/laya && nohup llama.cpp/build/bin/llama-server -m models/Laya-Q8_0.gguf --host 127.0.0.1 --port 9931 -c 32768 -np 4 > /tmp/laya-server.log 2>&1 &`
- Result: started in about 10 s, `POST /v1/systemone` answered. Wire format (from gate.py):
  request `{"state": str, "questions": {name: {"type": "noul", "instructions": str}}}`
  response `{"model":..., "answers": {name: {"type":"noul","noul": float 0..1}}, "usage":{...}}`
  Probe: state "User: what is the price of milk?", question "asks for grocery prices?" -> 0.735; "asks to place a phone call?" -> 0.027.
- A model that is a "decision model" rejects plain text generation; only /v1/systemone works.

## 2. Redis
- `a2a-reboot-redis` (redis:7-alpine, appendonly yes, appendfsync always) owns host port 6379 and was left running (verified with `docker ps`). Tests reach it through the default `REDIS_URL=redis://localhost:6379` (redis tests ran, not skipped).
- Decision: do not stop it. `docker-compose.yml` host port is now `${REDIS_PORT:-6379}`; if 6379 is busy use `REDIS_PORT=6380 docker compose up -d redis` and `REDIS_URL=redis://localhost:6380`. README documents this.
- The test `REDIS_RESTART_CMD` test (compose restart) stays skipped unless set; for this container use `REDIS_RESTART_CMD="docker restart a2a-reboot-redis"`.

## 3. LangGraph vs a2a-sdk
- `uv add langgraph` resolved with no conflict: a2a-sdk 1.3.1 (pin kept), langgraph 1.2.24, langchain-core 1.8.5, pydantic 2.14.4 (was 2.11.9), protobuf 7.36.2. Full suite after the add: 99 passed, 1 skipped.
