"""One append-only debug log per recording socket."""

import base64
import json
import logging
import re
import subprocess
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from fastapi import WebSocket, WebSocketDisconnect

from backend.agent import SYSTEM_INSTRUCTIONS

ROOT = Path(__file__).resolve().parents[1]
SECRET_KEY = re.compile(r"token|passw(?:or)?d|secret|credential|(?:api|access|private)[-_ ]?key|authorization|cookie|^auth$", re.I)
SECRET_TEXT = re.compile(
    r"""(?:token|passw(?:or)?d|secret|credentials?|(?:api|access|private)[-_ ]?key|authorization|cookie|auth)["']?(?:\s*[:=]|\s+\S)"""
    r"|\b(?:bearer|basic)\s+\S+|://[^\s/]+@|\b(?:eyJ[\w-]+\.[\w-]+\.|sk-|gh[pousr]_|github_pat_|AKIA)[\w-]+|BEGIN [\w ]*PRIVATE KEY",
    re.I,
)


def redact(value):
    if isinstance(value, dict):
        return {key: "[redacted]" if SECRET_KEY.search(key) else redact(v) for key, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, str) and SECRET_TEXT.search(value):
        return "[redacted]"
    return value


def revision():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=1, stderr=subprocess.DEVNULL, text=True).strip()

    try:
        return {"commit": git("rev-parse", "HEAD"), "dirty": bool(git("status", "--porcelain", "--", "backend", "frontend"))}
    except (OSError, subprocess.SubprocessError):
        return None


class Run:
    def __init__(self, root, board):
        now = datetime.now(timezone.utc)
        sid = board["session"]["id"]
        self.path = root / f"{now:%Y%m%dT%H%M%SZ}-{sid}-{uuid.uuid4().hex[:6]}"
        self.path.mkdir(parents=True)
        self.start = time.monotonic()
        self.seq = 0
        self.failed = False
        self.counts = Counter()
        self.summary = {
            "version": 1, "run": self.path.name, "session_id": sid, "started_at": now.isoformat(),
            "revision": revision(), "status": "recording",
        }
        self.save_json("run.json", self.summary)
        self.save_json("board-start.json", board)
        (self.path / "instructions.txt").write_text(SYSTEM_INSTRUCTIONS + "\n", encoding="utf-8")
        self.write("start", board="board-start.json")

    def save_json(self, name, data):
        (self.path / name).write_text(json.dumps(redact(data), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def write(self, kind, **fields):
        self.seq += 1
        self.counts[kind] += 1
        elapsed = round((time.monotonic() - self.start) * 1000)
        event = redact({"seq": self.seq, "ms": elapsed, "type": kind, **fields})
        with (self.path / "events.jsonl").open("a", encoding="utf-8") as out:
            out.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")
        if kind in {"user", "agent"}:
            with (self.path / "transcript.txt").open("a", encoding="utf-8") as out:
                out.write(f"[{elapsed / 1000:.3f}s] {kind}: {event['message']}\n")
        if kind == "end":
            self.save_json("run.json", {**self.summary, "status": fields["reason"],
                                        "duration_ms": elapsed, "events": self.counts})

    def frame(self, msg):
        image = msg.get("png")
        filename = None
        if image:
            raw = base64.b64decode(image, validate=True)
            if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("Invalid screenshot")
            filename = f"{self.seq + 1:06}.png"
            (self.path / filename).write_bytes(raw)
        self.write("frame", viewport=msg["viewport"], screenshot=filename)


class Recordings:
    def __init__(self, store):
        self.store = store
        self.root = Path(store.db_path).parent / "logs"
        self.active = {}

    def record(self, sid, kind, **fields):
        run = self.active.get(sid)
        if run and not run.failed:
            try:
                if kind == "voice_tool":
                    for key in ("arguments", "output"):
                        if isinstance(fields[key], str):
                            try:
                                fields[key] = json.loads(fields[key])
                            except ValueError:
                                pass  # Plain text results and malformed arguments are useful too.
                run.write(kind, **fields)
            except (OSError, ValueError, TypeError):
                # Disk errors must never change the outcome of an audited tool call.
                run.failed = True
                logging.exception("Could not save recording event")

    async def connect(self, ws: WebSocket, session_id: str):
        origin = ws.headers.get("origin", "")
        if not re.fullmatch(r"https?://(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?", origin):
            await ws.close(code=4403)
            return
        await ws.accept()
        board = self.store.get_board(session_id)
        if not board or session_id in self.active:
            await ws.close(code=4404 if not board else 4409)
            return
        reason = "disconnected"
        try:
            run = Run(self.root, board)
            self.active[session_id] = run
            await ws.send_json({"type": "started", "run": run.path.name})
            while True:
                msg = await ws.receive_json()
                if run.failed:
                    raise OSError("Recording failed")
                kind = msg["type"]
                if kind == "stop":
                    reason = "stopped"
                    break
                if kind == "frame":
                    run.frame(msg)
                elif kind == "voice":
                    run.write(kind, state=msg["state"])
                elif kind in ("agent", "user", "session"):
                    run.write(kind, message=msg["message"], error=msg.get("error", False),
                              segment_id=msg.get("segmentId"), time=msg["time"])
                elif kind != "ping":
                    raise ValueError("Unexpected event")
        except WebSocketDisconnect:
            return
        except (KeyError, OSError, TypeError, ValueError):
            reason = "failed"
            await ws.close(code=1011)
            return
        finally:
            run = self.active.pop(session_id, None)
            if run and not run.failed:
                run.save_json("board-end.json", self.store.get_board(session_id))
                run.write("end", reason=reason, board="board-end.json")
        await ws.send_json({"type": "saved", "run": run.path.name})
        await ws.close()
