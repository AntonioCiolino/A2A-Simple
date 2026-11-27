import os

DB_PATH = os.getenv("A2A_DB", "./a2a.db")
BUS_BACKEND = os.getenv("BUS_BACKEND", "sqlite")  # sqlite | redis
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))
BACKOFF_BASE = float(os.getenv("BACKOFF_BASE", "1.0"))  # seconds; delay = base * 2**attempts
VISIBILITY_TIMEOUT = float(os.getenv("VISIBILITY_TIMEOUT", "30"))  # seconds before unacked redelivery
UI_PORT = int(os.getenv("UI_PORT", "8000"))
AGENT_BASE_PORT = int(os.getenv("AGENT_BASE_PORT", "9100"))
