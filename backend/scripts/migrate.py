"""Apply the schema, procedures and seed data, then create the first administrator."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.core.db import Database  # noqa: E402
from app.core.defaults import DEFAULTS  # noqa: E402
from app.core.security import generate_password, hash_password  # noqa: E402
from app.repositories.stores import Repositories  # noqa: E402

DB_DIR = Path(__file__).resolve().parents[1] / "db"
ADMIN_EMAIL = "admin@safedig.local"


def main() -> None:
    db = Database(get_settings().database_url)
    for script in sorted(DB_DIR.glob("*.sql")):
        db.run_script(script.read_text(encoding="utf-8"))
        print(f"applied {script.name}")

    repos = Repositories(db)
    for key, value in DEFAULTS.items():
        repos.settings.seed(key, value)

    if repos.users.count() == 0:
        password = generate_password()
        repos.users.create(
            user_code="ADMIN", full_name="System Administrator", email=ADMIN_EMAIL,
            password_hash=hash_password(password), role_id=repos.users.role_id("ADMIN"), must_change=True,
        )
        print(f"\nFirst administrator created\n  Email:    {ADMIN_EMAIL}\n  Password: {password}\nSave this password now. It is not stored anywhere in readable form.\n")
    db.close()


if __name__ == "__main__":
    main()
