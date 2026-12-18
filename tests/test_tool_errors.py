"""ToolFeedback: what Percept-1 gets back from a failed voice tool call, and what lands in tool_logs."""

import asyncio
import json
from types import SimpleNamespace

from backend.agent import LiveSessionHost
from backend.app import create_app


def feedback_for(tmp_path):
    from backend.tool_errors import ToolFeedback

    app = create_app(db_path=tmp_path / "test.sqlite3", enable_live_voice=False)
    sid = app.state.store.create_session()["id"]
    runner = app.state.runner
    feedback = ToolFeedback(runner, sid, runner.build_tools(sid))

    def call(name, arguments):
        raw = arguments if isinstance(arguments, str) else json.dumps(arguments)
        result = asyncio.run(feedback.dispatch({"name": name, "arguments": raw}))
        return json.loads(result["output"]) if result["error"] else result

    def error_logs():
        return [(log["tool_name"], log["result_summary"]) for log in app.state.store.list_logs(sid) if log["is_error"]]

    return feedback, call, error_logs


def test_malformed_arguments_are_logged_and_explained(tmp_path):
    _, call, error_logs = feedback_for(tmp_path)
    call("add_item", {"title": "Cache"})

    wrong_type = call("add_item", {"title": "Cache", "kind": 5})
    assert wrong_type["ok"] is False
    assert wrong_type["error"] == "Invalid arguments for add_item. kind: Input should be a valid string (got 5)."
    assert "title: string (required)" in wrong_type["parameters"]
    assert "depends_on: list of string" in wrong_type["parameters"]
    assert wrong_type["items"] == "n1: Cache"
    assert wrong_type["next"].startswith("Retry add_item now")

    missing = call("add_item", {"body": "no title"})
    assert missing["error"] == "Invalid arguments for add_item. title: Field required."
    assert call("connect_items", "{not json")["error"].startswith("Arguments for connect_items must be a JSON object")
    assert "inspect_board" in call("erase_everything", {})["tools"]

    assert [name for name, _ in error_logs()] == ["erase_everything", "connect_items", "add_item", "add_item"]
    assert error_logs()[2][1] == missing["error"]


def test_board_errors_carry_the_valid_options_and_ids(tmp_path):
    _, call, error_logs = feedback_for(tmp_path)
    call("add_item", {"title": "Cache"})

    shapes = json.dumps([{"type": "hexagon", "x": 0, "y": 0}])
    shape = call("add_item", {"title": "Hex", "kind": "sketch", "shapes_json": shapes})
    assert "unknown type 'hexagon'" in shape["error"] and "cylinder" in shape["error"]
    kind = call("add_item", {"title": "Hex", "kind": "hexagon"})["error"]
    assert "kind must be one of" in kind and kind.endswith("'text']. Later calls must not assume this item's id.")

    unknown = call("update_item", {"item_id": "n99", "status": "open"})
    assert unknown["error"].startswith("Unknown item_id 'n99'")
    assert unknown["items"] == "n1: Cache"
    assert [name for name, _ in error_logs()] == ["update_item", "add_item", "add_item"]


def test_retries_are_capped_at_two_per_tool_and_turn(tmp_path):
    feedback, call, _ = feedback_for(tmp_path)
    bad = {"item_id": "n99", "status": "open"}

    def nexts(n, tool="update_item", args=bad):
        return [call(tool, args)["next"] for _ in range(n)]

    first, second, third = nexts(3)
    assert first.startswith("Retry") and second.startswith("Retry")
    assert third.startswith("update_item failed 3 times in a row. Do not retry it.")
    # Other tools keep their own count.
    assert call("connect_items", {"from_id": "n98", "to_id": "n99"})["next"].startswith("Retry")

    # A success, or the user speaking, starts the count over. Percept-1's own speech does not.
    call("add_item", {"title": "Cache"})
    call("update_item", {"item_id": "Cache", "status": "open"})
    assert nexts(1)[0].startswith("Retry")
    nexts(2)
    host = LiveSessionHost(feedback.session_id, "room", [], None, feedback=feedback)
    user, percept = SimpleNamespace(identity=f"user-{feedback.session_id}"), SimpleNamespace(identity="percept-1-abc")
    host._on_active_speakers([percept])
    assert nexts(1)[0].startswith("update_item failed 4 times")
    host._on_active_speakers([user])
    assert nexts(3)[2].startswith("update_item failed 3 times")
    # Percept-1 joining while the user keeps talking is still the same turn.
    host._on_active_speakers([user, percept])
    assert nexts(1)[0].startswith("update_item failed 4 times")
