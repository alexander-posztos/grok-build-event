"""Focused tests for FastAPI backend, SQLite store, dependency ripple, and Mazed tools."""

import asyncio
import json

from fastapi.testclient import TestClient
from livekit.plugins.mazed._tools import run_tool, tool_schemas

from backend.agent import board_snapshot
from backend.app import affected_item_ids, create_app
from backend.tools import add_item, draw_freehand, inspect_board


def make_client(tmp_path):
    app = create_app(db_path=tmp_path / "test.sqlite3", enable_live_voice=False)
    return TestClient(app), app


def test_session_board_ripple_audit_and_export(tmp_path):
    client, _ = make_client(tmp_path)

    res = client.post("/api/sessions", json={"title": "Q3 Roadmap", "connect_voice": False})
    assert res.status_code == 200
    session_id = res.json()["session"]["id"]

    # Add an AI assumption, two transitive dependents, and one unrelated settled item.
    r1 = client.post(
        f"/api/sessions/{session_id}/tools/add_item",
        json={"args": {"title": "Live group vote", "status": "assumed"}},
    )
    assert r1.status_code == 200
    n1 = r1.json()["result"]["item"]["id"]

    r2 = client.post(
        f"/api/sessions/{session_id}/tools/add_item",
        json={
            "args": {
                "title": "30-min voting block",
                "status": "assumed",
                "depends_on": [n1],
            }
        },
    )
    n2 = r2.json()["result"]["item"]["id"]

    r3 = client.post(
        f"/api/sessions/{session_id}/tools/add_item",
        json={
            "args": {
                "title": "Final tie-breaker rule",
                "status": "open",
                "recommendation": "Use anonymous ranking",
                "flip_condition": "if team size is under 4",
                "depends_on": [n2],
            }
        },
    )
    n3 = r3.json()["result"]["item"]["id"]

    r4 = client.post(
        f"/api/sessions/{session_id}/tools/add_item",
        json={"args": {"title": "Book room for Tuesday", "status": "settled"}},
    )
    n4 = r4.json()["result"]["item"]["id"]

    flag = client.post(
        f"/api/sessions/{session_id}/tools/update_item",
        json={"args": {"item_id": n2, "status": "flagged"}},
    )
    assert flag.status_code == 200

    # Audit log captures every tool call with latency_ms.
    logs = client.get(f"/api/sessions/{session_id}/logs").json()["logs"]
    assert len(logs) == 5
    assert logs[0]["tool_name"] == "update_item"
    assert logs[0]["latency_ms"] >= 0
    assert logs[0]["is_error"] is False

    # Markdown export groups settled, open, flagged, and assumed items.
    md = client.get(f"/api/sessions/{session_id}/export")
    assert md.status_code == 200
    text = md.text
    assert "# Q3 Roadmap" in text
    assert "## Decided" in text
    assert "Book room for Tuesday" in text
    assert "## Needs Review" in text
    assert "30-min voting block" in text
    assert "Use anonymous ranking (flips if team size is under 4)" in text

    # The removed struck status is rejected; unknown deps fail cleanly.
    bad_strike = client.post(
        f"/api/sessions/{session_id}/tools/update_item",
        json={"args": {"item_id": n4, "status": "struck"}},
    )
    assert bad_strike.status_code == 400

    bad_dep = client.post(
        f"/api/sessions/{session_id}/tools/add_item",
        json={"args": {"title": "Orphan dep", "depends_on": ["n999"]}},
    )
    assert bad_dep.status_code == 400


def test_sketch_shapes_validation_and_roundtrip(tmp_path):
    client, _ = make_client(tmp_path)
    session_id = client.post(
        "/api/sessions", json={"title": "Sketches", "connect_voice": False}
    ).json()["session"]["id"]

    two_circles = [
        {"type": "ellipse", "x": 0, "y": 0, "width": 80, "height": 80},
        {"type": "ellipse", "x": 120, "y": 0, "width": 80, "height": 80},
    ]
    res = client.post(
        f"/api/sessions/{session_id}/tools/add_item",
        json={"args": {"title": "Two circles", "kind": "sketch", "shapes": two_circles}},
    )
    assert res.status_code == 200
    item = res.json()["result"]["item"]
    assert item["shapes"] == two_circles

    # Shapes survive a board read, so the frontend can render native elements.
    board = client.get(f"/api/sessions/{session_id}").json()["board"]
    assert board["items"][0]["shapes"] == two_circles

    # Architecture-style sketch with labeled boxes and arrows.
    arch = [
        {"type": "rectangle", "x": 0, "y": 0, "width": 140, "height": 60, "label": "UI"},
        {"type": "rectangle", "x": 220, "y": 0, "width": 140, "height": 60, "label": "API"},
        {"type": "arrow", "x1": 140, "y1": 30, "x2": 220, "y2": 30, "label": "REST"},
        {"type": "text", "x": 0, "y": 100, "text": "v1 architecture"},
    ]
    res = client.post(
        f"/api/sessions/{session_id}/tools/add_item",
        json={"args": {"title": "Architecture", "kind": "sketch", "shapes": arch}},
    )
    assert res.status_code == 200

    # A sketch without shapes, an unknown shape type, and shapes on a card all fail.
    for bad_args in (
        {"title": "Empty sketch", "kind": "sketch"},
        {"title": "Bad type", "kind": "sketch", "shapes": [{"type": "blob", "x": 0, "y": 0}]},
        {"title": "Missing coords", "kind": "sketch", "shapes": [{"type": "arrow", "x1": 0}]},
        {"title": "Card with shapes", "kind": "card", "shapes": two_circles},
    ):
        bad = client.post(
            f"/api/sessions/{session_id}/tools/add_item", json={"args": bad_args}
        )
        assert bad.status_code == 400, bad_args


def test_native_shape_kinds_lines_and_frames(tmp_path):
    client, _ = make_client(tmp_path)
    sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]

    def add(**args):
        return client.post(f"/api/sessions/{sid}/tools/add_item", json={"args": args})

    # Every native kind is stored under its own name, and the old "card" becomes a rectangle.
    kinds = ["rectangle", "ellipse", "diamond", "text", "bullet_list", "note", "line"]
    for kind in kinds:
        assert add(title=kind, kind=kind).json()["result"]["item"]["kind"] == kind
    assert add(title="Old card", kind="card").json()["result"]["item"]["kind"] == "rectangle"
    assert add(title="Blob", kind="blob").status_code == 400

    # A frame groups existing items and a line runs between exactly two of them.
    frame = add(title="Phase 1", kind="frame", spans=["n1", "ellipse"]).json()["result"]["item"]
    assert frame["spans"] == ["n1", "n2"]
    assert add(title="Link", kind="line", spans=["n2", "n3"]).json()["result"]["item"]["spans"] == ["n2", "n3"]
    for bad in (
        {"title": "Empty frame", "kind": "frame"},
        {"title": "Unknown member", "kind": "frame", "spans": ["n999"]},
        {"title": "Frame in frame", "kind": "frame", "spans": [frame["id"]]},
        {"title": "One-ended line", "kind": "line", "spans": ["n1"]},
        {"title": "Box with spans", "kind": "rectangle", "spans": ["n1"]},
    ):
        assert add(**bad).status_code == 400, bad

    # update_item replaces a frame's members, and the agent sees them when inspecting.
    grown = client.post(
        f"/api/sessions/{sid}/tools/update_item",
        json={"args": {"item_id": frame["id"], "spans": ["n1", "n2", "n3"]}},
    )
    assert grown.json()["result"]["item"]["spans"] == ["n1", "n2", "n3"]
    inspected = client.post(f"/api/sessions/{sid}/tools/inspect_board", json={"args": {}}).json()["result"]
    assert {it["id"]: it["spans"] for it in inspected["items"]}[frame["id"]] == ["n1", "n2", "n3"]

    # Frames and lines are layout, so they stay out of the decision summary.
    md = client.get(f"/api/sessions/{sid}/export").text
    assert "diamond" in md and "Phase 1" not in md and "Link" not in md


