"""Which folder is the project, and may Offstem keep a database there."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from .models import OffstemError
from .store import Store

DATA_DIR = ".offstem"
DB_NAME = "offstem.db"
# Offstem was called Tangent. Projects set up then keep their data where it was.
OLD_DATA_DIR = ".tangent"
OLD_DB_NAME = "tangent.db"
ENV_NAMES = ("OFFSTEM_PROJECT", "TANGENT_PROJECT")


def chosen_folder(env: Mapping[str, str]) -> str | None:
    return next((env[name] for name in ENV_NAMES if env.get(name)), None)


def db_file(project: Path) -> Path:
    new = project / DATA_DIR / DB_NAME
    old = project / OLD_DATA_DIR / OLD_DB_NAME
    return old if not new.exists() and old.is_file() else new


def git_top_level(path: Path) -> Path | None:
    for folder in (path, *path.parents):
        if (folder / ".git").exists():  # a file in worktrees and submodules
            return folder
    return None


def project_repo(folder: Path, home: Path) -> Path | None:
    """The repository to use as the project. A repo of the whole home folder
    (common for dotfiles) isn't one: every folder in it would share a map."""
    repo = git_top_level(folder)
    return None if repo == home.resolve() else repo


def _root_folder(roots: Sequence[str]) -> Path | None:
    for uri in roots[:1]:
        parts = urlsplit(uri)
        if parts.scheme == "file":
            return Path(url2pathname(parts.path))
    return None


def resolve_project(
    env: Mapping[str, str], roots: Sequence[str], cwd: Path, home: Path
) -> Path:
    chosen = chosen_folder(env)
    if chosen:
        folder = Path(chosen).expanduser().resolve()
        if not folder.is_dir():
            raise OffstemError(f"OFFSTEM_PROJECT is set to {folder}, which isn't a folder.")
        return project_repo(folder, home) or folder

    folder = (_root_folder(roots) or cwd).resolve()
    repo = project_repo(folder, home)
    project = repo or folder
    if (project / DATA_DIR).is_dir() or (project / OLD_DATA_DIR).is_dir() or repo:
        return project
    raise OffstemError(
        f"Offstem isn't set up for {project}. Run `offstem init` there, or set"
        " OFFSTEM_PROJECT to your project's folder."
    )


def create_data_dir(project: Path) -> Path:
    if db_file(project).parent.name == OLD_DATA_DIR:
        return db_file(project)
    folder = project / DATA_DIR
    folder.mkdir(exist_ok=True)
    ignore = folder / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n")  # keep discussions out of the repo, even without init
    return folder / DB_NAME


def peek_store(project: Path) -> Store:
    """Read another project without writing to it (it may be read-only or busy)."""
    return Store.peek(db_file(project))


def open_store(project: Path) -> Store:
    return Store(create_data_dir(project), project.name)
