"""FastAPI application owning sessions, LiveKit tokens, WebSocket sync, and SQLite."""

import asyncio
import json
import os
import subprocess
import time
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.agent import AuditedToolRunner, LiveSessionHost, mint_livekit_token
from backend.tool_errors import ToolFeedback
from backend.board import BoardError, BoardService
from backend.db import DEFAULT_DB_PATH, Store
from backend.local_agent import LocalAgent
from backend.recording import Recordings
from backend.tools import TOOLS

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIST_DIR = ROOT_DIR / "frontend" / "dist"
load_dotenv(ROOT_DIR / ".secrets" / ".env.local")
load_dotenv(ROOT_DIR / ".env.local")


def read_build_info():
    """Returns pinned git commit and build timestamp from env, .build-info.json, or local git."""
    info = {}
    info_file = ROOT_DIR / ".build-info.json"
    if info_file.is_file():
        try:
            info = json.loads(info_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            info = {}
    commit = os.getenv("GIT_COMMIT") or info.get("git_commit")
    if not commit:
        try:
            commit = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT_DIR, timeout=1, stderr=subprocess.DEVNULL, text=True
            ).strip()
        except (OSError, subprocess.SubprocessError):
            commit = "unknown"
    build_time = os.getenv("BUILD_TIME") or info.get("build_time")
    return {"git_commit": commit, "build_time": build_time}


# Pen gestures the canvas recognizes on an item: circling picks it, striking through rejects it.
GESTURES = {"circle", "strike"}


class CreateSessionRequest(BaseModel):
    title: str = "Whiteboard session"
    connect_voice: bool = True


class ToolCallRequest(BaseModel):
    args: dict = {}


class PauseRequest(BaseModel):
    paused: bool


class ConnectionHub:
    """Tracks browser WebSocket clients per session."""

    def __init__(self):
        self.sockets = {}

    async def connect(self, session_id, ws):
        await ws.accept()
        self.sockets.setdefault(session_id, set()).add(ws)

    def disconnect(self, session_id, ws):
        group = self.sockets.get(session_id)
        if group:
            group.discard(ws)
            if not group:
                self.sockets.pop(session_id, None)

    # Returns how many browsers received the payload.
    async def broadcast(self, session_id, payload):
        dead = []
        sockets = list(self.sockets.get(session_id, ()))
        for ws in sockets:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(session_id, ws)
        return len(sockets) - len(dead)


def affected_item_ids(before, after):
    """Lists the items a tool call created or changed, by diffing board snapshots.

    Works for any tool. A new or relabelled edge touches both endpoints, and so
    does an edge removed between two items that stay. A new or moved item placed
    relative to others touches them because they may move aside. Deleted items
    drop out because only items still on the board are reported.
    """
    old_items = {it["id"]: it for it in (before or {}).get("items", [])}
    old_edges = {e["id"]: e for e in (before or {}).get("edges", [])}
    new_edges = {e["id"] for e in after["edges"]}
    touched = {it["id"] for it in after["items"] if old_items.get(it["id"]) != it}
    for item in after["items"]:
        old = old_items.get(item["id"])
        if not old or old.get("placement") != item.get("placement"):
            touched.update((item.get("placement") or {}).get("ids", []))
    for edge in after["edges"]:
        if old_edges.get(edge["id"]) != edge:
            touched.update((edge["from_id"], edge["to_id"]))
    kept = {it["id"] for it in after["items"]}
    for edge_id, edge in old_edges.items():
        if edge_id not in new_edges and {edge["from_id"], edge["to_id"]} <= kept:
            touched.update((edge["from_id"], edge["to_id"]))
    return [it["id"] for it in after["items"] if it["id"] in touched]


def affected_stroke_ids(before, after):
    """Lists the freehand strokes a tool call drew, each with the item it is anchored to."""
    old = {s["id"] for s in (before or {}).get("strokes", [])}
    ids = []
    for stroke in after["strokes"]:
        if stroke["id"] not in old:
            ids += [i for i in (stroke["target_id"], stroke["id"]) if i]
    return ids


