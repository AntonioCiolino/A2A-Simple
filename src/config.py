import os
import sys
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    """KEY=value lines from a gitignored .env (secrets such as OPENAI_API_KEY). The real environment wins; tests never read it."""
    if not path.is_file() or "pytest" in sys.modules or os.getenv("A2A_NO_DOTENV"):  # config is imported before any test runs
        return
    for line in path.read_text().splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DB_PATH = os.getenv("A2A_DB", "./a2a.db")
BUS_BACKEND = os.getenv("BUS_BACKEND", "sqlite")  # sqlite | redis
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))
BACKOFF_BASE = float(os.getenv("BACKOFF_BASE", "1.0"))  # seconds; delay = base * 2**attempts
VISIBILITY_TIMEOUT = float(os.getenv("VISIBILITY_TIMEOUT", "30"))  # seconds before unacked redelivery
UI_PORT = int(os.getenv("UI_PORT", "8000"))
AGENT_BASE_PORT = int(os.getenv("AGENT_BASE_PORT", "9100"))
AUTOSTART = os.getenv("A2A_AUTOSTART", "1") == "1"  # factory starts the core agent types (src/agents/core/) at boot
CORE_URL = os.getenv("CORE_URL", f"http://127.0.0.1:{UI_PORT}")  # the core API; agents look up peers here (GET /agents)
EXTERNAL_PARK_TTL = float(os.getenv("EXTERNAL_PARK_TTL", "3600"))  # seconds a message may stay parked for a down external agent
EXTERNAL_PARK_RETRY = float(os.getenv("EXTERNAL_PARK_RETRY", "5"))  # seconds between probes of a parked message
PLANNER = os.getenv("PLANNER", "laya")  # laya | openai | cascade (Laya, OpenAI when Laya is unsure) | stub
CASCADE_FLOOR = float(os.getenv("CASCADE_FLOOR", "0.8"))  # cascade: Laya's answer stands only at this confidence or above
PLANNER_STUB_RULES = os.getenv("PLANNER_STUB_RULES", "{}")  # PLANNER=stub only: JSON {substring: agent type}
LAYA_URL = os.getenv("LAYA_URL", "http://127.0.0.1:9931/v1/systemone")
LAYA_VARIANT = os.getenv("LAYA_VARIANT", "ED")  # A noul per type | B choice | C choice + examples in question | D C + floors | E examples as options | ED E + floors
LAYA_THRESHOLD = float(os.getenv("LAYA_THRESHOLD", "0.3"))  # best noul score below this = no agent type fits
PLANNER_TIMEOUT = float(os.getenv("PLANNER_TIMEOUT", "10"))  # seconds per planner call
PLANNER_PARK_RETRY = float(os.getenv("PLANNER_PARK_RETRY", "5"))  # seconds a request waits parked while the planner is unreachable
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "http://127.0.0.1:11434/v1")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "qwen2.5:3b")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "none")
OPENAI_PROMPT = os.getenv("OPENAI_PROMPT", "strict")  # strict: name a type only if it fits | best_guess: closest related type, none only if unrelated
OPENAI_REASONING_EFFORT = os.getenv("OPENAI_REASONING_EFFORT", "")  # gpt-5* / o* only; empty = the lowest the model allows
