"""Project configuration loaded from the local .env file."""

import os
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")


def get_coingecko_api_key() -> str:
    """Return the configured CoinGecko API key without logging or exposing it."""

    return os.getenv("COINGECKO_API_KEY", "")