def create_app(db_path=DEFAULT_DB_PATH, enable_live_voice=True):
    store = Store(db_path=db_path)
    board_service = BoardService(store)
    hub = ConnectionHub()
    recordings = Recordings(store)
    live_hosts = {}

    async def on_board_changed(session_id, entry, result, before):
        board = store.get_board(session_id)
        logs = store.list_logs(session_id)
        recordings.record(session_id, "tool", tool={**entry, "result": result})
        # Send each full output once. Only summaries persist in the audit history.
        for log in logs:
            if log["id"] == entry["id"]:
                log["result"] = result
                break
        # A camera move from zoom_board. The sync after it touches no items, so the camera stays where this puts it.
        if "viewport" in result:
            await hub.broadcast(session_id, {"type": "viewport", **result["viewport"]})
        return await hub.broadcast(
            session_id,
            {
                "type": "board_sync",
                "trigger": entry["tool_name"],
                "affected_ids": (
                    [] if before is None else affected_item_ids(before, board) + affected_stroke_ids(before, board)
                ),
                "log_id": entry["id"],
                "board": board,
                "logs": logs,
            },
        )

    async def on_project_result(job, result):
        sid = job["session_id"]
        entry = store.log_tool(
            sid, "local_agent_result", {"job_id": job["id"], "question": job["question"]},
            result.get("answer") or result["error"], (time.time() - job["created_at"]) * 1000,
            is_error=result["status"] == "error",
        )
        host = live_hosts.get(sid)
        if host:
            host.project_result(job["question"], result)
        await on_board_changed(sid, entry, result, None)

    local_agent = LocalAgent(store, on_project_result)
    runner = AuditedToolRunner(store, board_service, local_agent, on_board_changed=on_board_changed)

    @asynccontextmanager
    async def lifespan(_app):
        await local_agent.sync_login()
        local_agent.resume()
        try:
            yield
        finally:
            await local_agent.close()
            for host in list(live_hosts.values()):
                await host.stop()
            live_hosts.clear()

    build_info = read_build_info()
    app = FastAPI(title="Whiteboard Thinking Partner", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def add_commit_header(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Git-Commit"] = build_info["git_commit"]
        return response
    app.websocket("/ws/{session_id}/record")(recordings.connect)
    app.state.store = store
    app.state.board = board_service
    app.state.runner = runner
    app.state.live_hosts = live_hosts
    app.state.hub = hub

    @app.get("/api/health")
    async def health():
        await local_agent.sync_login()
        return {
            "ok": True,
            "git_commit": build_info["git_commit"],
            "build_time": build_info["build_time"],
            "has_livekit": bool(os.getenv("LIVEKIT_URL") and os.getenv("LIVEKIT_API_KEY") and os.getenv("LIVEKIT_API_SECRET")),
            "has_mazed": bool(os.getenv("MAZED_API_KEY")),
            "local_agent_model": local_agent.model_name,
        }

    async def start_voice_for_session(session_id, room_name):
        livekit_url = os.getenv("LIVEKIT_URL", "")
        if not (enable_live_voice and livekit_url and os.getenv("LIVEKIT_API_KEY")):
            return None, False, "Voice credentials missing in backend."
        old_host = live_hosts.pop(session_id, None)
        if old_host:
            await old_host.stop()
        try:
            user_token = mint_livekit_token(room_name, f"user-{session_id}", name="User")
            tools = runner.build_tools(session_id)
            host = LiveSessionHost(
                session_id, room_name, tools, board_service,
                feedback=ToolFeedback(runner, session_id, tools), record=recordings.record,
            )
            await host.start()
            live_hosts[session_id] = host

            async def _watch_closed():
                if host.percept:
                    await host.percept.wait_closed()
                if live_hosts.get(session_id) is host:
                    live_hosts.pop(session_id, None)
                    await host.stop()

            asyncio.create_task(_watch_closed())
            return user_token, True, None
        except Exception as exc:
            return None, False, str(exc)

    @app.post("/api/sessions")
    async def create_session(req: CreateSessionRequest):
        session = store.create_session(title=req.title)
        session_id = session["id"]
        room_name = session["room_name"]
        livekit_url = os.getenv("LIVEKIT_URL", "")
        user_token = None
        voice_ready = False
        voice_error = None

        if req.connect_voice:
            user_token, voice_ready, voice_error = await start_voice_for_session(session_id, room_name)

        return {
            "session": session,
            "livekit_url": livekit_url,
            "user_token": user_token,
            "voice_ready": voice_ready,
            "voice_error": voice_error,
            "board": store.get_board(session_id),
            "logs": store.list_logs(session_id),
        }

    @app.post("/api/sessions/{session_id}/voice")
    async def attach_voice(session_id: str):
        session = store.get_session(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        user_token, voice_ready, voice_error = await start_voice_for_session(
            session_id, session["room_name"]
        )
        return {
            "session": session,
            "livekit_url": os.getenv("LIVEKIT_URL", ""),
            "user_token": user_token,
            "voice_ready": voice_ready,
            "voice_error": voice_error,
        }

    @app.post("/api/sessions/{session_id}/stop")
    async def stop_session(session_id: str):
        host = live_hosts.pop(session_id, None)
        if host:
            await host.stop()
        return {"stopped": True}

    # Mute All. The browser mutes both audio directions itself, this silences Percept-1.
    @app.post("/api/sessions/{session_id}/pause")
    async def pause_session(session_id: str, req: PauseRequest):
        host = live_hosts.get(session_id)
        if host:
            await host.set_paused(req.paused)
        return {"paused": bool(host) and req.paused}

    @app.get("/api/sessions/{session_id}")
    async def get_session(session_id: str):
        board = store.get_board(session_id)
        if not board:
            raise HTTPException(status_code=404, detail="Session not found")
        return {"board": board, "logs": store.list_logs(session_id)}

    @app.get("/api/sessions/{session_id}/logs")
    async def get_logs(session_id: str):
        if not store.get_session(session_id):
            raise HTTPException(status_code=404, detail="Session not found")
        return {"logs": store.list_logs(session_id)}

    @app.get("/api/sessions/{session_id}/export", response_class=PlainTextResponse)
    async def export_session(session_id: str):
        try:
            markdown = TOOLS["export_decision_markdown"].operate(board_service, session_id)["markdown"]
        except BoardError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return PlainTextResponse(
            content=markdown,
            headers={"Content-Disposition": f'attachment; filename="decision-summary-{session_id}.md"'},
        )

    @app.post("/api/sessions/{session_id}/tools/{tool_name}")
    async def invoke_tool(session_id: str, tool_name: str, req: ToolCallRequest):
        if not store.get_session(session_id):
            raise HTTPException(status_code=404, detail="Session not found")
        tool = TOOLS.get(tool_name)
        if not hasattr(tool, "operate"):
            raise HTTPException(status_code=400, detail=f"Unknown tool: {tool_name}")
        try:
            result = await runner.run(session_id, tool_name, req.args, lambda: tool.operate(board_service, session_id, **req.args), agent=False)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "result": result,
            "board": store.get_board(session_id),
            "logs": store.list_logs(session_id),
        }

    # A pen gesture the user finished on the canvas, detected in the browser. It is logged for
    # the debug panel and, during a call, makes Percept-1 react without waiting for speech.
    async def handle_gesture(session_id, gesture, item_id):
        if gesture not in GESTURES:
            return
        try:
            item = board_service.resolve_item(session_id, item_id)
        except BoardError:
            return
        host = live_hosts.get(session_id)
        reacted = bool(host) and await host.react_to_gesture(gesture, item)
        verb = "Circled" if gesture == "circle" else "Struck through"
        entry = store.log_tool(
            session_id,
            "gesture",
            {"gesture": gesture, "item_id": item["id"], "agent_reacts": reacted},
            f"{verb} {item['id']}: {item['title']}",
            0.0,
        )
        await on_board_changed(session_id, entry, {"agent_reacts": reacted}, None)

    @app.websocket("/ws/{session_id}")
    async def websocket_endpoint(ws: WebSocket, session_id: str):
        board = store.get_board(session_id)
        if not board:
            await ws.close(code=4404)
            return
        await hub.connect(session_id, ws)
        await ws.send_json(
            {
                "type": "board_sync",
                "trigger": "connect",
                "board": board,
                "logs": store.list_logs(session_id),
            }
        )
        try:
            while True:
                msg = await ws.receive_json()
                if msg.get("type") == "selection_changed":
                    store.set_selection(session_id, msg.get("selected_ids", []), msg.get("selected_edges", []))
                    recordings.record(session_id, "selection", ids=msg.get("selected_ids", []), edges=msg.get("selected_edges", []))
                elif msg.get("type") == "gesture":
                    await handle_gesture(session_id, msg.get("gesture"), msg.get("item_id"))
                elif msg.get("type") == "layout_report":
                    runner.verify.report(session_id, msg.get("log_id"), msg)
        except WebSocketDisconnect:
            pass
        finally:
            hub.disconnect(session_id, ws)

    if FRONTEND_DIST_DIR.is_dir():
        dist_root = FRONTEND_DIST_DIR.resolve()
        assets_dir = dist_root / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path in ("api", "ws") or full_path.startswith(("api/", "ws/")):
                raise HTTPException(status_code=404, detail="Not found")
            if full_path:
                candidate = (dist_root / full_path).resolve()
                if candidate.is_file() and dist_root in candidate.parents:
                    return FileResponse(candidate)
            return FileResponse(dist_root / "index.html")

    return app


app = create_app()