def test_diagram_needs_supported_mermaid_and_redraws_from_a_new_source(tmp_path):
    _, app = make_client(tmp_path)
    tools = app.state.runner.build_tools(app.state.store.create_session()["id"])

    def call(name, **args):
        result = asyncio.run(run_tool(tools, {"name": name, "arguments": json.dumps(args)}))
        return result["output"] if result["error"] else json.loads(result["output"])

    assert "needs mermaid" in call("add_item", title="Flow", kind="diagram")
    assert "Unsupported Mermaid diagram type 'pie'" in call("add_item", title="Flow", kind="diagram", mermaid='pie\n  "A": 3')
    assert 'only allowed with kind="diagram"' in call("add_item", title="Flow", mermaid="flowchart LR\n  A --> B")

    # Literal \n from the model becomes real lines, and comments before the header are skipped.
    item = call("add_item", title="Signup", kind="diagram", mermaid="%% signup\\nflowchart LR\\n  A --> B")["item"]
    assert item["mermaid"] == "%% signup\nflowchart LR\n  A --> B"

    call("update_item", item_id=item["id"], mermaid="sequenceDiagram\n  A->>B: hi")
    assert call("inspect_board")["items"][0]["mermaid"] == "sequenceDiagram\n  A->>B: hi"
    assert call("update_item", item_id=item["id"], kind="rectangle")["item"]["mermaid"] == ""

    rect = call("add_item", title="Plan")["item"]
    assert "only allowed" in call("update_item", item_id=rect["id"], mermaid="gantt")
    replaced = call("replace_item", item_id=rect["id"], title="Plan", kind="diagram", mermaid="timeline\n  2024 : Launch")
    assert replaced["item"]["mermaid"] == "timeline\n  2024 : Launch"


def test_mazed_sketch_and_connection_retry(tmp_path):
    _, app = make_client(tmp_path)
    session_id = app.state.store.create_session()["id"]
    tools = app.state.runner.build_tools(session_id)

    def call(name, **args):
        return asyncio.run(run_tool(tools, {"name": name, "arguments": json.dumps(args)}))

    sketch = {"title": "Circle", "kind": "sketch"}
    assert call("add_item", **sketch, shapes_json="not json")["error"]
    shapes = [{"type": "ellipse", "x": 0, "y": 0, "width": 60, "height": 60}]
    result = call("add_item", **sketch, shapes_json=json.dumps(shapes))
    circle = json.loads(result["output"])["item"]
    assert circle["shapes"] == shapes
    note = json.loads(call("add_item", title="Note")["output"])["item"]
    error = call("connect_items", from_id="item_0", to_id="item_1")
    assert error["error"] and circle["id"] in error["output"] and note["id"] in error["output"]
    retry = call("connect_items", from_id=circle["id"], to_id=note["id"])
    assert not retry["error"]
    assert json.loads(retry["output"])["edge"]["from"] == circle["id"]
    # The voice tool passes kind and spans through to the board.
    frame = call("add_item", title="Group", kind="frame", spans=[circle["id"], note["id"]])
    assert json.loads(frame["output"])["item"]["spans"] == [circle["id"], note["id"]]
    assert call("add_item", title="Group", kind="frame")["error"]


def test_connect_items_recovery_and_dedupe(tmp_path):
    client, _ = make_client(tmp_path)
    session_id = client.post(
        "/api/sessions", json={"title": "Connections", "connect_voice": False}
    ).json()["session"]["id"]

    a = client.post(
        f"/api/sessions/{session_id}/tools/add_item",
        json={"args": {"title": "User Interface"}},
    ).json()["result"]["item"]["id"]
    b = client.post(
        f"/api/sessions/{session_id}/tools/add_item",
        json={"args": {"title": "API Layer"}},
    ).json()["result"]["item"]["id"]

    # Invented ids fail loudly, and the error lists the real board for recovery.
    bad = client.post(
        f"/api/sessions/{session_id}/tools/connect_items",
        json={"args": {"from_id": "item_0", "to_id": b}},
    )
    assert bad.status_code == 400
    detail = bad.json()["detail"]
    assert "item_0" in detail
    assert f"{a}: User Interface" in detail
    assert f"{b}: API Layer" in detail

    # A unique title resolves to the real item, so near-miss calls still connect.
    ok = client.post(
        f"/api/sessions/{session_id}/tools/connect_items",
        json={"args": {"from_id": "User Interface", "to_id": b, "label": "calls"}},
    )
    assert ok.status_code == 200
    edge = ok.json()["result"]["edge"]
    assert edge == {"from": a, "to": b, "label": "calls"}

    # Retrying the same connection reuses the edge instead of stacking arrows.
    again = client.post(
        f"/api/sessions/{session_id}/tools/connect_items",
        json={"args": {"from_id": a, "to_id": b}},
    )
    assert again.json()["result"]["edge"] == edge
    board = client.get(f"/api/sessions/{session_id}").json()["board"]
    assert len(board["edges"]) == 1

    self_connect = client.post(
        f"/api/sessions/{session_id}/tools/connect_items",
        json={"args": {"from_id": a, "to_id": a}},
    )
    assert self_connect.status_code == 400

    # The failed call is audited as an error, never as a success.
    logs = client.get(f"/api/sessions/{session_id}/logs").json()["logs"]
    failed = [l for l in logs if l["tool_name"] == "connect_items" and l["is_error"]]
    assert len(failed) == 2


