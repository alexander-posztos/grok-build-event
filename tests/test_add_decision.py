"""add_decision: the question fans out to every option, never through the first one."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from livekit.plugins.mazed._tools import run_tool

from backend.app import create_app
from backend.board import BoardError
from backend.tools import add_decision, add_item, connect_items


@pytest.fixture
def board(tmp_path):
    app = create_app(db_path=tmp_path / "test.sqlite3", enable_live_voice=False)
    sid = TestClient(app).post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]
    return app, app.state.board, sid


def arrows(board, sid):
    return {(e["from_id"], e["to_id"]) for e in board.store.list_edges(sid)}


def items_id(board, sid, title):
    return titled(board, sid)[title]["id"]


def titled(board, sid):
    return {it["title"]: it for it in board.store.list_items(sid)}


def test_new_question_fans_out_to_options_drawn_before_it(board):
    app, board, sid = board
    # Recording 02:35: the options were drawn first and the question came last.
    tracker = add_item.operate(board, sid, title="Portfolio Tracker", kind="option", status="open")["item"]["id"]
    wallet = add_item.operate(board, sid, title="Secure Wallet", kind="option", status="open")["item"]["id"]

    result = add_decision.operate(board, sid, "Core Focus?", [tracker, "Secure Wallet", "Trading Bot"])

    items = titled(board, sid)
    question = items["Core Focus?"]
    bot = items["Trading Bot"]
    assert (question["kind"], question["status"]) == ("diamond", "open")
    assert [it["id"] for it in result["options"]] == [tracker, wallet, bot["id"]]
    assert bot["kind"] == "option" and bot["near_id"] == question["id"]
    assert sorted((e["from_id"], e["to_id"]) for e in board.store.list_edges(sid)) == sorted(
        (question["id"], it) for it in (tracker, wallet, bot["id"])
    )
    assert not any(e["is_dependency"] for e in board.store.list_edges(sid))


def test_existing_decision_chained_from_its_first_option_is_redrawn(board):
    app, board, sid = board
    strategies = ["Trend Following", "Sentiment Analysis", "Arbitrage", "Mean Reversion"]
    for title in strategies:
        add_item.operate(board, sid, title=title, kind="option", status="open")
    add_item.operate(board, sid, title="Bot Strategy?", kind="diamond", status="open")
    add_item.operate(board, sid, title="Exchange API")
    # Recording 03:19: the first strategy pointed at its siblings and at the question.
    for target in strategies[1:] + ["Bot Strategy?"]:
        connect_items.operate(board, sid, "Trend Following", target)
    connect_items.operate(board, sid, "Arbitrage", "Exchange API")
    # A doubled arrow from the question collapses to one and keeps its label.
    for _ in range(2):
        board.store.add_edge(sid, items_id(board, sid, "Bot Strategy?"), items_id(board, sid, "Arbitrage"), "fast")

    result = add_decision.operate(board, sid, "Bot Strategy?", strategies)

    items = titled(board, sid)
    question = items["Bot Strategy?"]["id"]
    assert len(items) == 6
    assert arrows(board, sid) == {(question, items[t]["id"]) for t in strategies} | {
        (items["Arbitrage"]["id"], items["Exchange API"]["id"])
    }
    assert len(result["removed_edges"]) == 4 and len(board.store.list_edges(sid)) == 5
    assert [e["label"] for e in board.store.list_edges(sid) if e["to_id"] == items["Arbitrage"]["id"]] == ["fast"]
    # Calling it again changes nothing.
    add_decision.operate(board, sid, "Bot Strategy?", strategies)
    assert len(board.store.list_edges(sid)) == 5


def test_bad_calls_leave_the_board_untouched(board):
    app, board, sid = board
    add_item.operate(board, sid, title="Database?", kind="diamond")
    add_item.operate(board, sid, title="SQLite", kind="option")
    add_item.operate(board, sid, title="SQLite", kind="option")
    before = board.store.get_board(sid)
    for question, options in [
        ("Database?", ["Postgres"]),
        ("Database?", ["Postgres", "postgres"]),
        ("Database?", ["Database?", "Postgres"]),
        ("Database?", ["Postgres", "n9"]),
        ("Database?", ["Postgres", "SQLite"]),
        ("Hosting?", ["hosting?", "Fly"]),
    ]:
        with pytest.raises(BoardError):
            add_decision.operate(board, sid, question, options)
    assert board.store.get_board(sid) == before


def test_voice_tool_runs_through_the_runner(board):
    app, board, sid = board
    tools = app.state.runner.build_tools(sid)
    args = json.dumps({"question": "Hosting?", "options": ["Fly", "Render"]})
    result = json.loads(asyncio.run(run_tool(tools, {"name": "add_decision", "arguments": args}))["output"])
    assert result["question"]["title"] == "Hosting?" and len(result["edges"]) == 2
    assert board.store.list_logs(sid)[0]["result_summary"].startswith("Decision n1 (Hosting?)")
