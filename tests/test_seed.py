"""Guards the shared seed board that agents use to drive the app (drive.mjs seed)."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.board import VALID_KINDS, VALID_STATUSES

SEED = Path(__file__).resolve().parent.parent / ".agents/skills/hackathon-implement/seed.json"


def test_seed_covers_every_kind_and_status(tmp_path):
    """A new kind or status fails here until seed.json puts one on the board."""
    client = TestClient(create_app(db_path=tmp_path / "seed.sqlite3", enable_live_voice=False))
    sid = client.post("/api/sessions", json={"connect_voice": False}).json()["session"]["id"]
    for tool, args in json.loads(SEED.read_text()):
        res = client.post(f"/api/sessions/{sid}/tools/{tool}", json={"args": args})
        assert res.status_code == 200, f"{tool} {args}: {res.text}"

    board = client.get(f"/api/sessions/{sid}").json()["board"]
    assert {item["kind"] for item in board["items"]} == VALID_KINDS
    assert {item["status"] for item in board["items"]} == VALID_STATUSES
    assert board["edges"]
