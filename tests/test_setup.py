import json
import subprocess

import pytest

from offstem.models import OffstemError
from offstem.rules import HOOK_LINE
from offstem.setup import CONFIG_SNIPPETS, init_project

START, END = "<!-- offstem:start -->", "<!-- offstem:end -->"


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / "repo"
    (folder / ".git").mkdir(parents=True)
    return folder


def snapshot(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def hook_commands(repo):
    settings = json.loads((repo / ".claude/settings.local.json").read_text())
    return [h["command"] for g in settings["hooks"]["UserPromptSubmit"] for h in g["hooks"]]


def test_creates_agents_md_when_no_rules_files(repo):
    done = init_project(repo)
    text = (repo / "AGENTS.md").read_text()
    assert text.startswith(START) and text.rstrip().endswith(END) and "offstem_status" in text
    assert (repo / ".offstem").is_dir()
    assert not (repo / "CLAUDE.md").exists() and not (repo / ".cursor").exists()
    assert any("AGENTS.md" in line for line in done)


def test_runs_from_a_subfolder(repo):
    (repo / "src").mkdir()
    init_project(repo / "src")
    assert (repo / "AGENTS.md").exists() and list((repo / "src").iterdir()) == []


def test_updates_only_existing_files(repo):
    (repo / "CLAUDE.md").write_text("# Mine\n")
    init_project(repo)
    assert START in (repo / "CLAUDE.md").read_text()
    assert not (repo / "AGENTS.md").exists()


@pytest.mark.parametrize("original", [b"# Mine\n\nKeep this.", b"# Mine\r\nWindows\r\n", "# Größe\n".encode()])
def test_existing_content_survives(repo, original):
    (repo / "CLAUDE.md").write_bytes(original)
    init_project(repo)
    assert (repo / "CLAUDE.md").read_bytes().startswith(original)


def test_twice_is_same_as_once(repo):
    (repo / "CLAUDE.md").write_text("# Mine\n")
    (repo / ".cursor").mkdir()
    (repo / ".gitignore").write_text("node_modules")
    init_project(repo, claude_hook=True)
    once = snapshot(repo)
    init_project(repo, claude_hook=True)
    assert snapshot(repo) == once
    assert len(hook_commands(repo)) == 1


def test_old_block_is_replaced(repo):
    (repo / "AGENTS.md").write_text(f"before\n{START}\nstale rule\n{END}\nafter\n")
    init_project(repo)
    text = (repo / "AGENTS.md").read_text()
    assert "stale rule" not in text and "CURRENT discussion" in text
    assert text.startswith("before\n") and text.endswith(f"{END}\nafter\n")


@pytest.mark.parametrize("broken", [f"x\n{START}\nmine\n", f"mine\n{END}\n", f"{END}\nmine\n{START}\n"])
def test_half_marker_refused_and_nothing_written(repo, broken):
    (repo / "AGENTS.md").write_text("fine\n")
    (repo / "CLAUDE.md").write_text(broken)
    before = snapshot(repo)
    with pytest.raises(OffstemError, match="CLAUDE.md"):
        init_project(repo, claude_hook=True)
    assert snapshot(repo) == before and not (repo / ".offstem").exists()


def test_cursor_rule_has_frontmatter(repo):
    (repo / ".cursor").mkdir()
    init_project(repo)
    text = (repo / ".cursor/rules/offstem.mdc").read_text()
    assert text.startswith("---\n") and "alwaysApply: true\n---\n" in text and START in text
    assert not (repo / "AGENTS.md").exists()


def test_gitignore(repo):
    (repo / ".gitignore").write_text("node_modules")
    init_project(repo)
    assert (repo / ".gitignore").read_text() == "node_modules\n.offstem/\n"


def test_plain_folder_gets_no_gitignore(tmp_path):
    init_project(tmp_path)
    assert (tmp_path / ".offstem").is_dir() and not (tmp_path / ".gitignore").exists()


def test_hook_merges_with_existing_settings(repo):
    (repo / ".claude").mkdir()
    mine = {"hooks": [{"type": "command", "command": "echo mine"}]}
    (repo / ".claude/settings.local.json").write_text(
        json.dumps({"model": "opus", "hooks": {"UserPromptSubmit": [mine], "Stop": [mine]}})
    )
    init_project(repo, claude_hook=True)
    settings = json.loads((repo / ".claude/settings.local.json").read_text())
    assert settings["model"] == "opus" and settings["hooks"]["Stop"] == [mine]
    assert hook_commands(repo)[0] == "echo mine" and len(hook_commands(repo)) == 2
    assert ".claude/settings.local.json" in (repo / ".gitignore").read_text().splitlines()


@pytest.mark.parametrize("bad", ["{oops", "[]", '{"hooks": []}', '{"hooks": {"UserPromptSubmit": {}}}'])
def test_invalid_settings_json_refused_and_nothing_written(repo, bad):
    (repo / ".claude").mkdir()
    (repo / ".claude/settings.local.json").write_text(bad)
    before = snapshot(repo)
    with pytest.raises(OffstemError, match="settings.local.json"):
        init_project(repo, claude_hook=True)
    assert snapshot(repo) == before


def test_hook_is_opt_in(repo):
    init_project(repo)
    assert not (repo / ".claude").exists()


def test_hook_command_prints_the_reminder_without_offstem_installed(repo):
    init_project(repo, claude_hook=True)
    result = subprocess.run(
        ["/bin/sh", "-c", hook_commands(repo)[0]], env={}, capture_output=True, text=True
    )
    assert result.stdout == HOOK_LINE + "\n"


def test_outdated_hook_is_replaced(repo):
    (repo / ".claude").mkdir()
    old = {"hooks": [{"type": "command", "command": "echo 'Offstem: old wording'"}]}
    (repo / ".claude/settings.local.json").write_text(
        json.dumps({"hooks": {"UserPromptSubmit": [old]}})
    )
    init_project(repo, claude_hook=True)
    assert len(hook_commands(repo)) == 1 and "old wording" not in hook_commands(repo)[0]


def test_commands_do_not_use_the_unregistered_pypi_name():
    assert "uvx offstem" not in CONFIG_SNIPPETS and '["offstem"' not in CONFIG_SNIPPETS
    assert CONFIG_SNIPPETS.count("git+https://github.com/amanraj09/offstem") == 3


def test_dotfiles_repo_in_home_is_left_alone(tmp_path):
    (tmp_path / ".git").mkdir()
    notes = tmp_path / "notes"
    notes.mkdir()
    init_project(notes, home=tmp_path)
    assert (notes / "AGENTS.md").exists() and (notes / ".offstem").is_dir()
    assert sorted(p.name for p in tmp_path.iterdir()) == [".git", ".offstem", "notes"]
    assert [p.name for p in (tmp_path / ".offstem").iterdir()] == ["projects.json"]  # the list only


def test_init_registers(repo, tmp_path):
    from offstem.registry import load

    init_project(repo, home=tmp_path / "home")
    assert load(tmp_path / "home") == [repo.resolve()]


# Projects set up before the rename have Tangent's rules, hook and Cursor file.
OLD_BLOCK = "<!-- tangent:start -->\n## Tangent\n\nold rules, call tangent_status\n<!-- tangent:end -->"


def test_rules_from_before_the_rename_are_replaced(repo):
    (repo / "AGENTS.md").write_text(f"# Mine\n\n{OLD_BLOCK}\n\nMore of mine\n")
    init_project(repo)
    text = (repo / "AGENTS.md").read_text()
    assert "tangent:" not in text and "tangent_status" not in text
    assert text.count(START) == 1 and text.startswith("# Mine") and "More of mine" in text


def test_hook_from_before_the_rename_is_replaced(repo):
    (repo / ".claude").mkdir()
    old = {"hooks": [{"type": "command", "command": "echo 'Tangent: check whether'"}]}
    (repo / ".claude/settings.local.json").write_text(json.dumps({"hooks": {"UserPromptSubmit": [old]}}))
    init_project(repo, claude_hook=True)
    assert hook_commands(repo) == [f"echo '{HOOK_LINE}'"]


def test_cursor_rule_from_before_the_rename_is_moved(repo):
    rules = repo / ".cursor/rules"
    rules.mkdir(parents=True)
    old_front = "---\ndescription: Record discussion branches with Tangent\nalwaysApply: true\n---\n"
    (rules / "tangent.mdc").write_text(f"{old_front}{OLD_BLOCK}\nMy own line\n")
    init_project(repo)
    assert not (rules / "tangent.mdc").exists()
    text = (rules / "offstem.mdc").read_text()
    assert "Tangent" not in text and START in text and "My own line" in text
