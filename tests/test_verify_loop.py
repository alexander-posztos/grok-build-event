"""The draw and verify loop: the per-turn step cap and the post-render screen status in agent tool results."""

import asyncio
import json

import pytest
from livekit.plugins.mazed._tools import run_tool

from backend.agent import AuditedToolRunner
from backend.board import BoardService
from backend.db import Store
from backend.tools import inspect_board


def make_runner(tmp_path, browser=None, name="board"):
    store = Store(db_path=tmp_path / f"{name}.sqlite3")

    # Stands in for the WebSocket broadcast. browser(runner, entry) plays the page answering it.
    async def on_board_changed(session_id, entry, result, before):
        if browser:
            asyncio.get_running_loop().call_soon(browser, runner, entry)
        return 1 if browser else 0

    runner = AuditedToolRunner(store, BoardService(store), None, on_board_changed=on_board_changed)
    session_id = store.create_session()["id"]
    tools = runner.build_tools(session_id)

    async def call(name, **args):
        return await run_tool(tools, {"name": name, "arguments": json.dumps(args)})

    return runner, session_id, call


@pytest.fixture
def clock(monkeypatch):
    """A fake monotonic clock, so each test decides which calls fall into one round."""
    now = [0.0]
    monkeypatch.setattr("backend.verify_loop.time.monotonic", lambda: now[0])
    return now


def test_agent_calls_stop_at_eight_per_turn_and_restart_when_the_user_speaks(tmp_path, clock):
    runner, sid, call = make_runner(tmp_path)

    async def scenario():
        for i in range(8):
            clock[0] += 1
            assert not (await call("add_item", title=f"Box {i}"))["error"]
        clock[0] += 1
        capped = await call("add_item", title="Box 8")
        assert capped["error"] and capped["output"].startswith("Step limit reached.")
        # The capped call never reached the board.
        assert len(runner.store.list_items(sid)) == 8
        runner.verify.user_turn(sid)
        assert not (await call("add_item", title="Box 8"))["error"]

    asyncio.run(scenario())
    # Direct HTTP calls (the sample button, drive.mjs) are not agent steps.
    for i in range(10):
        asyncio.run(runner.run(sid, "inspect_board", {}, lambda: inspect_board.operate(runner.board, sid), agent=False))


def test_parallel_calls_share_one_step(tmp_path, clock):
    def browser(runner, entry):
        runner.verify.report(entry["session_id"], entry["id"], {})

    runner, sid, call = make_runner(tmp_path, browser)

    async def scenario():
        rounds = []
        for r in range(8):
            clock[0] += 1
            rounds.append(await asyncio.gather(*(call("add_item", title=f"Box {r}.{i}") for i in range(3))))
        assert not any(result["error"] for batch in rounds for result in batch)
        assert [json.loads(batch[0]["output"])["screen"]["steps_left"] for batch in rounds] == list(range(7, -1, -1))
        # A ninth round is refused.
        clock[0] += 1
        assert (await call("inspect_board"))["error"]

    asyncio.run(scenario())


def test_tool_result_carries_the_browser_layout_report(tmp_path):
    def browser(runner, entry):
        runner.verify.report(entry["session_id"], entry["id"], {"overlaps": [["n1", "n2"]], "clipped": [], "failed": [["n2", "Parse error"]], "boxes": {"n2": [0, 0, 10, 10]}})

    _, _, call = make_runner(tmp_path, browser)
    screen = json.loads(asyncio.run(call("add_item", title="Vote"))["output"])["screen"]
    assert screen["overlaps"] == [["n1", "n2"]]
    assert screen["failed"] == [["n2", "Parse error"]]
    assert "clipped" not in screen
    assert "Fix" in screen["next"] and screen["steps_left"] == 7
    assert screen["boxes"] == {"n2": [0, 0, 10, 10]}


def test_a_clean_render_invites_the_next_step(tmp_path):
    _, _, call = make_runner(tmp_path, lambda runner, entry: runner.verify.report(entry["session_id"], entry["id"], {"overlaps": []}))
    screen = json.loads(asyncio.run(call("add_item", title="Vote"))["output"])["screen"]
    assert set(screen) == {"next", "steps_left"} and "next tool call" in screen["next"]


def test_user_barge_in_ends_the_wait_and_a_silent_browser_adds_no_status(tmp_path):
    runner, sid, call = make_runner(tmp_path, lambda runner, entry: runner.verify.user_turn(sid))
    screen = json.loads(asyncio.run(call("add_item", title="Vote"))["output"])["screen"]
    assert "Stop" in screen["next"]

    runner, _, call = make_runner(tmp_path, lambda runner, entry: None, name="silent")
    runner.verify.timeout = 0.05
    assert "screen" not in json.loads(asyncio.run(call("add_item", title="Vote"))["output"])
    assert runner.verify.pending == {}


def test_a_capped_call_tells_percept_to_stop_and_mute_all_restarts_the_budget(tmp_path, clock):
    from backend.agent import LiveSessionHost
    from backend.tool_errors import ToolFeedback

    runner, sid, _ = make_runner(tmp_path)
    feedback = ToolFeedback(runner, sid, runner.build_tools(sid))

    def call():
        clock[0] += 1
        return asyncio.run(feedback.dispatch({"name": "inspect_board", "arguments": "{}"}))

    for _ in range(8):
        assert not call()["error"]
    capped = json.loads(call()["output"])
    assert capped["next"].startswith("Stop calling tools")
    asyncio.run(LiveSessionHost(sid, "room", [], None, feedback=feedback).set_paused(True))
    assert not call()["error"]
