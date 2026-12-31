import subprocess

import pytest

from offstem.models import OffstemError
from offstem.project import open_store, resolve_project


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
    assert resolve_project({"OFFSTEM_PROJECT": str(env)}, [root.as_uri()], cwd, home) == env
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
    with pytest.raises(OffstemError) as e:
        resolve_project({}, [], plain, home)
    assert all(s in str(e.value) for s in (str(plain), "offstem init", "OFFSTEM_PROJECT"))
    assert list(plain.iterdir()) == []


def test_plain_folder_allowed_after_init(tmp_path, home):
    plain = tmp_path / "plain"
    (plain / ".offstem").mkdir(parents=True)
    assert resolve_project({}, [], plain, home) == plain


def test_home_repo_refused(home):
    make_repo(home)
    with pytest.raises(OffstemError):
        resolve_project({}, [], home, home)


def test_env_allows_plain_folder(tmp_path, home):
    assert resolve_project({"OFFSTEM_PROJECT": str(tmp_path)}, [], home, home) == tmp_path


def test_env_missing_folder_raises(tmp_path, home):
    missing = tmp_path / "missing"
    with pytest.raises(OffstemError, match="OFFSTEM_PROJECT"):
        resolve_project({"OFFSTEM_PROJECT": str(missing)}, [], make_repo(tmp_path / "r"), home)
    assert not missing.exists()


def test_data_dir_is_invisible_to_git(tmp_path):
    subprocess.run(["git", "init", "-q", tmp_path], check=True)
    assert open_store(tmp_path).get_branch("b0").title == tmp_path.name
    assert (tmp_path / ".offstem" / "offstem.db").is_file()
    status = subprocess.run(
        ["git", "-C", tmp_path, "status", "--porcelain"],
        capture_output=True, text=True, check=True,
    )
    assert status.stdout == ""


def test_dotfiles_repo_in_home_is_not_the_project(home):
    make_repo(home)
    notes = home / "notes"
    notes.mkdir()
    with pytest.raises(OffstemError) as e:
        resolve_project({}, [], notes, home)
    assert str(notes) in str(e.value)
    assert resolve_project({"OFFSTEM_PROJECT": str(notes)}, [], home, home) == notes
    (notes / ".offstem").mkdir()
    assert resolve_project({}, [], notes, home) == notes


# Projects set up before the rename keep their data in .tangent/tangent.db.

def old_project(folder):
    from offstem.store import Store

    (folder / ".tangent").mkdir(parents=True)
    store = Store(folder / ".tangent" / "tangent.db", folder.name)
    store.ensure_session("s1", "claude-code")
    store.start_branch("s1", "From before the rename", "s")
    return folder


def test_old_data_folder_is_still_used(tmp_path):
    from offstem.project import peek_store
    from offstem.registry import is_usable

    folder = old_project(tmp_path / "old")
    assert [b.title for b in open_store(folder).unfinished()] == ["From before the rename"]
    assert [b.title for b in peek_store(folder).unfinished()] == ["From before the rename"]
    assert is_usable(folder) and not (folder / ".offstem").exists()


def test_old_data_folder_counts_as_set_up(tmp_path, home):
    folder = old_project(tmp_path / "plain")
    assert resolve_project({}, [], folder, home) == folder


def test_old_environment_variable_still_works(tmp_path, home):
    chosen = make_repo(tmp_path / "chosen")
    assert resolve_project({"TANGENT_PROJECT": str(chosen)}, [], tmp_path, home) == chosen
