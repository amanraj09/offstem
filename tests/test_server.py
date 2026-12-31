import pytest
from mcp import Client
from mcp.types import ErrorData, Implementation, ListRootsResult, Root

from tangent_mcp.project import open_store
from tangent_mcp.registry import load, register
from tangent_mcp.rules import SERVER_INSTRUCTIONS
from tangent_mcp.server import build_server

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def home(tmp_path):
    folder = tmp_path / "home"
    folder.mkdir()
    return folder


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / "repo"
    (folder / ".git").mkdir(parents=True)
    return folder


@pytest.fixture
def plain(tmp_path):
    folder = tmp_path / "plain"
    folder.mkdir()
    return folder


def connect(folder, home, **options):
    options.setdefault("client_info", Implementation(name="cursor", version="1"))
    return Client(build_server({}, folder, home), **options)


async def call(client, tool, **args):
    result = await client.call_tool(tool, args)
    text = result.content[0].text
    assert not result.is_error, text
    return text


async def test_start_branch_footer(repo, home):
    async with connect(repo, home) as c:
        text = await call(c, "start_branch", title="Caching", short_summary="Redis or memory")
    assert text.endswith('\n\nTangent · repo · current: "Caching" (b1, open)')


async def test_lists_exactly_eight_tools(repo, home):
    async with connect(repo, home) as c:
        names = {t.name for t in (await c.list_tools()).tools}
    assert names == {
        "tangent_status", "start_branch", "switch_branch", "close_branch",
        "add_note", "get_branch", "find_branches", "offer_options",
    }


async def test_every_tool_result_has_footer(repo, home):
    calls = [
        ("tangent_status", {}),
        ("start_branch", {"title": "A", "short_summary": "a"}),
        ("add_note", {"text": "n"}),
        ("get_branch", {"branch_id": "b1"}),
        ("find_branches", {"query": "a"}),
        ("close_branch", {"summary": "s", "conclusion": "c", "status": "parked"}),
        ("switch_branch", {"branch_id": "b1"}),
    ]
    async with connect(repo, home) as c:
        for tool, args in calls:
            last = (await call(c, tool, **args)).splitlines()[-1]
            assert last.startswith("Tangent · repo · current: "), tool


async def test_results_are_not_sent_twice(repo, home):
    async with connect(repo, home) as c:
        assert (await c.call_tool("tangent_status", {})).structured_content is None


@pytest.mark.parametrize("mode", ["auto", "legacy"])
async def test_agent_name_recorded(repo, home, mode):
    async with connect(repo, home, mode=mode) as c:
        await call(c, "start_branch", title="A", short_summary="a")
    assert open_store(repo).get_branch("b1").created_by_agent == "cursor"


async def test_start_branch_with_parent(repo, home):
    async with connect(repo, home) as c:
        await call(c, "start_branch", title="A", short_summary="a")
        await call(c, "start_branch", title="B", short_summary="b", parent_id="b0")
    assert open_store(repo).get_branch("b2").parent_id == "b0"


async def test_close_then_footer_shows_parent(repo, home):
    async with connect(repo, home) as c:
        await call(c, "start_branch", title="A", short_summary="a")
        text = await call(c, "close_branch", summary="s", conclusion="c", status="concluded")
    assert text.endswith('current: "repo" (b0, open)')


async def test_get_branch_shows_notes_and_parent(repo, home):
    async with connect(repo, home) as c:
        await call(c, "start_branch", title="A", short_summary="a")
        await call(c, "add_note", text="TTL matters")
        text = await call(c, "get_branch", branch_id="b1")
    assert "TTL matters" in text and "Parent: b0 [open] repo" in text


async def test_resume_across_sessions(repo, home):
    async with connect(repo, home) as c:
        await call(c, "start_branch", title="Caching", short_summary="Redis")
        await call(c, "close_branch", summary="s", conclusion="later", status="parked")
    async with connect(repo, home) as c:
        status = await call(c, "tangent_status")
        assert "b1 [parked] Caching" in status and '"repo" (b0, open)' in status
        assert (await call(c, "switch_branch", branch_id="b1")).endswith('"Caching" (b1, open)')


