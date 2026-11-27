import os

DB_PATH = os.getenv("A2A_DB", "./a2a.db")
BUS_BACKEND = os.getenv("BUS_BACKEND", "sqlite")  # sqlite | redis
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))
BACKOFF_BASE = float(os.getenv("BACKOFF_BASE", "1.0"))  # seconds; delay = base * 2**attempts
VISIBILITY_TIMEOUT = float(os.getenv("VISIBILITY_TIMEOUT", "30"))  # seconds before unacked redelivery
UI_PORT = int(os.getenv("UI_PORT", "8000"))
AGENT_BASE_PORT = int(os.getenv("AGENT_BASE_PORT", "9100"))
EXTERNAL_PARK_TTL = float(os.getenv("EXTERNAL_PARK_TTL", "3600"))  # seconds a message may stay parked for a down external agent
EXTERNAL_PARK_RETRY = float(os.getenv("EXTERNAL_PARK_RETRY", "5"))  # seconds between probes of a parked message
PLANNER = os.getenv("PLANNER", "laya")  # laya | openai | stub
PLANNER_STUB_RULES = os.getenv("PLANNER_STUB_RULES", "{}")  # PLANNER=stub only: JSON {substring: agent type}
LAYA_URL = os.getenv("LAYA_URL", "http://127.0.0.1:9931/v1/systemone")
LAYA_VARIANT = os.getenv("LAYA_VARIANT", "C")  # A noul per type | B choice | C choice + examples | D C + calibrated floors
LAYA_THRESHOLD = float(os.getenv("LAYA_THRESHOLD", "0.3"))  # best noul score below this = no agent type fits
PLANNER_TIMEOUT = float(os.getenv("PLANNER_TIMEOUT", "10"))  # seconds per planner call
PLANNER_PARK_RETRY = float(os.getenv("PLANNER_PARK_RETRY", "5"))  # seconds a request waits parked while the planner is unreachable
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "http://127.0.0.1:11434/v1")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "qwen2.5:3b")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "none")
