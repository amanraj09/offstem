from pathlib import Path

from tangent_mcp.project import open_store
from tangent_mcp.registry import is_usable, list_path, load, names, register, unregister


def project(root: Path, *parts: str) -> Path:
    folder = root.joinpath(*parts)
    folder.mkdir(parents=True)
    open_store(folder)
    return folder


def test_register_is_idempotent(tmp_path):
    home = tmp_path / "home"
    a = project(tmp_path, "a")
    register(home, a)
    register(home, a / ".")
    assert load(home) == [a.resolve()]
    assert list_path(home) == home / ".tangent" / "projects.json"


def test_duplicate_names_get_parent(tmp_path):
    work, personal, web = (project(tmp_path, *p) for p in (("work", "api"), ("personal", "api"), ("web",)))
    assert names([work, personal, web]) == {"work/api": work, "personal/api": personal, "web": web}


def test_damaged_file_reads_empty(tmp_path):
    home = tmp_path / "home"
    list_path(home).parent.mkdir(parents=True)
    list_path(home).write_text("{not json")
    assert load(home) == []
    a = project(tmp_path, "a")
    register(home, a)
    assert load(home) == [a.resolve()]


def test_unregister(tmp_path):
    home = tmp_path / "home"
    a, b = project(tmp_path, "a"), project(tmp_path, "b")
    register(home, a)
    register(home, b)
    unregister(home, a)
    assert load(home) == [b.resolve()]


def test_is_usable(tmp_path):
    a = project(tmp_path, "a")
    (tmp_path / "bare").mkdir()
    assert is_usable(a) and not is_usable(tmp_path / "bare") and not is_usable(tmp_path / "gone")


def test_same_parent_name_falls_back_to_path(tmp_path):
    a, b = project(tmp_path, "x", "work", "api"), project(tmp_path, "y", "work", "api")
    assert names([a, b]) == {"work/api": a, str(b): b}


def test_damaged_file_is_kept_aside(tmp_path):
    home = tmp_path / "home"
    list_path(home).parent.mkdir(parents=True)
    list_path(home).write_text('{"projects": ["/a",]}')
    register(home, project(tmp_path, "a"))
    assert list_path(home).with_name("projects.json.bad").read_text() == '{"projects": ["/a",]}'
