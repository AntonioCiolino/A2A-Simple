import json
import os
import uuid
import pytest
from tests.stubs import RULES
# Deterministic routing for the whole run, including the app processes the reboot test boots (they inherit env).
os.environ["PLANNER"] = "stub"
os.environ["A2A_REGISTER"] = "0"  # launched agent processes never register with a real core at CORE_URL
os.environ["A2A_AUTOSTART"] = "0"  # no core agents at boot unless a test asks (tests/test_factory.py)
os.environ["PLANNER_STUB_RULES"] = json.dumps(RULES)
from src import config  # noqa: E402  (read after the env above)
from src.store import db

FAST = dict(max_retries=3, backoff_base=0.05, visibility_timeout=0.3, poll=0.05)


def _redis_up() -> bool:
    try:
        import redis
        import src.bus.redis_bus  # noqa: F401
        redis.Redis.from_url(config.REDIS_URL, socket_connect_timeout=0.5).ping()
        return True
    except Exception:
        return False


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "test.db")


@pytest.fixture
def conn(db_path):
    c = db.connect(db_path)
    yield c
    c.close()


@pytest.fixture(params=["sqlite", "redis"])
async def make_bus(request, db_path):
    """Factory: make_bus(**overrides) builds a bus on the same DB file; all are closed at teardown."""
    if request.param == "redis" and not _redis_up():
        pytest.skip("redis_bus missing or no Redis answering on REDIS_URL")
    made = []

    def make(**kw):
        args = {**FAST, **kw}
        if request.param == "sqlite":
            from src.bus.sqlite_bus import SqliteBus
            bus = SqliteBus(db.connect(db_path), **args)
        else:
            from src.bus.redis_bus import RedisBus
            bus = RedisBus(db.connect(db_path), **args)
        made.append(bus)
        return bus

    yield make
    for b in made:
        try:
            await b.close()
        except Exception:
            pass


@pytest.fixture
def topic():
    return "t" + uuid.uuid4().hex[:8] + ".x"
