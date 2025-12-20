import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env file located at project root
BASE_DIR = Path(__file__).resolve().parent.parent
env_path = BASE_DIR / ".env"
load_dotenv(dotenv_path=env_path)

# Application settings – fallback defaults for local development
API_HOST = os.getenv("API_HOST", "127.0.0.1")
API_PORT = int(os.getenv("API_PORT", "8000"))
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")
BASE_SYMBOL = os.getenv("BASE_SYMBOL", "BTC")

# Tracked altcoins – comma‑separated list in .env, e.g. "DOGE,ETH,LTC"
TRACKED_ALTCOINS = os.getenv("TRACKED_ALTCOINS", "DOGE,ETH,LTC").split(",")
