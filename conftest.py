"""Loaded by pytest before any other conftest (tests/ and src/agents/), so these settings are in place before
src.config is first imported, and are inherited by every process a test starts."""
import json
import os
from tests.stubs import RULES

os.environ["PLANNER"] = "stub"  # deterministic routing, including the app processes the reboot test boots
os.environ["PLANNER_STUB_RULES"] = json.dumps(RULES)
os.environ["A2A_REGISTER"] = "0"  # launched agent processes never register with a real core at CORE_URL
os.environ["CORE_URL"] = "http://127.0.0.1:9"  # nothing listens: tests never find agents in (or pop notifications through) a running core
os.environ["A2A_AUTOSTART"] = "0"  # no core agents at boot unless a test asks (tests/test_factory.py)