async def test_concluded_branch_found_by_find_not_status(repo, home):
    async with connect(repo, home) as c:
        await call(c, "start_branch", title="Caching", short_summary="Redis")
        await call(c, "close_branch", summary="s", conclusion="c", status="concluded")
        assert "Caching" not in await call(c, "tangent_status")
        assert "b1 [concluded] Caching" in await call(c, "find_branches", query="caching")


async def test_unusable_folder_is_tool_error(plain, home):
    async with connect(plain, home) as c:
        result = await c.call_tool("tangent_status", {})
        assert result.is_error and "tangent init" in result.content[0].text
        (plain / ".tangent").mkdir()  # the user runs `tangent init`
        await call(c, "tangent_status")


async def test_unknown_branch_is_tool_error(repo, home):
    async with connect(repo, home) as c:
        result = await c.call_tool("switch_branch", {"branch_id": "b99"})
    assert result.is_error and "b99" in result.content[0].text


async def test_close_rejects_open_status(repo, home):
    async with connect(repo, home) as c:
        await call(c, "start_branch", title="A", short_summary="a")
        args = {"summary": "s", "conclusion": "c", "status": "open"}
        assert (await c.call_tool("close_branch", args)).is_error


@pytest.mark.parametrize("mode", ["auto", "legacy"])
async def test_uses_client_roots(repo, plain, home, mode):
    async def roots(_context):
        return ListRootsResult(roots=[Root(uri=repo.as_uri())])

    async with connect(plain, home, mode=mode, list_roots_callback=roots) as c:
        await call(c, "start_branch", title="A", short_summary="a")
        await call(c, "start_branch", title="B", short_summary="b")
    assert [b.title for b in open_store(repo).all_branches()] == ["repo", "A", "B"]
    assert list(plain.iterdir()) == []


async def test_context_budget(repo, home):
    async with connect(repo, home) as c:
        tools = (await c.list_tools()).tools
    size = sum(len(t.model_dump_json(by_alias=True, exclude_none=True)) for t in tools)
    assert size + len(SERVER_INSTRUCTIONS) < 8000


async def test_agent_receives_the_rules(repo, home):
    async with connect(repo, home) as c:
        assert c.instructions == SERVER_INSTRUCTIONS


async def test_switching_back_shows_what_was_recorded(repo, home):
    async with connect(repo, home) as c:
        await call(c, "start_branch", title="Caching", short_summary="Redis")
        await call(c, "add_note", text="TTL matters")
        await call(c, "close_branch", summary="Compared both.", conclusion="Redis wins.", status="parked")
        text = await call(c, "switch_branch", branch_id="b1")
    assert all(part in text for part in ("Compared both.", "Redis wins.", "TTL matters"))


async def test_failing_roots_request_falls_back_to_cwd(repo, home):
    async def roots(_context):
        return ErrorData(code=-32603, message="no folder open")

    async with connect(repo, home, mode="legacy", list_roots_callback=roots) as c:
        assert '"repo" (b0, open)' in await call(c, "tangent_status")


@pytest.fixture
def other(tmp_path, home):
    folder = tmp_path / "other"
    (folder / ".git").mkdir(parents=True)
    open_store(folder)
    register(home, folder)
    return folder


def titles(folder):
    return [b.title for b in open_store(folder).all_branches()[1:]]


async def test_chat_registers_its_project(repo, home):
    async with connect(repo, home) as c:
        await call(c, "tangent_status")
    assert load(home) == [repo.resolve()]


async def test_project_param_records_elsewhere(repo, other, home):
    async with connect(repo, home) as c:
        text = await call(c, "start_branch", title="B topic", short_summary="b", project="other")
        assert '· other · current: "B topic"' in text
        await call(c, "start_branch", title="Still B", short_summary="b")  # stays in other
    assert titles(other) == ["B topic", "Still B"] and titles(repo) == []


