"""Create backend/.env with freshly generated keys. Run once per environment.

Usage: python scripts/setup_env.py --database-url postgresql://postgres:PASSWORD@localhost:5432/safedig_agent
"""
from __future__ import annotations

import argparse
import secrets
from pathlib import Path

from cryptography.fernet import Fernet

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--force", action="store_true", help="Replace an existing .env. Stored secrets become unreadable.")
    args = parser.parse_args()
    if ENV_FILE.exists() and not args.force:
        raise SystemExit(f"{ENV_FILE} already exists. Keep it, because its master key decrypts your stored credentials.")
    ENV_FILE.write_text(
        f"DATABASE_URL={args.database_url}\n"
        f"APP_MASTER_KEY={Fernet.generate_key().decode()}\n"
        f"JWT_SECRET={secrets.token_urlsafe(48)}\n"
        "CORS_ORIGINS=http://localhost:5173\n"
        "WORKER_CONCURRENCY=2\n",
        encoding="utf-8",
    )
    print(f"Wrote {ENV_FILE}")


if __name__ == "__main__":
    main()
