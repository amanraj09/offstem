"""The list of set-up projects, kept in the home folder so all of them can be found."""

import json
import os
from pathlib import Path

from .project import OLD_DATA_DIR, db_file


def list_path(home: Path) -> Path:
    return home / ".offstem" / "projects.json"


def load(home: Path) -> list[Path]:
    path = list_path(home)
    if not path.exists():
        path = home / OLD_DATA_DIR / "projects.json"  # kept from before the rename, until saved
    try:
        data = json.loads(path.read_text("utf-8"))
        return [Path(p) for p in data["projects"] if isinstance(p, str)]
    except OSError:
        return []  # no list yet
    except (ValueError, KeyError, TypeError):
        # Damaged, perhaps by a hand edit: keep it aside rather than lose it.
        try:
            os.replace(path, path.with_name("projects.json.bad"))
        except OSError:
            pass
        return []


def _save(home: Path, folders: list[Path]) -> None:
    path = list_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps({"projects": [str(f) for f in folders]}, indent=2) + "\n")
    os.replace(temporary, path)  # never a half-written list


def register(home: Path, folder: Path) -> None:
    folder = folder.resolve()
    folders = load(home)
    if folder not in folders:
        _save(home, [*folders, folder])


def unregister(home: Path, folder: Path) -> None:
    folders = load(home)
    if folder in folders:
        _save(home, [f for f in folders if f != folder])


def is_usable(folder: Path) -> bool:
    return db_file(folder).is_file()


def names(folders: list[Path]) -> dict[str, Path]:
    """A name for each project: its folder name, with the parent folder in front when
    two projects share it."""
    counts: dict[str, int] = {}
    for folder in folders:
        counts[folder.name] = counts.get(folder.name, 0) + 1
    named: dict[str, Path] = {}
    for folder in folders:
        name = folder.name if counts[folder.name] == 1 else f"{folder.parent.name}/{folder.name}"
        named[str(folder) if name in named else name] = folder  # same parent too: full path
    return named