async def test_place_kept_per_project(repo, other, home):
    async with connect(repo, home) as c:
        await call(c, "start_branch", title="A topic", short_summary="a")
        await call(c, "start_branch", title="B topic", short_summary="b", project="other")
        text = await call(c, "tangent_status", project="repo")
    assert text.endswith('Tangent · repo · current: "A topic" (b1, open)')


async def test_unknown_project_is_error(repo, other, tmp_path, home):
    (tmp_path / "bare").mkdir()
    register(home, tmp_path / "bare")  # listed, but not set up
    async with connect(repo, home) as c:
        await call(c, "tangent_status")
        for name in ("nope", "bare"):
            result = await c.call_tool("start_branch", {"title": "X", "short_summary": "x", "project": name})
            assert result.is_error and "repo" in result.content[0].text and "other" in result.content[0].text
    assert titles(repo) == [] and titles(other) == [] and not (tmp_path / "bare" / ".tangent").exists()


async def test_status_lists_other_projects(repo, other, home):
    async with connect(repo, home) as c:
        text = await call(c, "tangent_status")
    assert "Other projects (pass project to record there): other" in text


async def test_rules_explain_projects(repo, home):
    async with connect(repo, home) as c:
        assert "pass project" in c.instructions


@pytest.fixture
def broken(tmp_path, home):
    """Two listed projects nobody can write to or read: one read-only, one corrupt."""
    locked = tmp_path / "locked"
    (locked / ".git").mkdir(parents=True)
    open_store(locked)  # created normally, then locked
    corrupt = tmp_path / "corrupt"
    (corrupt / ".tangent").mkdir(parents=True)
    (corrupt / ".tangent" / "tangent.db").write_bytes(b"not a database" * 100)
    for folder in (locked, corrupt):
        register(home, folder)
    data = locked / ".tangent"
    for path in (*data.iterdir(), data):
        path.chmod(0o500 if path.is_dir() else 0o400)
    yield locked, corrupt
    for path in (data, *data.iterdir()):
        path.chmod(0o700)


async def test_one_broken_project_doesnt_break_status(repo, other, broken, home):
    async with connect(repo, home) as c:
        text = await call(c, "tangent_status")
    # The read-only one can still be read; the corrupt one is left out.
    assert "Other projects (pass project to record there): locked, other" in text


async def test_database_error_is_tool_error(repo, broken, home):
    async with connect(repo, home) as c:
        await call(c, "tangent_status")
        result = await c.call_tool("tangent_status", {"project": "locked"})
    assert result.is_error and "locked" in result.content[0].text


async def test_offer_options_tool(repo, home):
    async with connect(repo, home) as c:
        await call(c, "start_branch", title="Storage", short_summary="s")
        text = await call(c, "offer_options", question="Which database?", options=["SQLite", "Postgres"])
    assert "b2 [open] question: Which database?" in text and "b3 [untried] SQLite" in text
    assert text.endswith('current: "Which database?" (b2, open) · path: Storage')


async def test_closing_option_reports_back(repo, home):
    async with connect(repo, home) as c:
        await call(c, "offer_options", question="Which database?", options=["SQLite", "Postgres"])
        await call(c, "switch_branch", branch_id="b2")
        text = await call(c, "close_branch", summary="s", conclusion="Fine", status="concluded")
    assert 'Back at question b1 "Which database?". Tried: SQLite (concluded). Untried: Postgres.' in text


async def test_status_lists_unfinished_questions(repo, home):
    async with connect(repo, home) as c:
        await call(c, "offer_options", question="Which database?", options=["SQLite", "Postgres"])
        await call(c, "close_branch", summary="s", conclusion="later", status="parked")
        text = await call(c, "tangent_status")
    assert "b1 [parked] Which database? — untried: SQLite, Postgres" in text
    assert "b2 [untried]" not in text.split("Questions with untried options:")[0]


async def test_rules_mention_offer_options(repo, home):
    async with connect(repo, home) as c:
        assert "offer_options" in c.instructions and "where they were" in c.instructions
        assert "Options mentioned but never explored are a note" not in c.instructions
