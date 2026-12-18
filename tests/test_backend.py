"""Focused tests for FastAPI backend, SQLite store, dependency ripple, and Mazed tools."""

from fastapi.testclient import TestClient
from livekit.plugins.mazed._tools import tool_schemas

from backend.app import create_app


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

    # Crossing out n1 flags n2 and n3 transitively, leaving n4 untouched.
    strike = client.post(
        f"/api/sessions/{session_id}/tools/strike_item",
        json={"args": {"item_id": n1, "reason": "Founders dominate live votes"}},
    )
    assert strike.status_code == 200
    payload = strike.json()["result"]
    assert payload["struck"]["status"] == "struck"
    flagged_ids = {item["id"] for item in payload["flagged_dependents"]}
    assert flagged_ids == {n2, n3}
    assert payload["untouched_ids"] == [n4]

    # Audit log captures every tool call with latency_ms.
    logs = client.get(f"/api/sessions/{session_id}/logs").json()["logs"]
    assert len(logs) == 5
    assert logs[0]["tool_name"] == "strike_item"
    assert logs[0]["latency_ms"] >= 0
    assert logs[0]["is_error"] is False

    # Markdown export includes settled, flagged, and struck sections.
    md = client.get(f"/api/sessions/{session_id}/export")
    assert md.status_code == 200
    text = md.text
    assert "# Q3 Roadmap" in text
    assert "## Decided" in text
    assert "Book room for Tuesday" in text
    assert "## Needs Review (Affected by Cross-Out)" in text
    assert "30-min voting block" in text
    assert "Use anonymous ranking (flips if team size is under 4)" in text
    assert "## Crossed Out" in text

    # update_item(status="struck") is rejected in favor of strike_item; unknown deps fail cleanly.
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
        "add_item",
        "update_item",
        "connect_items",
        "strike_item",
        "inspect_board",
        "export_decision_markdown",
    }