def test_relabel_disconnect_and_selected_arrows(tmp_path):
    client, app = make_client(tmp_path)
    sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]

    def call(tool, **args):
        return client.post(f"/api/sessions/{sid}/tools/{tool}", json={"args": args})

    for title in ("Products", "Order_Items", "Orders"):
        call("add_item", title=title)
    call("connect_items", from_id="n1", to_id="n2", label="1:N")
    call("add_item", title="Invoice", depends_on=["n3"])

    with client.websocket_connect(f"/ws/{sid}") as ws:
        ws.receive_json()
        # A new label relabels the arrow, an empty or identical one leaves it alone.
        relabel = call("connect_items", from_id="n1", to_id="n2", label="N:N").json()["result"]
        assert relabel == {"edge": {"from": "n1", "to": "n2", "label": "N:N"}, "message": "Relabelled n1 -> n2: N:N"}
        sync = ws.receive_json()
        assert sync["board"]["edges"][0]["label"] == "N:N"
        assert sync["affected_ids"] == ["n1", "n2"]
        for label in ("", "N:N"):
            assert call("connect_items", from_id="n1", to_id="n2", label=label).json()["result"]["message"] == "Already connected n1 -> n2"
            ws.receive_json()

        ws.send_json({"type": "selection_changed", "selected_ids": [], "selected_edges": [{"from": "n1", "to": "n2"}]})
        assert call("inspect_board").json()["result"]["selected_edges"] == [{"from": "n1", "to": "n2"}]
        ws.receive_json()

        # Disconnecting removes only the arrow, and an unknown pair lists the arrows that exist.
        assert call("disconnect_items", from_id="n1", to_id="n2").json()["result"] == {"from": "n1", "to": "n2"}
        sync = ws.receive_json()
        assert len(sync["board"]["items"]) == 4
        assert [(e["from_id"], e["to_id"]) for e in sync["board"]["edges"]] == [("n3", "n4")]
        assert sync["affected_ids"] == ["n1", "n2"]
        missing = call("disconnect_items", from_id="n1", to_id="n2")
        assert missing.status_code == 400
        assert "n3 -> n4 (depends on)" in missing.json()["detail"]
        assert "n3 -> n4 (depends on)" in call("disconnect_items", from_id="n1", to_id="n99").json()["detail"]
        # A removed arrow is no longer selected, even once it is drawn again.
        call("connect_items", from_id="n1", to_id="n2")
        assert call("inspect_board").json()["result"]["selected_edges"] == []

    # Arrows in tool results are named by their two items, never by an edge id.
    assert call("add_item", title="Report", depends_on=["n4"]).json()["result"]["edges"] == [
        {"from": "n4", "to": "n5", "label": "depends on"}
    ]
    assert all("id" not in e for e in call("inspect_board").json()["result"]["edges"])

    # Every new call is audited, the failed disconnect as an error.
    logs = app.state.store.list_logs(sid)
    disconnects = [(l["is_error"], l["result_summary"]) for l in logs if l["tool_name"] == "disconnect_items"]
    assert disconnects[0][0] and disconnects[1][0] and disconnects[2] == (False, "Disconnected n1 -> n2")
    assert any(l["result_summary"] == "Relabelled n1 -> n2: N:N" for l in logs)


def test_connect_items_rejects_frames_and_lines(tmp_path):
    client, _ = make_client(tmp_path)
    sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]

    def call(tool, **args):
        return client.post(f"/api/sessions/{sid}/tools/{tool}", json={"args": args})

    call("add_item", title="Employees")
    call("add_item", title="Notes", kind="text")
    call("add_item", title="E-commerce DB", kind="frame", spans=["n1", "n2"])
    call("add_item", title="Divider", kind="line", spans=["n1", "n2"])
    call("add_item", title="Orders", kind="ellipse")

    # Arrows only join shapes or text, and a refused call lists the board and draws nothing.
    for from_id, to_id in (("n1", "E-commerce DB"), ("n3", "n1"), ("n3", "n3"), ("n1", "n4"), ("n4", "n2")):
        res = call("connect_items", from_id=from_id, to_id=to_id, label="1:N")
        assert res.status_code == 400
        detail = res.json()["detail"]
        assert detail.startswith("Arrows connect shapes or text, not lines or frames. Nothing was changed.")
        assert "n1: Employees" in detail and "n5: Orders" in detail
    assert client.get(f"/api/sessions/{sid}").json()["board"]["edges"] == []

    assert call("connect_items", from_id="n1", to_id="n5").status_code == 200
    assert call("connect_items", from_id="n1", to_id="n2").status_code == 200


def test_body_newline_normalization(tmp_path):
    client, _ = make_client(tmp_path)
    session_id = client.post(
        "/api/sessions", json={"title": "Lists", "connect_voice": False}
    ).json()["session"]["id"]
    res = client.post(
        f"/api/sessions/{session_id}/tools/add_item",
        json={"args": {"title": "Steps", "kind": "bullet_list", "body": "one\\ntwo\\nthree"}},
    )
    assert res.json()["result"]["item"]["body"] == "one\ntwo\nthree"


def test_websocket_sync_and_selection(tmp_path):
    client, _ = make_client(tmp_path)
    session_id = client.post(
        "/api/sessions", json={"title": "WS Test", "connect_voice": False}
    ).json()["session"]["id"]

    with client.websocket_connect(f"/ws/{session_id}") as ws:
        initial = ws.receive_json()
        assert initial["type"] == "board_sync"
        assert initial["board"]["items"] == []

        client.post(
            f"/api/sessions/{session_id}/tools/add_item",
            json={"args": {"title": "Use SQLite", "status": "assumed"}},
        )
        added_msg = ws.receive_json()
        assert added_msg["trigger"] == "add_item"
        assert len(added_msg["board"]["items"]) == 1

        ws.send_json({"type": "selection_changed", "selected_ids": ["n1"]})
        client.post(
            f"/api/sessions/{session_id}/tools/update_item",
            json={"args": {"item_id": "n1", "status": "settled"}},
        )
        settled_msg = ws.receive_json()
        assert settled_msg["board"]["items"][0]["status"] == "settled"
        assert settled_msg["board"]["session"]["selected_ids"] == ["n1"]


def test_mazed_tool_schemas_are_valid(tmp_path):
    _, app = make_client(tmp_path)
    session = app.state.store.create_session("Schema check")
    tools = app.state.runner.build_tools(session["id"])
    schemas = tool_schemas(tools)
    names = {s["name"] for s in schemas}
    assert names == {
        "ask_local_agent",
        "add_item",
        "add_decision",
        "update_item",
        "connect_items",
        "disconnect_items",
        "delete_items",
        "replace_item",
        "move_item",
        "arrange_items",
        "clear_board",
        "draw_freehand",
        "inspect_board",
        "export_decision_markdown",
        "settle_decision",
        "zoom_board",
    }


def test_prompt_draws_named_things_as_labelled_shapes(tmp_path):
    # Session a01d98d745 on 18 Dec: tables drawn as unlabeled cylinders with names only in the title.
    from backend.agent import SYSTEM_INSTRUCTIONS

    _, app = make_client(tmp_path)
    tools = app.state.runner.build_tools(app.state.store.create_session()["id"])
    add_item_doc = " ".join(next(s for s in tool_schemas(tools) if s["name"] == "add_item")["description"].split())
    assert "(a table, service, component or step) is a rectangle with its name as the title" in SYSTEM_INSTRUCTIONS
    assert "give its cylinder shape a label with its name" in SYSTEM_INSTRUCTIONS
    assert "Keep sketches unlabeled unless they stand for named things." in SYSTEM_INSTRUCTIONS
    assert "Its title and body are never drawn." in add_item_doc
    assert '"cylinder","x":0,"y":0,"width":120,"height":80,"label":"optional"}' in add_item_doc


def test_live_tool_results_are_paired_with_their_audit_entries(tmp_path):
    client, _ = make_client(tmp_path)
    sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]
    with client.websocket_connect(f"/ws/{sid}") as ws:
        ws.receive_json()
        args = {"title": "Plan"}
        added = client.post(f"/api/sessions/{sid}/tools/add_item", json={"args": args}).json()
        event = ws.receive_json()
        assert event["logs"][0]["args"] == args
        assert event["logs"][0]["result"] == added["result"]
        assert event["logs"][0]["is_error"] is False
        for args in ({"item_id": "missing"}, {}):
            failed = client.post(f"/api/sessions/{sid}/tools/update_item", json={"args": args})
            assert failed.status_code == 400
            logs = client.get(f"/api/sessions/{sid}/logs").json()["logs"]
            assert logs[0]["is_error"] is True
            assert logs[0]["args"] == args
            entry = ws.receive_json()["logs"][0]
            assert entry["id"] == logs[0]["id"]
            assert entry["result"]["error"] == failed.json()["detail"]


