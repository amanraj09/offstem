import subprocess
import sys

import pytest
from mcp import Client, StdioServerParameters

from tangent_mcp import cli
from tangent_mcp.project import open_store


@pytest.fixture
def repo(tmp_path, monkeypatch):
    folder = tmp_path / "repo"
    (folder / ".git").mkdir(parents=True)
    monkeypatch.chdir(folder)
    monkeypatch.delenv("TANGENT_PROJECT", raising=False)
    return folder


def test_hook_prints_one_line(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["hook"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Tangent: ") and out.count("\n") == 1
    assert list(tmp_path.iterdir()) == []


def test_init_reports_and_prints_snippets(repo, capsys):
    assert cli.main(["init"]) == 0
    out = capsys.readouterr().out
    assert "AGENTS.md" in out and "claude mcp add" in out
    assert not (repo / ".claude").exists()


def test_init_with_hook(repo):
    assert cli.main(["init", "--claude-hook"]) == 0
    assert (repo / ".claude/settings.local.json").exists()


def test_errors_go_to_stderr(repo, capsys):
    (repo / "AGENTS.md").write_text("<!-- tangent:start -->")
    assert cli.main(["init"]) == 1
    captured = capsys.readouterr()
    assert "AGENTS.md" in captured.err and captured.out == ""


def test_ui_without_database(repo, capsys):
    assert cli.main(["ui", "."]) == 1
    assert "othing has been recorded" in capsys.readouterr().err
    assert [p.name for p in repo.iterdir()] == [".git"]


def test_ui_missing_path(repo, capsys):
    assert cli.main(["ui", "nowhere"]) == 1
    assert "nowhere" in capsys.readouterr().err


@pytest.mark.parametrize("missing", ["streamlit", "streamlit_flow"])
def test_ui_without_streamlit(repo, capsys, monkeypatch, missing):
    open_store(repo)
    monkeypatch.setattr(cli, "find_spec", lambda name: None if name == missing else object())
    assert cli.main(["ui"]) == 1
    assert "uvx --from 'tangent-mcp[ui] @ git+https://github.com/amanraj09/tangent' tangent ui" in capsys.readouterr().err


def test_ui_command_is_local_and_private(repo, tmp_path, monkeypatch):
    open_store(repo)
    monkeypatch.chdir(tmp_path)
    started = []
    monkeypatch.setattr(subprocess, "call", lambda argv: started.append(argv) or 0)
    assert cli.main(["ui", "repo"]) == 0
    argv = started[0]
    assert argv[:4] == [sys.executable, "-m", "streamlit", "run"]
    assert argv[4].endswith("ui/app.py")
    options = argv[5 : argv.index("--")]
    assert dict(zip(options[::2], options[1::2])) == {
        "--server.address": "localhost",
        "--server.showEmailPrompt": "false",
        "--browser.gatherUsageStats": "false",
        "--theme.base": "light",
        "--theme.primaryColor": "#2563eb",
        "--theme.baseFontSize": "17",
        "--client.toolbarMode": "minimal",
    }
    assert argv[argv.index("--") + 1 :] == [str(repo)]


def test_ui_without_path_opens_overview(repo, monkeypatch):
    started = []
    monkeypatch.setattr(subprocess, "call", lambda argv: started.append(argv) or 0)
    assert cli.main(["ui"]) == 0
    assert started[0][-1] == "--"


def test_ui_given_path_beats_env(repo, tmp_path, monkeypatch):
    open_store(repo)
    monkeypatch.setenv("TANGENT_PROJECT", str(tmp_path))
    started = []
    monkeypatch.setattr(subprocess, "call", lambda argv: started.append(argv) or 0)
    assert cli.main(["ui", str(repo)]) == 0
    assert started[0][-1] == str(repo)


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_serve_over_real_stdio(repo, anyio_backend):
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "tangent_mcp.cli", "serve"], cwd=repo
    )
    async with Client(server) as c:
        result = await c.call_tool("tangent_status", {})
    assert not result.is_error and '"repo" (b0, open)' in result.content[0].text
    assert (repo / ".tangent" / "tangent.db").exists()
