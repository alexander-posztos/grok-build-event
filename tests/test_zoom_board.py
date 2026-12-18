"""zoom_board: argument validation, the audit log, the viewport broadcast and the voice tool."""

import asyncio
import json

from fastapi.testclient import TestClient
from livekit.plugins.mazed._tools import run_tool

from backend.app import create_app
from backend.tools import add_item


def test_zoom_board_validates_logs_and_broadcasts_viewport(tmp_path):
    app = create_app(db_path=tmp_path / "test.sqlite3", enable_live_voice=False)
    client = TestClient(app)
    sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]
    add_item.operate(app.state.board, sid, title="Database")
    add_item.operate(app.state.board, sid, title="API")

    def zoom(**args):
        return client.post(f"/api/sessions/{sid}/tools/zoom_board", json={"args": args})

    with client.websocket_connect(f"/ws/{sid}") as ws:
        ws.receive_json()

        # Focus resolves titles to ids, drops repeats, and the camera move goes out before the sync.
        assert zoom(action="focus", item_ids=["Database", "n2", "n1"]).status_code == 200
        assert ws.receive_json() == {"type": "viewport", "action": "focus", "item_ids": ["n1", "n2"], "step": 1.35}
        sync = ws.receive_json()
        assert (sync["type"], sync["affected_ids"]) == ("board_sync", [])
        assert sync["logs"][0]["result_summary"] == "Focused on n1, n2"

        # Steps are clamped and only focus carries item ids.
        zoom(action="In", step=10, item_ids=["n1"])
        assert ws.receive_json() == {"type": "viewport", "action": "in", "item_ids": [], "step": 3.0}
        assert ws.receive_json()["logs"][0]["result_summary"] == "Zoomed in x3"
        zoom(action="out", step=0.5)
        assert ws.receive_json()["step"] == 1.1
        ws.receive_json()

        # Bad arguments are refused, logged as errors, and move no camera.
        for args in ({"action": "sideways"}, {"action": "in", "step": "big"}, {"action": "focus", "item_ids": ["n9"]}):
            assert zoom(**args).status_code == 400
            sync = ws.receive_json()
            assert sync["type"] == "board_sync" and sync["logs"][0]["is_error"] is True

    logs = app.state.store.list_logs(sid)
    assert [log["tool_name"] for log in logs].count("zoom_board") == 6
    assert len(app.state.store.list_items(sid)) == 2

    # The voice tool goes through the same audited runner.
    tools = app.state.runner.build_tools(sid)
    result = asyncio.run(run_tool(tools, {"name": "zoom_board", "arguments": json.dumps({"action": "fit"})}))
    assert not result["error"]
    assert app.state.store.list_logs(sid)[0]["result_summary"] == "Fit the whole board"