def test_board_sync_reports_the_items_each_tool_call_touched(tmp_path):
    client, _ = make_client(tmp_path)
    sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]

    with client.websocket_connect(f"/ws/{sid}") as ws:
        assert "affected_ids" not in ws.receive_json()

        def affected(tool, args):
            client.post(f"/api/sessions/{sid}/tools/{tool}", json={"args": args})
            return ws.receive_json()["affected_ids"]

        assert affected("add_item", {"title": "Vote"}) == ["n1"]
        # A new dependency edge touches both of its ends.
        assert affected("add_item", {"title": "Block", "depends_on": ["n1"]}) == ["n1", "n2"]
        assert affected("add_item", {"title": "Room"}) == ["n3"]
        assert affected("update_item", {"item_id": "n3", "status": "settled"}) == ["n3"]
        assert affected("connect_items", {"from_id": "n2", "to_id": "n3"}) == ["n2", "n3"]
        assert affected("connect_items", {"from_id": "n2", "to_id": "n3"}) == []
        assert affected("inspect_board", {}) == []
        assert affected("update_item", {"item_id": "missing"}) == []


def test_removed_items_are_not_reported_as_affected():
    board = {"items": [{"id": "n1", "title": "Vote"}, {"id": "n2", "title": "Block"}], "edges": []}
    assert affected_item_ids(board, {"items": board["items"][:1], "edges": []}) == []


def test_prompt_and_id_docs_forbid_guessed_ids(tmp_path):
    # Session a01d98d745 on 18 Dec: batched connects guessed the ids of adds that had failed.
    from backend.agent import SYSTEM_INSTRUCTIONS

    prompt = " ".join(SYSTEM_INSTRUCTIONS.split())
    assert "Act first" not in prompt
    assert (
        "Only use item ids that a tool result has returned. Add items first and wait for their results before"
        " connecting, placing or updating them. If an add fails, call inspect_board before using any id." in prompt
    )
    _, app = make_client(tmp_path)
    schemas = tool_schemas(app.state.runner.build_tools(app.state.store.create_session()["id"]))
    docs = {s["name"]: " ".join(s["description"].split()) for s in schemas}
    for name in ("connect_items", "update_item", "delete_items", "draw_freehand"):
        assert "returned by an earlier add_item or inspect_board result in this conversation" in docs[name], name


def test_instructions_say_the_whiteboard_is_the_only_screen():
    from backend.agent import SYSTEM_INSTRUCTIONS

    assert "no chat window or chat history and only sees the whiteboard" in SYSTEM_INSTRUCTIONS


def test_instructions_forbid_narrating_drawing():
    from backend.agent import SYSTEM_INSTRUCTIONS

    assert "Never narrate or announce your drawing" in SYSTEM_INSTRUCTIONS


def test_mute_all_silences_percept_until_resumed(tmp_path):
    from types import SimpleNamespace

    from backend.agent import PAUSE_INSTRUCTIONS, SYSTEM_INSTRUCTIONS, LiveSessionHost

    class FakePercept:
        def __init__(self):
            self.calls = []

        async def update_instructions(self, text):
            self.calls.append(text)

        async def interrupt(self):
            self.calls.append("interrupt")

        async def generate_reply(self, instructions=None):
            self.calls.append(("reply", instructions))

    client, app = make_client(tmp_path)
    sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]
    assert client.post(f"/api/sessions/{sid}/pause", json={"paused": True}).json() == {"paused": False}
    board = app.state.board
    add_item.operate(board, sid, title="Live group vote", body="Team votes openly", status="open")

    host = LiveSessionHost(sid, "room", [], board)
    percept = host.percept = FakePercept()
    app.state.live_hosts[sid] = host
    speaking = [SimpleNamespace(identity="percept-1-abc")]

    async def speak():
        host._on_active_speakers(speaking)
        await asyncio.sleep(0)

    assert client.post(f"/api/sessions/{sid}/pause", json={"paused": True}).json() == {"paused": True}
    assert percept.calls == [f"{SYSTEM_INSTRUCTIONS}\n\n{PAUSE_INSTRUCTIONS}", "interrupt"]
    # A check-in that starts anyway is cut off, and only while paused.
    asyncio.run(speak())
    assert percept.calls[2:] == ["interrupt"]

    # Unpausing restores the instructions and resumes the conversation from the board.
    client.post(f"/api/sessions/{sid}/pause", json={"paused": False})
    asyncio.run(speak())
    assert percept.calls[3:5] == [SYSTEM_INSTRUCTIONS, "interrupt"]
    kind, instructions = percept.calls[5]
    assert kind == "reply" and "- open: Live group vote (Team votes openly)" in instructions
    assert len(percept.calls) == 6

    # A redundant unpause does not start another turn.
    client.post(f"/api/sessions/{sid}/pause", json={"paused": False})
    assert percept.calls[6:] == [SYSTEM_INSTRUCTIONS]


def test_voice_sketch_corrections_and_clear_requests(tmp_path):
    client, app = make_client(tmp_path)
    sid = app.state.store.create_session()["id"]
    tools = app.state.runner.build_tools(sid)

    def call(name, **args):
        return asyncio.run(run_tool(tools, {"name": name, "arguments": json.dumps(args)}))

    shape = {"type": "cylinder", "x": 200, "y": 100, "width": 100, "height": 100}
    args = {"kind": "sketch", "shapes_json": json.dumps([shape])}
    title = "Connecting Cylinder"
    item = json.loads(call("add_item", title=title, **args)["output"])["item"]
    assert item["shapes"] == [shape]
    inspected = json.loads(call("inspect_board")["output"])
    assert inspected["items"][0]["shapes"] == [shape]

    with client.websocket_connect(f"/ws/{sid}") as ws:
        ws.receive_json()
        for tool, params in [
            ("update_item", {"item_id": item["id"], "title": title}),
            ("add_item", {"title": f" {title.upper()} ", **args}),
            ("connect_items", {"from_id": item["id"], "to_id": item["id"]}),
        ]:
            assert call(tool, **params)["error"]
            event = ws.receive_json()
            assert event["affected_ids"] == []
            assert event["board"]["items"] == [item]
            assert event["logs"][0]["is_error"]
            assert event["logs"][0]["result"]["notice"]

    assert not call("add_item", title=title, **args, allow_duplicate=True)["error"]
    assert len(app.state.store.list_items(sid)) == 2


def test_sketch_duplicate_guard_needs_same_title_and_placement(tmp_path):
    # Session a01d98d745 on 18 Dec: five unlabeled cylinders, then two placed next to one anchor.
    _, app = make_client(tmp_path)
    sid = app.state.store.create_session()["id"]
    tools = app.state.runner.build_tools(sid)
    cylinder = json.dumps([{"type": "cylinder", "x": 0, "y": 0, "width": 120, "height": 80}])

    def add(title, **args):
        args = {"title": title, "kind": "sketch", "shapes_json": cylinder, **args}
        return asyncio.run(run_tool(tools, {"name": "add_item", "arguments": json.dumps(args)}))["error"]

    for title in ("Users", "Orders", "Products", "Order Items", "Categories"):
        assert not add(title)
    assert not add("Products", near_id="n2", relation="right_of")
    assert not add("Products", near_id="n2", relation="below")
    assert add(" products ", near_id="n2", relation="below")
    assert not add("PRODUCTS", near_id="n2", relation="below", allow_duplicate=True)
    assert len(app.state.store.list_items(sid)) == 8


