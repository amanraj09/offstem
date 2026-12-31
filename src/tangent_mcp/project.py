"""Which folder is the project, and may Tangent keep a database there."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from .models import TangentError
from .store import Store

DATA_DIR = ".tangent"
DB_NAME = "tangent.db"


def git_top_level(path: Path) -> Path | None:
    for folder in (path, *path.parents):
        if (folder / ".git").exists():  # a file in worktrees and submodules
            return folder
    return None


def _root_folder(roots: Sequence[str]) -> Path | None:
    for uri in roots[:1]:
        parts = urlsplit(uri)
        if parts.scheme == "file":
            return Path(url2pathname(parts.path))
    return None


def resolve_project(
    env: Mapping[str, str], roots: Sequence[str], cwd: Path, home: Path
) -> Path:
    chosen = env.get("TANGENT_PROJECT")
    if chosen:
        folder = Path(chosen).expanduser().resolve()
        if not folder.is_dir():
            raise TangentError(f"TANGENT_PROJECT is set to {folder}, which isn't a folder.")
        return git_top_level(folder) or folder

    folder = (_root_folder(roots) or cwd).resolve()
    repo = git_top_level(folder)
    project = repo or folder
    if (project / DATA_DIR).is_dir() or (repo and repo != home.resolve()):
        return project
    raise TangentError(
        f"Tangent isn't set up for {project}. Run `tangent init` there, or set"
        " TANGENT_PROJECT to your project's folder."
    )


def create_data_dir(project: Path) -> Path:
    folder = project / DATA_DIR
    folder.mkdir(exist_ok=True)
    ignore = folder / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n")  # keep discussions out of the repo, even without init
    return folder / DB_NAME


def open_store(project: Path) -> Store:
    return Store(create_data_dir(project), project.name)
