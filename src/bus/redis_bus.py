import asyncio
import json
import time
import uuid
import redis.asyncio as aioredis
from redis import RedisError
from src import config
from src.bus.bus import Bus, Handler, Message
from src.store import db

DELAYED = "bus:delayed"  # sorted set of retries waiting for their backoff: member=[stream, fields], score=due time


def _is_pattern(p: str) -> bool:
    return p.endswith("*")


class RedisBus(Bus):
    """Redis Streams backend. One stream per topic, one consumer group per subscriber group.
    Redis has no attempt counter, backoff or dead-letter, so this file writes them:
    attempts live in the entry fields, a retry is a fresh XADD (same message id) after a delay,
    and dead messages go to the stream `dead.<topic>`. Entries are XDELed once handled, so use one group per topic."""

    def __init__(self, conn=None, max_retries=None, backoff_base=None, visibility_timeout=None, poll=1.0, url=None):
        self.conn = conn or db.connect()
        self.max_retries = config.MAX_RETRIES if max_retries is None else max_retries
        self.backoff_base = config.BACKOFF_BASE if backoff_base is None else backoff_base
        self.visibility = config.VISIBILITY_TIMEOUT if visibility_timeout is None else visibility_timeout
        self.poll = poll
        self.r = aioredis.Redis.from_url(url or config.REDIS_URL, decode_responses=True)
        self.consumer = "c" + uuid.uuid4().hex[:8]
        self.subs: list[tuple[str, Handler, str]] = []
        self.inflight: dict[str, tuple[str, str, str, dict]] = {}  # msg id -> (stream, group, entry id, fields)
        self.known: set[tuple[str, str]] = set()
        self.rr = 0
        self.task: asyncio.Task | None = None
        self.running: set[asyncio.Task] = set()

    async def publish(self, topic, payload, key=None) -> str:
        msg_id = uuid.uuid4().hex
        fields = {"id": msg_id, "key": key or "", "payload": json.dumps(payload), "attempts": 0, "ts": time.time()}
        await self.r.xadd(topic, fields)  # with appendfsync always this is on disk before we return
        db.add_event(self.conn, "publish", msg_id, {"topic": topic, "payload": payload})
        return msg_id

    def subscribe(self, topic_pattern, handler, group) -> None:
        self.subs.append((topic_pattern, handler, group))

    async def ack(self, msg_id) -> None:
        info = self.inflight.pop(msg_id, None)
        if info:
            stream, group, eid, _ = info
            await self._finish(stream, group, eid)

    async def nack(self, msg_id, error, retryable=True) -> None:
        info = self.inflight.pop(msg_id, None)
        if not info:
            return
        stream, group, eid, f = info
        attempts = int(f["attempts"]) + 1
        if not retryable or attempts >= self.max_retries:
            await self._dead(stream, group, eid, f, error, attempts)
            return
        due = time.time() + self.backoff_base * 2 ** (attempts - 1)
        retry = {**f, "attempts": attempts, "g": group}
        pipe = self.r.pipeline(transaction=True)  # leave the stream and enter the delay set atomically
        pipe.xack(stream, group, eid).xdel(stream, eid).zadd(DELAYED, {json.dumps([stream, retry]): due})
        await pipe.execute()

    async def park(self, msg_id, not_before, reason="") -> None:
        info = self.inflight.pop(msg_id, None)
        if not info:
            return
        stream, group, eid, f = info
        pipe = self.r.pipeline(transaction=True)  # same as a retry, but attempts stay as they are
        pipe.xack(stream, group, eid).xdel(stream, eid).zadd(DELAYED, {json.dumps([stream, {**f, "g": group}]): not_before})
        await pipe.execute()

    async def queued(self, topic) -> int:
        pipe = self.r.pipeline(transaction=True)  # one atomic read: a retry moving delayed -> stream is never counted twice or missed
        members, length = await pipe.zrange(DELAYED, 0, -1).xlen(topic).execute()
        return sum(json.loads(m)[0] == topic for m in members) + length  # XDELed when finished, so in-flight ones count

    async def replay_dead(self, msg_id) -> None:
        async for dead in self.r.scan_iter(match="dead.*", _type="stream"):
            for eid, f in await self.r.xrange(dead):
                if f.get("id") == msg_id:
                    fresh = {k: v for k, v in f.items() if k not in ("err", "g")} | {"attempts": 0}
                    pipe = self.r.pipeline(transaction=True)
                    pipe.xadd(dead[len("dead."):], fresh).xdel(dead, eid)
                    await pipe.execute()
                    db.add_event(self.conn, "replay", msg_id, {})
                    return

    async def delete_dead(self, msg_id) -> bool:
        async for dead in self.r.scan_iter(match="dead.*", _type="stream"):
            for eid, f in await self.r.xrange(dead):
                if f.get("id") == msg_id:
                    await self.r.xdel(dead, eid)
                    db.delete_message(self.conn, msg_id)  # mirror row, if any
                    db.add_event(self.conn, "dead_deleted", msg_id, {"topic": dead[len("dead."):]})
                    return True
        return False

    async def start(self) -> None:
        await self._reclaim(0, penalize=False)  # boot recovery: anything unacked by a dead process comes back now
        self.task = asyncio.create_task(self._loop())

    async def close(self) -> None:
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
        for t in list(self.running):
            t.cancel()
        await asyncio.gather(*self.running, return_exceptions=True)
        await self.r.aclose()
        self.conn.close()

    async def _finish(self, stream, group, eid) -> None:
        pipe = self.r.pipeline(transaction=True)
        pipe.xack(stream, group, eid).xdel(stream, eid)
        await pipe.execute()

    async def _dead(self, stream, group, eid, f, error, attempts) -> None:
        pipe = self.r.pipeline(transaction=True)
        pipe.xadd("dead." + stream, {**f, "err": error, "attempts": attempts}).xack(stream, group, eid).xdel(stream, eid)
        await pipe.execute()
        db.add_event(self.conn, "dead", f["id"], {"error": error})

    async def _loop(self) -> None:
        while True:
            try:
                await self._move_delayed()
                await self._reclaim(int(self.visibility * 1000), penalize=True)
                await self._deliver()
            except (RedisError, OSError):
                pass  # Redis is down or restarting: keep trying, nothing was acked
            await asyncio.sleep(self.poll)

    async def _move_delayed(self) -> None:
        for member in await self.r.zrangebyscore(DELAYED, 0, time.time()):
            stream, fields = json.loads(member)
            pipe = self.r.pipeline(transaction=True)
            pipe.zrem(DELAYED, member).xadd(stream, fields)
            await pipe.execute()

    async def _targets(self):
        """Yield (stream, group, member handlers) for every subscription, creating missing groups."""
        for pat, group in dict.fromkeys((p, g) for p, _, g in self.subs):
            members = [h for p, h, g in self.subs if p == pat and g == group]
            streams = [k async for k in self.r.scan_iter(match=pat, _type="stream")] if _is_pattern(pat) else [pat]
            for s in streams:
                if (s, group) not in self.known:
                    try:
                        await self.r.xgroup_create(s, group, id="0", mkstream=True)
                    except RedisError as e:
                        if "BUSYGROUP" not in str(e):
                            raise
                    self.known.add((s, group))
                yield s, group, members

    async def _deliver(self) -> None:
        async for stream, group, members in self._targets():
            for _, entries in await self.r.xreadgroup(group, self.consumer, {stream: ">"}, count=100) or []:
                for eid, f in entries:
                    await self._handle(stream, group, eid, f, members)

    async def _reclaim(self, min_idle_ms, penalize) -> None:
        async for stream, group, members in self._targets():
            cursor = "0-0"
            while True:
                cursor, entries, *_ = await self.r.xautoclaim(stream, group, self.consumer, min_idle_ms, cursor, count=100)
                for eid, f in entries:
                    if not f:
                        continue
                    if not penalize:
                        await self._handle(stream, group, eid, f, members)
                        continue
                    attempts = int(f["attempts"]) + 1
                    if attempts >= self.max_retries:
                        await self._dead(stream, group, eid, f, "visibility timeout", attempts)
                    else:
                        pipe = self.r.pipeline(transaction=True)
                        pipe.xack(stream, group, eid).xdel(stream, eid).xadd(stream, {**f, "attempts": attempts, "g": group})
                        await pipe.execute()
                if cursor in ("0-0", b"0-0"):
                    break

    async def _handle(self, stream, group, eid, f, members) -> None:
        if f.get("g") not in (None, group):  # a retry addressed to another group
            await self.r.xack(stream, group, eid)
            return
        self.inflight[f["id"]] = (stream, group, eid, f)
        msg = Message(f["id"], stream, f.get("key") or None, json.loads(f["payload"]), int(f["attempts"]), float(f.get("ts", 0)))
        handler = members[self.rr % len(members)]
        self.rr += 1
        t = asyncio.create_task(self._run(handler, msg))
        self.running.add(t)
        t.add_done_callback(self.running.discard)

    async def _run(self, handler, msg) -> None:
        try:
            await handler(msg)
        except Exception as e:  # handler crashed: treat as retryable failure
            await self.nack(msg.id, repr(e))
