"""Clear processed data and stored files so a demo starts empty.

Run from backend, with the worker stopped:
    .venv\\Scripts\\python scripts\\reset_demo.py

Add --everything to also clear the email read history and the reviewer corrections.
Add --yes to skip the confirmation prompt.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import psycopg  # noqa: E402

from app.core.config import get_settings  # noqa: E402

SQL_FILE = Path(__file__).with_name("reset_demo.sql")
RECEIVER = BACKEND.parent / "demo_client" / "received"
STORE_FOLDERS = ("documents", "quarantine", "outbox", "cache")
CLEAR_EVERYTHING = "TRUNCATE TABLE intake_read_mail, agent_feedback RESTART IDENTITY;\n"
WORKER_ONLINE_SECONDS = 30  # the worker writes a heartbeat every 10 seconds


def clear_folder(folder: Path) -> list[str]:
    """Empty a folder, returning anything that could not be removed."""
    problems = []
    if not folder.is_dir():
        return problems
    for item in folder.iterdir():
        try:
            shutil.rmtree(item) if item.is_dir() else item.unlink()
        except OSError as exc:
            problems.append(f"{item}: {exc.strerror}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Clear processed data so a demo starts empty.")
    parser.add_argument("--everything", action="store_true", help="also clear the email read history and reviewer corrections")
    parser.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    args = parser.parse_args()

    settings = get_settings()
    store = Path(settings.storage_root)
    folders = [store / name for name in STORE_FOLDERS] + [RECEIVER]

    with psycopg.connect(settings.database_url, autocommit=True) as conn:
        age = conn.execute("SELECT sp_monitor_worker_age()").fetchone()[0]
        if age is not None and age < WORKER_ONLINE_SECONDS:
            print(f"The worker is running, or stopped less than {WORKER_ONLINE_SECONDS} seconds ago. Stop it, wait, and run this again.")
            return 1

        print(f"Database: {conn.info.dbname} on {conn.info.host}")
        print("Folders to empty:")
        for folder in folders:
            print(f"  {folder}")
        if args.everything:
            print("Also clearing: email read history and reviewer corrections.")
        if not args.yes and input("This cannot be undone. Type RESET to continue: ").strip() != "RESET":
            print("Nothing was changed.")
            return 1

        script = SQL_FILE.read_text(encoding="utf-8")
        if args.everything:
            script = script.replace("\nCOMMIT;", f"\n{CLEAR_EVERYTHING}COMMIT;")
        conn.execute(script)

    problems = [problem for folder in folders for problem in clear_folder(folder)]
    (RECEIVER / "_messages").mkdir(parents=True, exist_ok=True)  # the running demo client writes here

    print("Database cleared.")
    if problems:
        print("Could not remove these. Close any program using them and run this again:")
        for problem in problems:
            print(f"  {problem}")
        return 1
    print("Folders emptied. Ready for the demo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
