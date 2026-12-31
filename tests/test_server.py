import pytest
from mcp import Client
from mcp.types import ErrorData, Implementation, ListRootsResult, Root

from tangent_mcp.project import open_store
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
    assert text.endswith('\n\nTangent · current: "Caching" (b1, open)')


async def test_lists_exactly_seven_tools(repo, home):
    async with connect(repo, home) as c:
        names = {t.name for t in (await c.list_tools()).tools}
    assert names == {
        "tangent_status", "start_branch", "switch_branch", "close_branch",
        "add_note", "get_branch", "find_branches",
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
            assert last.startswith("Tangent · current: "), tool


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