def test_delete_items_removes_edges_spans_and_syncs_nothing_to_frame(tmp_path):
    client, app = make_client(tmp_path)
    sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]

    def call(tool, **args):
        return client.post(f"/api/sessions/{sid}/tools/{tool}", json={"args": args})

    for title in ("A", "B", "C"):
        call("add_item", title=title, kind="ellipse")
    call("connect_items", from_id="n1", to_id="n2")
    call("connect_items", from_id="n2", to_id="n3")
    call("add_item", title="A to B", kind="line", spans=["n1", "n2"])
    call("add_item", title="Group", kind="frame", spans=["n2", "n3"])

    with client.websocket_connect(f"/ws/{sid}") as ws:
        ws.receive_json()
        ws.send_json({"type": "selection_changed", "selected_ids": ["n2", "n3"]})
        # Only unknown ids fail the call and leave the board alone.
        assert call("delete_items", item_ids=["n9"]).status_code == 400
        assert len(ws.receive_json()["board"]["items"]) == 5

        # A stale id is skipped and the rest still goes.
        res = call("delete_items", item_ids="n2, n9")
        # The line to the deleted item goes with it, the frame keeps its other member.
        assert res.json()["result"] == {"deleted_ids": ["n2", "n4"], "removed_edges": 2, "missing_ids": ["n9"]}
        sync = ws.receive_json()
        assert sync["trigger"] == "delete_items"
        assert [it["id"] for it in sync["board"]["items"]] == ["n1", "n3", "n5"]
        assert sync["board"]["edges"] == []
        assert sync["board"]["session"]["selected_ids"] == ["n3"]
        # Only the frame that shrank is left to look at, never the deleted items.
        assert sync["affected_ids"] == ["n5"]
        assert sync["logs"][0]["result_summary"] == "Deleted n2, n4; removed 2 connections; not found n9"

        # A frame goes away with its last member, and nothing is left to frame.
        call("delete_items", item_ids=["n3"])
        sync = ws.receive_json()
        assert [it["id"] for it in sync["board"]["items"]] == ["n1"]
        assert sync["affected_ids"] == []

    # A deleted id is never handed out again, so a retried delete cannot hit a newer item.
    assert call("add_item", title="D").json()["result"]["item"]["id"] == "n6"

    # The live agent tool takes the same list of ids.
    tools = app.state.runner.build_tools(sid)
    request = {"name": "delete_items", "arguments": json.dumps({"item_ids": ["n1", "n6"]})}
    result = asyncio.run(run_tool(tools, request))
    assert json.loads(result["output"])["deleted_ids"] == ["n1", "n6"]
    assert app.state.store.list_items(sid) == []


def test_delete_freehand_alone_and_with_items(tmp_path):
    client, app = make_client(tmp_path)
    store, board = app.state.store, app.state.board
    sid = store.create_session()["id"]
    other = store.create_session()["id"]
    add_item.operate(board, sid, title="Project Structure")
    add_item.operate(board, sid, title="Project Note")
    circle = draw_freehand.operate(board, sid, gesture="circle", target_id="n1")["stroke"]["id"]
    mark = draw_freehand.operate(board, sid, gesture="underline", target_id="n1")["stroke"]["id"]
    raw = draw_freehand.operate(board, sid, points=[[0, 0], [1, 1]])["stroke"]["id"]
    foreign = draw_freehand.operate(board, other, points=[[0, 0], [1, 1]])["stroke"]["id"]
    store.set_selection(sid, ["n1", "n2", circle, mark, raw])
    tools = app.state.runner.build_tools(sid)

    def delete(*ids):
        return asyncio.run(run_tool(tools, {
            "name": "delete_items", "arguments": json.dumps({"item_ids": ids}),
        }))

    before = store.get_board(sid)
    assert delete(foreign)["error"]
    assert store.get_board(sid) == before
    assert store.list_strokes(other)[0]["id"] == foreign

    with client.websocket_connect(f"/ws/{sid}") as ws:
        ws.receive_json()
        response = client.post(f"/api/sessions/{sid}/tools/delete_items",
                               json={"args": {"item_ids": [circle, circle]}})
        assert response.status_code == 200, response.text
        assert response.json()["result"] == {"deleted_ids": [circle], "removed_edges": 0, "missing_ids": []}
        sync = ws.receive_json()
        assert sync["affected_ids"] == []
        assert [s["id"] for s in sync["board"]["strokes"]] == [mark, raw]
        assert sync["board"]["items"] == before["items"]
        assert sync["board"]["session"]["selected_ids"] == ["n1", "n2", mark, raw]

    result = delete("n1", circle, mark, raw)
    assert not result["error"]
    assert json.loads(result["output"])["deleted_ids"] == ["n1", mark, raw]
    assert json.loads(result["output"])["missing_ids"] == [circle]
    assert store.list_strokes(sid) == []
    assert store.get_session(sid)["selected_ids"] == ["n2"]
    assert [it["id"] for it in store.list_items(sid)] == ["n2"]


def test_between_and_relative_placement(tmp_path):
    client, _ = make_client(tmp_path)
    sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]

    def call(**args):
        return client.post(f"/api/sessions/{sid}/tools/add_item", json={"args": args})

    call(title="Circle A", kind="ellipse")
    call(title="Circle B", kind="ellipse")
    with client.websocket_connect(f"/ws/{sid}") as ws:
        ws.receive_json()
        # Anchors resolve by id or title, and the sync frames them since they may move aside.
        item = call(title="Step", between=["n1", "circle b"]).json()["result"]["item"]
        assert item["placement"] == {"relation": "between", "ids": ["n1", "n2"]}
        assert ws.receive_json()["affected_ids"] == ["n1", "n2", "n3"]
        item = call(title="Note", near_id="n3", relation="below").json()["result"]["item"]
        assert item["placement"] == {"relation": "below", "ids": ["n3"]}
        assert ws.receive_json()["affected_ids"] == ["n3", "n4"]

    assert call(title="Plain").json()["result"]["item"]["placement"] == {}
    for bad in (
        {"between": ["n1"]},
        {"between": ["n1", "n1"]},
        {"between": ["n1", "n9"]},
        {"relation": "below"},
        {"near_id": "n1", "relation": "diagonal"},
        {"between": ["n1", "n2"], "relation": "below"},
    ):
        assert call(title="Bad", **bad).status_code == 400, bad
    assert len(client.get(f"/api/sessions/{sid}").json()["board"]["items"]) == 5


