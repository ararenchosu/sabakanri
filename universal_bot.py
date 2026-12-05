"""Entry point.

Usage:
    cp .env.example .env   # set UNIVERSAL_DISCORD_TOKEN
    python universal_bot.py

The token is read only from the environment / .env file and is never
logged.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from core import UniversalBot


def main() -> int:
    """Load configuration and run the bot."""
    load_dotenv(Path(__file__).with_name(".env"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    token = os.environ.get("UNIVERSAL_DISCORD_TOKEN", "").strip()
    if not token:
        print(
            "UNIVERSAL_DISCORD_TOKEN が設定されていません。"
            ".env を確認してください。",
            file=sys.stderr,
        )
        return 1
    db_path = os.environ.get("UNIVERSAL_DB_PATH", "data.db")
    bot = UniversalBot(db_path=db_path)
    bot.run(token, log_handler=None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
