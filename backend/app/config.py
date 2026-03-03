from pathlib import Path

# ── Paths ────────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
DB_PATH = BASE_DIR / "support_tickets.db"
DATABASE_URL = f"sqlite:///{DB_PATH}"

# ── LLM ──────────────────────────────────────────────────────────────────────
MODEL_NAME = "Qwen/Qwen3.5-2B"   # Reverted back to Qwen3.5-2B as explicitly requested by user
MAX_NEW_TOKENS = 512
TEMPERATURE = 0.3

# ── API ───────────────────────────────────────────────────────────────────────
API_HOST = "0.0.0.0"
API_PORT = 8000
FRONTEND_ORIGIN = "http://localhost:8501"