def test_freehand_gestures_and_raw_strokes(tmp_path):
    client, app = make_client(tmp_path)
    sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]
    client.post(f"/api/sessions/{sid}/tools/add_item", json={"args": {"title": "Pricing"}})

    def draw(**args):
        return client.post(f"/api/sessions/{sid}/tools/draw_freehand", json={"args": args})

    with client.websocket_connect(f"/ws/{sid}") as ws:
        ws.receive_json()
        # A gesture resolves its target like every other tool, by id or by title.
        circle = draw(gesture="circle", target_id="pricing", color="blue", label="decide first").json()
        assert circle["result"]["stroke"] == circle["board"]["strokes"][0]
        stroke = circle["result"]["stroke"]
        assert (stroke["gesture"], stroke["target_id"], stroke["color"]) == ("circle", "n1", "#1971c2")
        assert stroke["label"] == "decide first"
        # The camera gets the new stroke together with the item it marks.
        assert ws.receive_json()["affected_ids"] == ["n1", stroke["id"]]

        # Repeating a gesture on the same item does not stack a second stroke.
        assert draw(gesture="circle", target_id="n1").json()["result"]["stroke"] == stroke
        assert ws.receive_json()["affected_ids"] == []

        points = [[10, 20], [30.5, 40], [50, 20]]
        raw = draw(points=points).json()["result"]["stroke"]
        assert (raw["gesture"], raw["target_id"], raw["points"]) == ("", "", points)
        assert ws.receive_json()["affected_ids"] == [raw["id"]]

    for gesture in ("underline", "pointer_arrow"):
        assert draw(gesture=gesture, target_id="n1").status_code == 200

    for bad in (
        {"gesture": "circle"},
        {"gesture": "circle", "target_id": "n9"},
        {"gesture": "scribble", "target_id": "n1"},
        {"gesture": "circle", "target_id": "n1", "points": points},
        {},
        {"points": [[1, 2]]},
        {"points": [[1, 2], [3, "4"]]},
        {"points": points, "color": "sparkly"},
    ):
        assert draw(**bad).status_code == 400, bad

    # Strokes survive a reload, show up for the agent, and every call is audited.
    board = client.get(f"/api/sessions/{sid}").json()
    assert [s["gesture"] for s in board["board"]["strokes"]] == ["circle", "", "underline", "pointer_arrow"]
    inspected = inspect_board.operate(app.state.board, sid)["strokes"]
    assert inspected[0] == {"id": stroke["id"], "gesture": "circle", "target_id": "n1", "label": "decide first"}
    logs = [log for log in board["logs"] if log["tool_name"] == "draw_freehand"]
    assert sum(log["is_error"] for log in logs) == 8
    assert logs[-1]["result_summary"] == f"Drew {stroke['id']}: circle on n1"

    # Anchored strokes can be found by their target and go away with it.
    store = app.state.store
    assert len(store.list_strokes(sid, target_id="n1")) == 3
    with store._connect() as conn:
        conn.execute("DELETE FROM board_items WHERE session_id = ? AND id = 'n1'", (sid,))
    assert [s["id"] for s in store.list_strokes(sid)] == [raw["id"]]


def test_mazed_draw_freehand_tool(tmp_path):
    _, app = make_client(tmp_path)
    sid = app.state.store.create_session("Freehand")["id"]
    tools = app.state.runner.build_tools(sid)
    def call(name, **args):
        return asyncio.run(run_tool(tools, {"name": name, "arguments": json.dumps(args)}))

    call("add_item", title="Pricing")
    assert not call("draw_freehand", gesture="underline", target_id="n1")["error"]
    assert not call("draw_freehand", points=[[0, 0], [40, 12.5]], color="#0a0")["error"]
    assert call("draw_freehand", gesture="circle")["error"]
    strokes = app.state.store.list_strokes(sid)
    assert [(s["gesture"], s["target_id"], s["points"], s["color"]) for s in strokes] == [
        ("underline", "n1", [], "#e03131"),
        ("", "", [[0, 0], [40, 12.5]], "#0a0"),
    ]


def test_move_and_arrange_restamp_placements(tmp_path):
    client, _ = make_client(tmp_path)
    sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]

    def call(tool, **args):
        return client.post(f"/api/sessions/{sid}/tools/{tool}", json={"args": args})

    for title in ("A", "B", "C", "D", "E"):
        call("add_item", title=title)
    call("add_item", title="Group", kind="frame", spans=["n1", "n2"])

    with client.websocket_connect(f"/ws/{sid}") as ws:
        ws.receive_json()
        moved = call("move_item", item_id="E", near_id="n1", relation="below").json()["result"]["item"]
        assert moved["placement"]["relation"] == "below" and moved["placement"]["ids"] == ["n1"]
        # The anchor is framed too, since it may move aside.
        assert ws.receive_json()["affected_ids"] == ["n1", "n5"]
        # Moving to the same spot again restamps it, so the canvas lays it out again.
        again = call("move_item", item_id="n5", near_id="n1", relation="below").json()["result"]["item"]
        assert again["placement"]["at"] > moved["placement"]["at"]
        ws.receive_json()
        assert call("move_item", item_id="n5", between=["n1", "n2"]).json()["result"]["item"]["placement"]["relation"] == "between"
        ws.receive_json()

        result = call("arrange_items", item_ids=["n1", "n2", "n3", "n4", "n5"], layout="grid").json()["result"]
        placements = [(it["placement"].get("relation"), it["placement"].get("ids")) for it in result["items"]]
        # Three columns: the first row runs right, the second sits under it. n1 stays put.
        assert placements == [
            (None, None), ("right_of", ["n1"]), ("right_of", ["n2"]), ("below", ["n1"]), ("below", ["n2"]),
        ]
        assert ws.receive_json()["logs"][0]["result_summary"] == "Arranged n1, n2, n3, n4, n5 in a grid"
        column = call("arrange_items", item_ids=["n3", "n1", "n3"], layout="column").json()["result"]
        # Repeats collapse, and the first item keeps whatever placement it had.
        assert [it["id"] for it in column["items"]] == ["n3", "n1"]
        assert column["items"][1]["placement"]["ids"] == ["n3"]

    for tool, bad in (
        ("move_item", {"item_id": "n1"}),
        ("move_item", {"item_id": "n1", "near_id": "n1", "relation": "below"}),
        ("move_item", {"item_id": "n6", "near_id": "n1", "relation": "below"}),
        ("move_item", {"item_id": "n9", "near_id": "n1", "relation": "below"}),
        ("arrange_items", {"item_ids": ["n1"]}),
        ("arrange_items", {"item_ids": ["n1", "n2"], "layout": "circle"}),
        ("arrange_items", {"item_ids": ["n1", "n6"]}),
    ):
        assert call(tool, **bad).status_code == 400, (tool, bad)
    logs = client.get(f"/api/sessions/{sid}/logs").json()["logs"]
    assert {log["tool_name"] for log in logs} >= {"move_item", "arrange_items"}


def test_clear_board_wipes_items_edges_strokes_and_selection(tmp_path):
    client, app = make_client(tmp_path)
    sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]

    def call(tool, **args):
        return client.post(f"/api/sessions/{sid}/tools/{tool}", json={"args": args})

    call("add_item", title="A")
    call("add_item", title="B", depends_on=["n1"])
    call("draw_freehand", gesture="circle", target_id="n1")
    call("draw_freehand", points=[[0, 0], [10, 10]])
    with client.websocket_connect(f"/ws/{sid}") as ws:
        ws.receive_json()
        ws.send_json({"type": "selection_changed", "selected_ids": ["n1"]})
        assert call("clear_board").json()["result"] == {"cleared": True, "removed_items": 2}
        sync = ws.receive_json()
        assert sync["trigger"] == "clear_board"
        board = sync["board"]
        assert (board["items"], board["edges"], board["strokes"], board["session"]["selected_ids"]) == ([], [], [], [])
        assert sync["logs"][0]["result_summary"] == "Cleared the board; removed 2 items"
    # Ids keep counting, so a stale reference never hits a new item.
    assert call("add_item", title="C").json()["result"]["item"]["id"] == "n3"


