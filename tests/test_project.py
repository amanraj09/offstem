import subprocess

import pytest

from tangent_mcp.models import TangentError
from tangent_mcp.project import open_store, resolve_project


@pytest.fixture
def home(tmp_path):
    folder = tmp_path / "home"
    folder.mkdir()
    return folder


def make_repo(path):
    (path / ".git").mkdir(parents=True)
    return path


def test_subfolders_share_repo_top(tmp_path, home):
    repo = make_repo(tmp_path / "repo")
    (repo / "src" / "deep").mkdir(parents=True)
    assert resolve_project({}, [], repo / "src" / "deep", home) == repo


def test_worktree_git_file_counts(tmp_path, home):
    tree = tmp_path / "tree"
    (tree / "src").mkdir(parents=True)
    (tree / ".git").write_text("gitdir: elsewhere")
    assert resolve_project({}, [], tree / "src", home) == tree


def test_precedence(tmp_path, home):
    env, root, cwd = (make_repo(tmp_path / n) for n in ("env", "root", "cwd"))
    assert resolve_project({"TANGENT_PROJECT": str(env)}, [root.as_uri()], cwd, home) == env
    assert resolve_project({}, [root.as_uri()], cwd, home) == root
    assert resolve_project({}, [], cwd, home) == cwd


def test_root_uri_with_space(tmp_path, home):
    repo = make_repo(tmp_path / "my app")
    uri = f"file://{tmp_path}/my%20app"
    assert resolve_project({}, [uri], tmp_path, home) == repo


def test_non_file_root_is_skipped(tmp_path, home):
    repo = make_repo(tmp_path / "repo")
    assert resolve_project({}, ["https://example.com/x"], repo, home) == repo


def test_plain_folder_refused(tmp_path, home):
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(TangentError) as e:
        resolve_project({}, [], plain, home)
    assert all(s in str(e.value) for s in (str(plain), "tangent init", "TANGENT_PROJECT"))
    assert list(plain.iterdir()) == []


def test_plain_folder_allowed_after_init(tmp_path, home):
    plain = tmp_path / "plain"
    (plain / ".tangent").mkdir(parents=True)
    assert resolve_project({}, [], plain, home) == plain


def test_home_repo_refused(home):
    make_repo(home)
    with pytest.raises(TangentError):
        resolve_project({}, [], home, home)


def test_env_allows_plain_folder(tmp_path, home):
    assert resolve_project({"TANGENT_PROJECT": str(tmp_path)}, [], home, home) == tmp_path


def test_env_missing_folder_raises(tmp_path, home):
    missing = tmp_path / "missing"
    with pytest.raises(TangentError, match="TANGENT_PROJECT"):
        resolve_project({"TANGENT_PROJECT": str(missing)}, [], make_repo(tmp_path / "r"), home)
    assert not missing.exists()


def test_data_dir_is_invisible_to_git(tmp_path):
    subprocess.run(["git", "init", "-q", tmp_path], check=True)
    assert open_store(tmp_path).get_branch("b0").title == tmp_path.name
    assert (tmp_path / ".tangent" / "tangent.db").is_file()
    status = subprocess.run(
        ["git", "-C", tmp_path, "status", "--porcelain"],
        capture_output=True, text=True, check=True,
    )
    assert status.stdout == ""


def test_dotfiles_repo_in_home_is_not_the_project(home):
    make_repo(home)
    notes = home / "notes"
    notes.mkdir()
    with pytest.raises(TangentError) as e:
        resolve_project({}, [], notes, home)
    assert str(notes) in str(e.value)
    assert resolve_project({"TANGENT_PROJECT": str(notes)}, [], home, home) == notes
    (notes / ".tangent").mkdir()
    assert resolve_project({}, [], notes, home) == notes
