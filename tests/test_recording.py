import base64
import json

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.app import create_app
from backend.recording import redact

LOCAL = {"origin": "http://127.0.0.1:5173"}
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="


def test_record_only_between_start_and_stop(tmp_path):
    with TestClient(create_app(tmp_path / "test.sqlite3", enable_live_voice=False)) as client:
        sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]
        api = f"/api/sessions/{sid}/tools"
        url = f"/ws/{sid}/record"
        client.post(f"{api}/inspect_board", json={})
        assert not (tmp_path / "logs").exists()
        with client.websocket_connect(url, headers=LOCAL) as ws:
            path = tmp_path / "logs" / ws.receive_json()["run"]
            ws.send_json({"type": "user", "message": "Draw a box", "time": 1, "segmentId": "s1"})
            ws.send_json({"type": "agent", "message": "API_KEY=private", "time": 2})
            ws.send_json({"type": "frame", "png": PNG, "viewport": {"zoom": 1}})
            client.post(f"{api}/add_item", json={"args": {"title": "Box", "body": "Bearer private"}})
            client.post(f"{api}/update_item", json={"args": {"item_id": "missing", "status": "settled"}})
            ws.send_json({"type": "stop"})
            assert ws.receive_json() == {"type": "saved", "run": path.name}
        client.post(f"{api}/inspect_board", json={})
        events = [json.loads(line) for line in (path / "events.jsonl").read_text().splitlines()]
        assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
        assert [e["ms"] for e in events] == sorted(e["ms"] for e in events)
        calls = [e["tool"] for e in events if e["type"] == "tool"]
        assert [c["is_error"] for c in calls] == [False, True]
        assert calls[0]["result"]["item"]["title"] == "Box"
        assert calls[1]["result"]["error"]
        frame = next(e for e in events if e["type"] == "frame")
        assert (path / frame["screenshot"]).read_bytes() == base64.b64decode(PNG)
        assert "user: Draw a box" in (path / "transcript.txt").read_text()
        assert all(b"private" not in p.read_bytes() for p in path.iterdir())
        assert not json.loads((path / "board-start.json").read_text())["items"]
        assert len(json.loads((path / "board-end.json").read_text())["items"]) == 1
        summary = json.loads((path / "run.json").read_text())
        assert summary["session_id"] == sid and summary["status"] == "stopped"
        assert summary["events"]["tool"] == 2


@pytest.mark.parametrize("text", ["Auth Service", "OAuth login", "API Key Store", "the cookie banner",
                                  "Redis keeps the session token warm"])
def test_plain_mentions_of_auth_words_are_kept(text):
    assert redact(text) == text


@pytest.mark.parametrize("text", ["token: abc123", "password=hunter2", 'api_key = "x"',
                                  "Authorization: Bearer abc", "sk-abc123def"])
def test_secret_shapes_are_redacted(text):
    assert redact(text) == "[redacted]"


def test_isolated_runs_and_interrupted_connection(tmp_path):
    with TestClient(create_app(tmp_path / "test.sqlite3", enable_live_voice=False)) as client:
        sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]
        url = f"/ws/{sid}/record"
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(url, headers={"origin": "https://example.com"}):
                pass
        with client.websocket_connect(url, headers=LOCAL) as ws:
            first = tmp_path / "logs" / ws.receive_json()["run"]
            with client.websocket_connect(url, headers=LOCAL) as other, pytest.raises(WebSocketDisconnect):
                other.receive_json()
        assert json.loads((first / "run.json").read_text())["status"] == "disconnected"
        with client.websocket_connect(url, headers=LOCAL) as ws:
            assert ws.receive_json()["run"] != first.name


def test_voice_feedback_includes_the_response_after_board_audit(tmp_path):
    import asyncio

    from backend.agent import LiveSessionHost
    from backend.recording import Recordings, Run
    from backend.tool_errors import ToolFeedback

    app = create_app(tmp_path / "test.sqlite3", enable_live_voice=False)
    store, runner = app.state.store, app.state.runner
    sid = store.create_session()["id"]
    recorder = Recordings(store)
    run = recorder.active[sid] = Run(recorder.root, store.get_board(sid))
    tools = runner.build_tools(sid)
    host = LiveSessionHost(sid, "room", tools, app.state.board, ToolFeedback(runner, sid, tools), recorder.record)
    asyncio.run(host._voice_tool({"name": "add_item", "arguments": '{"body":"no title"}'}))
    event = json.loads((run.path / "events.jsonl").read_text().splitlines()[-1])
    assert event["type"] == "voice_tool" and event["error"]
    assert event["arguments"] == {"body": "no title"}
    assert event["output"]["next"].startswith("Retry add_item")