def test_update_item_changes_kind_and_shapes(tmp_path):
    _, app = make_client(tmp_path)
    sid = app.state.store.create_session()["id"]
    tools = app.state.runner.build_tools(sid)

    def call(name, **args):
        return asyncio.run(run_tool(tools, {"name": name, "arguments": json.dumps(args)}))

    def item(result):
        return json.loads(result["output"])["item"]

    call("add_item", title="Pick a vendor")
    assert item(call("update_item", item_id="n1", kind="diamond"))["kind"] == "diamond"
    box = {"type": "rectangle", "x": 0, "y": 0, "width": 80, "height": 40}
    assert call("update_item", item_id="n1", kind="sketch")["error"]
    sketch = item(call("update_item", item_id="n1", kind="sketch", shapes_json=json.dumps([box])))
    assert (sketch["kind"], sketch["shapes"]) == ("sketch", [box])
    wider = {**box, "width": 160}
    assert item(call("update_item", item_id="n1", shapes_json=json.dumps([wider])))["shapes"] == [wider]
    # Leaving sketch drops the shapes, which only a sketch draws.
    back = item(call("update_item", item_id="n1", kind="ellipse"))
    assert (back["kind"], back["shapes"]) == ("ellipse", [])

    call("add_item", title="Other")
    call("add_item", title="Group", kind="frame", spans=["n1", "n2"])
    for bad in (
        {"item_id": "n1", "kind": "hexagon"},
        {"item_id": "n1", "kind": "frame"},
        {"item_id": "n3", "kind": "rectangle"},
        {"item_id": "n1", "shapes_json": json.dumps([box])},
        {"item_id": "n1", "title": "Renamed", "shapes_json": "[]"},
    ):
        assert call("update_item", **bad)["error"], bad
    logs = app.state.store.list_logs(sid)
    assert [log["is_error"] for log in logs[:5]] == [True] * 5


def test_settle_decision_collapses_options_into_one_decisions_card(tmp_path):
    from backend.tools import draw_freehand, settle_decision

    client, app = make_client(tmp_path)
    sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]
    board = app.state.board
    keep = add_item.operate(board, sid, title="Launch plan")["item"]["id"]
    question = add_item.operate(board, sid, title="Database?", kind="diamond", status="open")["item"]["id"]
    options = [add_item.operate(board, sid, title=t, kind="option", status="open")["item"]["id"] for t in ("PostgreSQL", "SQLite")]
    # A frame that happens to be named Decisions is not the Decisions card.
    add_item.operate(board, sid, title="Decisions", kind="frame", spans=options)
    draw_freehand.operate(board, sid, gesture="circle", target_id="SQLite")

    # A bad call changes nothing.
    for decision, remove in (("Database: SQLite, because it ships as one file", []), ("Database: SQLite", ["n99"])):
        res = client.post(f"/api/sessions/{sid}/tools/settle_decision", json={"args": {"decision": decision, "remove_ids": remove}})
        assert res.status_code == 400
    assert len(client.get(f"/api/sessions/{sid}").json()["board"]["items"]) == 5

    res = client.post(
        f"/api/sessions/{sid}/tools/settle_decision",
        json={"args": {"decision": " Database:\n SQLite ", "remove_ids": [question, *options]}},
    )
    assert res.status_code == 200
    state = res.json()["board"]
    card = res.json()["result"]["decisions"]
    assert [it["id"] for it in state["items"]] == [keep, card["id"]]
    assert res.json()["result"]["deleted_ids"] == [question, *options, "n5", "s1"]
    assert (card["title"], card["kind"], card["status"], card["body"]) == ("Decisions", "rectangle", "settled", "• Database: SQLite")
    assert state["strokes"] == []

    # Later decisions append to the same card, once each.
    settle_decision.operate(board, sid, "Hosting: Fly.io")
    settle_decision.operate(board, sid, "Hosting: Fly.io")
    items = client.get(f"/api/sessions/{sid}").json()["board"]["items"]
    assert [it["body"] for it in items if it["title"] == "Decisions"] == ["• Database: SQLite\n• Hosting: Fly.io"]
    assert "Decisions card" in str(
        client.post(f"/api/sessions/{sid}/tools/settle_decision", json={"args": {"decision": "X: Y", "remove_ids": ["Decisions"]}}).json()
    )


def test_canvas_gesture_makes_percept_react_without_speech(tmp_path):
    from backend.agent import LiveSessionHost

    class FakePercept:
        def __init__(self):
            self.replies = []

        async def update_instructions(self, text):
            pass

        async def interrupt(self):
            pass

        async def generate_reply(self, instructions=None):
            self.replies.append(instructions)

    client, app = make_client(tmp_path)
    sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]
    board = app.state.board
    add_item.operate(board, sid, title="Database?", kind="diamond", status="open")
    add_item.operate(board, sid, title="PostgreSQL", kind="option", status="open")
    sqlite = add_item.operate(board, sid, title="SQLite", kind="option", status="open")["item"]["id"]
    host = LiveSessionHost(sid, "room", [], board)
    percept = host.percept = FakePercept()
    app.state.live_hosts[sid] = host

    with client.websocket_connect(f"/ws/{sid}") as ws:
        ws.receive_json()
        ws.send_json({"type": "gesture", "gesture": "circle", "item_id": sqlite})
        sync = ws.receive_json()
        assert sync["trigger"] == "gesture"
        assert (sync["logs"][0]["tool_name"], sync["logs"][0]["result_summary"]) == ("gesture", f"Circled {sqlite}: SQLite")
        [reply] = percept.replies
        assert 'circled "SQLite"' in reply and "settle_decision" in reply
        assert f"- {sqlite} option, open: SQLite" in reply and "- n1 diamond, open: Database?" in reply
        assert "- n2 option, open: PostgreSQL" in reply

        # Striking through an option has the agent delete it.
        ws.send_json({"type": "gesture", "gesture": "strike", "item_id": "PostgreSQL"})
        assert ws.receive_json()["logs"][0]["result_summary"] == "Struck through n2: PostgreSQL"
        assert 'struck through "PostgreSQL"' in percept.replies[1] and "delete_items" in percept.replies[1]

        # Unknown gestures and items are ignored, and a paused agent stays silent.
        ws.send_json({"type": "gesture", "gesture": "wave", "item_id": sqlite})
        ws.send_json({"type": "gesture", "gesture": "strike", "item_id": "n99"})
        host.paused = True
        ws.send_json({"type": "gesture", "gesture": "strike", "item_id": "PostgreSQL"})
        sync = ws.receive_json()
        assert sync["logs"][0]["result_summary"] == "Struck through n2: PostgreSQL"
        assert sync["logs"][0]["args"]["agent_reacts"] is False
        assert len(percept.replies) == 2


