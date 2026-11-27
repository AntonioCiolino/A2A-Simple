import pytest
import asyncio
from src.store import db


class Box:
    """Handler that records messages and optionally acks / fails."""
    def __init__(self, bus, mode="ack", **kw):
        self.bus, self.mode, self.got = bus, mode, []

    async def __call__(self, msg):
        self.got.append(msg)
        if self.mode == "ack":
            await self.bus.ack(msg.id)
        elif self.mode == "fail":
            await self.bus.nack(msg.id, "boom")
        elif self.mode == "fatal":
            await self.bus.nack(msg.id, "fatal", retryable=False)


async def until(pred, timeout=3.0):
    end = asyncio.get_event_loop().time() + timeout
    while not pred():
        assert asyncio.get_event_loop().time() < end, "timed out"
        await asyncio.sleep(0.02)


def state(db_path, msg_id):
    c = db.connect(db_path)
    try:
        return db.get_message(c, msg_id)
    finally:
        c.close()


async def test_publish_is_durable_before_return(make_bus, db_path, topic):
    bus = make_bus()  # never started
    mid = await bus.publish(topic, {"a": 1})
    c = db.connect(db_path)
    ev = [r for r in db.list_events(c) if r["ref_id"] == mid]
    c.close()
    assert ev, "publish must write an events row"
    if type(bus).__name__ == "SqliteBus":
        assert state(db_path, mid)["state"] == "pending"


async def test_delivery_and_ack(make_bus, topic):
    bus = make_bus()
    box = Box(bus)
    bus.subscribe(topic, box, "g")
    await bus.start()
    await bus.publish(topic, {"a": 1})
    await until(lambda: box.got)
    assert box.got[0].payload == {"a": 1} and box.got[0].topic == topic


async def test_redelivery_of_unacked(make_bus, topic):
    bus = make_bus()
    box = Box(bus, "none")
    bus.subscribe(topic, box, "g")
    await bus.start()
    await bus.publish(topic, {})
    await until(lambda: len(box.got) >= 2)
    assert box.got[0].id == box.got[1].id


async def test_retry_with_backoff(make_bus, topic):
    bus = make_bus(backoff_base=0.2)
    box = Box(bus, "fail")
    bus.subscribe(topic, box, "g")
    await bus.start()
    await bus.publish(topic, {})
    await until(lambda: len(box.got) >= 2)
    assert [m.attempts for m in box.got[:2]] == [0, 1]


async def test_dead_letter_after_max_attempts(make_bus, db_path, topic):
    bus = make_bus()
    box = Box(bus, "fail")
    bus.subscribe(topic, box, "g")
    await bus.start()
    mid = await bus.publish(topic, {})
    await until(lambda: len(box.got) >= 3)
    await asyncio.sleep(0.3)
    assert len(box.got) == 3
    if type(bus).__name__ == "SqliteBus":
        assert state(db_path, mid)["state"] == "dead"


async def test_non_retryable_goes_straight_to_dead(make_bus, topic):
    bus = make_bus()
    box = Box(bus, "fatal")
    bus.subscribe(topic, box, "g")
    await bus.start()
    await bus.publish(topic, {})
    await until(lambda: box.got)
    await asyncio.sleep(0.4)
    assert len(box.got) == 1


async def test_replay_dead(make_bus, topic):
    bus = make_bus()
    box = Box(bus, "fatal")
    bus.subscribe(topic, box, "g")
    await bus.start()
    mid = await bus.publish(topic, {})
    await until(lambda: box.got)
    await asyncio.sleep(0.1)
    box.mode = "ack"
    await bus.replay_dead(mid)
    await until(lambda: len(box.got) == 2)
    assert box.got[1].id == mid


async def test_delete_dead(make_bus, topic):
    bus = make_bus()
    box = Box(bus, "fatal")
    bus.subscribe(topic, box, "g")
    await bus.start()
    mid = await bus.publish(topic, {})
    await until(lambda: box.got)
    await asyncio.sleep(0.1)
    assert await bus.delete_dead(mid) is True
    assert await bus.delete_dead(mid) is False  # gone: a second delete finds nothing
    await bus.replay_dead(mid)  # a deleted dead letter cannot come back
    await asyncio.sleep(0.3)
    assert len(box.got) == 1


async def test_delete_dead_refuses_a_live_message(make_bus, topic):
    bus = make_bus()
    mid = await bus.publish(topic, {})  # pending, not dead
    assert await bus.delete_dead(mid) is False


async def test_wildcard_subscription(make_bus, topic):
    bus = make_bus()
    box = Box(bus)
    prefix = topic.split(".")[0]
    bus.subscribe(prefix + ".*", box, "g")
    await bus.start()
    await bus.publish(prefix + ".one", {})
    await bus.publish(prefix + ".two", {})
    await bus.publish("other." + prefix, {})
    await until(lambda: len(box.got) == 2)
    await asyncio.sleep(0.1)
    assert sorted(m.topic for m in box.got) == [prefix + ".one", prefix + ".two"]


async def test_group_members_compete(make_bus, topic):
    bus = make_bus()
    a, b = Box(bus), Box(bus)
    bus.subscribe(topic, a, "g")
    bus.subscribe(topic, b, "g")
    await bus.start()
    ids = {await bus.publish(topic, {"i": i}) for i in range(6)}
    await until(lambda: len(a.got) + len(b.got) >= 6)
    await asyncio.sleep(0.1)
    got = [m.id for m in a.got + b.got]
    assert sorted(got) == sorted(ids)  # each message handled once in the group


async def test_recovery_after_reopen(make_bus, topic):
    bus = make_bus()
    await bus.start()
    mid = await bus.publish(topic, {"n": 1})
    await bus.close()
    bus2 = make_bus()
    box = Box(bus2)
    bus2.subscribe(topic, box, "g")
    await bus2.start()
    await until(lambda: box.got)
    assert box.got[0].id == mid


async def test_in_flight_survives_crash(make_bus, db_path, topic):
    bus = make_bus(visibility_timeout=60)  # only boot recovery can redeliver
    stuck = Box(bus, "none")
    bus.subscribe(topic, stuck, "g")
    await bus.start()
    mid = await bus.publish(topic, {"n": 1})
    await until(lambda: stuck.got)
    await bus.close()  # simulated crash: message was in flight, never acked
    if type(bus).__name__ == "SqliteBus":
        assert state(db_path, mid)["state"] == "in_flight"
    bus2 = make_bus(visibility_timeout=60)
    box = Box(bus2)
    bus2.subscribe(topic, box, "g")
    await bus2.start()
    await until(lambda: box.got)
    assert box.got[0].id == mid
async def test_redis_restart_mid_flight(make_bus, topic):
    """Restart Redis with messages delivered but unacked: AOF brings them back and they are redelivered."""
    import os, shlex, subprocess
    bus = make_bus()
    if type(bus).__name__ != "RedisBus":
        pytest.skip("redis only")
    cmd = shlex.split(os.getenv("REDIS_RESTART_CMD", "docker compose restart redis"))
    box = Box(bus, "none")
    bus.subscribe(topic, box, "g")
    await bus.start()
    ids = {await bus.publish(topic, {"i": i}) for i in range(5)}
    await until(lambda: len(box.got) >= 5)
    if subprocess.run(cmd, capture_output=True).returncode != 0:
        pytest.skip("redis restart not controllable (set REDIS_RESTART_CMD)")
    box.got.clear()
    box.mode = "ack"
    await until(lambda: ids <= {m.id for m in box.got}, timeout=15)
