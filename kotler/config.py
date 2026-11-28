"""Central configuration. Everything is read from environment variables so the
same code runs locally, in tests, and on Streamlit Community Cloud."""

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"

# SQLite file. Override with KOTLER_DB_PATH (tests point this at a temp file).
DB_PATH = Path(os.environ.get("KOTLER_DB_PATH", DATA_DIR / "kotler.db"))

# Brand we simulate. Phase 2+ prompts use this.
BRAND_NAME = os.environ.get("KOTLER_BRAND_NAME", "Glow & Co.")


def catalog_choice() -> str:
    """Which product catalogue a new database gets:
    "real" = real skincare products and photos from Open Beauty Facts (kotler/seed/obf.py), the default;
    "demo" = the small hand-written catalogue with drawn packshots (the test suite uses it: its tests check
    specific products). Read when the database is generated, so tests can switch it per session."""
    return os.environ.get("KOTLER_CATALOG", "real")

# Shipping rule used by the generator and (later) the agents.
FREE_SHIPPING_THRESHOLD = 499.0
SHIPPING_FEE = 49.0

# --- LLM ---------------------------------------------------------------------
# Provider "gemini" = Google's native Gemini API (works with both "AIza..." keys and the newer
# "AQ..." auth keys). Provider "openai" = any OpenAI-compatible endpoint, set by the URL below:
#   Gemini : https://generativelanguage.googleapis.com/v1beta/openai/
#   Ollama : http://localhost:11434/v1/            (model e.g. "qwen2.5:7b")
#   Groq   : https://api.groq.com/openai/v1/
LLM_PROVIDER = os.environ.get("KOTLER_LLM_PROVIDER", "gemini")
LLM_BASE_URL = os.environ.get("KOTLER_LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/")
LLM_MODEL = os.environ.get("KOTLER_LLM_MODEL", "gemini-3.5-flash")  # pinned: "latest" aliases change under you
# Tried in order when the main model is overloaded (503) or rate-limited (429) after retries.
LLM_FALLBACK_MODELS = [m for m in os.environ.get("KOTLER_LLM_FALLBACK_MODELS", "gemini-3.1-flash-lite").split(",") if m]


def llm_api_key() -> str | None:
    """API key from the environment. Locally, put it in .streamlit/secrets.toml
    (app.py copies it into the environment) or export GEMINI_API_KEY."""
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("KOTLER_LLM_API_KEY")


# --------------------------------------------------------------- AI cost (Phase 8)
# ASSUMED list prices in US$ per 1 million tokens: (input, output). The free tier costs ₹0; these numbers answer
# "what would this cost on the paid tier / at scale?". Check https://ai.google.dev/pricing and override with
# KOTLER_LLM_PRICES='{"model": [input, output]}' if they differ.
LLM_PRICES_USD_PER_M: dict[str, tuple[float, float]] = {
    "gemini-3.5-flash": (0.30, 2.50),
    "gemini-3.1-flash-lite": (0.10, 0.40),
    "fake": (0.0, 0.0),
}
try:
    import json as _json
    LLM_PRICES_USD_PER_M.update({k: tuple(v) for k, v in _json.loads(os.environ.get("KOTLER_LLM_PRICES", "{}")).items()})
except ValueError:
    pass
DEFAULT_PRICE_USD_PER_M = (0.30, 2.50)
USD_INR = float(os.environ.get("KOTLER_USD_INR", "88"))