def test_delete_items_takes_strings_and_all(tmp_path):
    client, app = make_client(tmp_path)
    store = app.state.store
    sid = store.create_session()["id"]
    tools = app.state.runner.build_tools(sid)

    def delete(item_ids):
        result = asyncio.run(run_tool(tools, {"name": "delete_items", "arguments": json.dumps({"item_ids": item_ids})}))
        return result["output"] if result["error"] else json.loads(result["output"])

    for title in "ABCDE":
        add_item.operate(app.state.board, sid, title=title)
    # "all" only clears on its own. In a list it is just an unknown title.
    assert delete(["n1", "All", "n9"])["missing_ids"] == ["All", "n9"]
    assert delete('["n2", "C"]')["deleted_ids"] == ["n2", "n3"]
    assert delete("n4, n9")["deleted_ids"] == ["n4"]
    assert "Nothing was changed" in delete("n9")
    draw_freehand.operate(app.state.board, sid, points=[[0, 0], [1, 1]])

    with client.websocket_connect(f"/ws/{sid}") as ws:
        ws.receive_json()
        assert delete("all") == {"cleared": True, "removed_items": 1}
        sync = ws.receive_json()
        assert (sync["board"]["items"], sync["board"]["strokes"]) == ([], [])
        assert sync["logs"][0]["result"]["cleared"]
        assert sync["logs"][0]["result_summary"] == "Cleared the board; removed 1 item"


def test_replace_item_keeps_id_spot_and_connections(tmp_path):
    client, app = make_client(tmp_path)
    board, store = app.state.board, app.state.store
    sid = store.create_session()["id"]
    add_item.operate(board, sid, title="Customer", kind="ellipse", body="Pays monthly", status="settled")
    add_item.operate(board, sid, title="Orders", depends_on=["n1"])
    add_item.operate(board, sid, title="Group", kind="frame", spans=["n1", "n2"])
    mark = draw_freehand.operate(board, sid, gesture="circle", target_id="n1")["stroke"]["id"]
    store.set_selection(sid, ["n1", mark])
    tools = app.state.runner.build_tools(sid)

    def replace(**args):
        result = asyncio.run(run_tool(tools, {"name": "replace_item", "arguments": json.dumps(args)}))
        return result["output"] if result["error"] else json.loads(result["output"])

    cylinder = {"type": "cylinder", "x": 0, "y": 0, "width": 90, "height": 110}
    with client.websocket_connect(f"/ws/{sid}") as ws:
        ws.receive_json()
        result = replace(item_id="Customer", title="Customer DB", kind="sketch", shapes_json=json.dumps([cylinder]))
        item = result["item"]
        assert (item["id"], item["kind"], item["shapes"], item["body"], item["status"]) == (
            "n1", "sketch", [cylinder], "", "assumed"
        )
        sync = ws.receive_json()
        assert sync["affected_ids"] == ["n1"]
        assert sync["board"]["strokes"] == []
        assert sync["board"]["session"]["selected_ids"] == ["n1"]
        assert len(sync["board"]["edges"]) == 1
        assert store.get_item(sid, "n3")["spans"] == ["n1", "n2"]
        assert sync["logs"][0]["result_summary"] == "Replaced n1 (Customer) with sketch: Customer DB"

    moved = replace(item_id="n1", title="Customer", kind="ellipse", near_id="n2", relation="below", keep_connections=False)
    assert moved["item"]["placement"]["ids"] == ["n2"] and moved["removed_edges"] == 1
    assert store.list_edges(sid) == []
    for bad in (
        {"item_id": "n1", "title": "Customer", "kind": "ellipse"},
        {"item_id": "n3", "title": "Group"},
        {"item_id": "n1", "title": "Split", "kind": "line"},
        {"item_id": "n9", "title": "Ghost"},
    ):
        assert isinstance(replace(**bad), str), bad
    assert store.get_item(sid, "n1")["title"] == "Customer"


def test_icons_are_validated_persisted_and_replaced(tmp_path):
    _, app = make_client(tmp_path)
    store = app.state.store
    sid = store.create_session()["id"]
    tools = app.state.runner.build_tools(sid)

    def call(name, **args):
        result = asyncio.run(run_tool(tools, {"name": name, "arguments": json.dumps(args)}))
        return result["output"] if result["error"] else json.loads(result["output"])

    assert call("add_item", title="Postgres", icon="Database")["item"]["icon"] == "database"
    assert call("add_item", title="Tests", kind="ellipse")["item"]["icon"] == ""
    for bad in ({"icon": "unicorn"}, {"icon": "check", "kind": "text"}, {"icon": 0}):
        assert "icon" in call("add_item", title="Bad", **bad), bad
    assert len(store.list_items(sid)) == 2

    assert call("replace_item", item_id="Tests", title="Tests", kind="ellipse", icon="check")["item"]["icon"] == "check"
    assert "No change" in call("replace_item", item_id="n2", title="Tests", kind="ellipse", icon="check")
    assert call("replace_item", item_id="Postgres", title="Postgres")["item"]["icon"] == ""
    assert [it.get("icon") for it in call("inspect_board")["items"]] == [None, "check"]
    # The icon lives in SQLite, so a fresh store over the same file reads it back.
    assert type(store)(store.db_path).get_item(sid, "n2")["icon"] == "check"


def test_fills_map_names_pass_hex_and_clear(tmp_path):
    _, app = make_client(tmp_path)
    store = app.state.store
    sid = store.create_session()["id"]
    tools = app.state.runner.build_tools(sid)

    def call(name, **args):
        result = asyncio.run(run_tool(tools, {"name": name, "arguments": json.dumps(args)}))
        return result["output"] if result["error"] else json.loads(result["output"])

    assert call("add_item", title="Database", fill="Blue")["item"]["fill"] == "#a5d8ff"
    assert call("add_item", title="Risk", kind="note", fill="#FF0000")["item"]["fill"] == "#ff0000"
    assert call("add_item", title="Cache", kind="ellipse")["item"]["fill"] == ""
    call("connect_items", from_id="Database", to_id="Cache")
    for bad in ({"fill": "teal"}, {"fill": "#fff"}, {"fill": "none"}, {"fill": "red", "kind": "text"}, {"fill": 0}):
        assert "fill" in call("add_item", title="Bad", **bad), bad
    assert len(store.list_items(sid)) == 3

    # Recolouring keeps the status, the arrows and the item's spot.
    before = store.get_item(sid, "n3")
    assert call("update_item", item_id="Cache", fill="green")["item"]["fill"] == "#b2f2bb"
    after = store.get_item(sid, "n3")
    assert (after["status"], after["placement"]) == (before["status"], before["placement"])
    assert len(store.list_edges(sid)) == 1
    assert "fill" in call("update_item", item_id="Cache", fill="mauve")
    assert "only drawn on" in call("update_item", item_id="Cache", kind="text", fill="red")
    assert [it.get("fill") for it in call("inspect_board")["items"]] == ["blue", "#ff0000", "green"]

    assert call("update_item", item_id="Database", fill="none")["item"]["fill"] == ""
    assert call("update_item", item_id="Risk", kind="text")["item"]["fill"] == ""
    assert call("replace_item", item_id="Cache", title="Cache", kind="diamond", fill="purple")["item"]["fill"] == "#d0bfff"
    assert type(store)(store.db_path).get_item(sid, "n3")["fill"] == "#d0bfff"
    assert "- assumed: Cache, purple fill" in board_snapshot(store.get_board(sid))


def test_fill_column_is_added_to_older_boards(tmp_path):
    _, app = make_client(tmp_path)
    store = app.state.store
    sid = store.create_session()["id"]
    store.add_item(sid, title="Old box")
    with store._connect() as conn:
        conn.execute("ALTER TABLE board_items DROP COLUMN fill")
    assert type(store)(store.db_path).get_item(sid, "n1")["fill"] == ""
