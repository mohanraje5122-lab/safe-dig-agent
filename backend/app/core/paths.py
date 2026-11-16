"""The Year/Month/Day/OrderNo folder layout, shared by our store and the client's."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from app.core.config import get_settings

# Email documents can arrive before their order number is known.
NO_ORDER = "NoOrder"


def order_folder(order_no: str | None, received_at: datetime) -> str:
    """Return e.g. 2026/11/09/5003659058 for the local date the document was received."""
    local = received_at.astimezone() if received_at.tzinfo else received_at
    safe_order = "".join(c if c.isalnum() or c in "-_" else "_" for c in order_no) if order_no else NO_ORDER
    return f"{local:%Y/%m/%d}/{safe_order}"


def place_file(source: Path, directory: Path, name: str) -> Path:
    """Move a file into a directory under a name no other file holds."""
    wanted = Path(name)
    target = directory / wanted
    copy = 1
    while True:  # creating the name first means two files can never claim the same one
        try:
            target.touch(exist_ok=False)
            break
        except FileExistsError:
            copy += 1
            target = directory / f"{wanted.stem}_{copy}{wanted.suffix}"
    source.replace(target)
    return target


def move_to_order_folder(path: str, order_no: str, received_at: datetime) -> str:
    """Refile a stored document once its order number is known. Returns the new path."""
    source = Path(path)
    directory = Path(get_settings().storage_root, "documents", *order_folder(order_no, received_at).split("/"))
    if source.parent.resolve() == directory.resolve():
        return path
    directory.mkdir(parents=True, exist_ok=True)
    target = place_file(source, directory, source.name)
    try:
        source.parent.rmdir()  # only succeeds when the old folder is now empty
    except OSError:
        pass
    return str(target)
