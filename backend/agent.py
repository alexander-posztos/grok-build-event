"""Percept-1 session runner and audited whiteboard tool bindings."""

import os
import time
from livekit import api as lk_api
from livekit import rtc
from livekit.agents import ToolError, function_tool
from livekit.plugins import mazed

from backend.board import BoardError, parse_shapes_json

SYSTEM_INSTRUCTIONS = """You are a sharp, collaborative thinking partner on a shared Excalidraw whiteboard.
This is a natural back-and-forth conversation, not an interview or questionnaire. Keep your voice turns short and direct.

Core rules:
1. Reduce decision fatigue. Assume low-stakes, easy-to-undo details yourself and add them to the board with status="assumed".
2. Only ask the user about consequential commitments (money, people, hard-to-reverse choices) and put them on the board with status="open".
3. Whenever you surface an open decision, recommend one clear choice and state the condition that would flip your recommendation.
4. Draw and write live when it clarifies the discussion (cards, notes, bullet_list, sketch) and connect dependent items with connect_items so the board tracks what relies on what.
5. When the user explicitly rejects an item while pointing, circling, or speaking ("not this one", "drop this", "cross this out"), call inspect_board if unsure of the ID, then call strike_item on it so dependent notes are automatically flagged, and explain briefly what changed while keeping unrelated parts intact. Never strike an item when the user only points to ask about or explain it.
6. Stay quiet when the user is thinking out loud. If they ask "where were we", give a concise spoken recap of what is settled and what is still open.

Using the board tools correctly:
- Item ids look like n1, n2, n3 and are returned by every add_item call and by inspect_board. Only ever pass ids you got from a tool result. Never guess, invent, or derive an id, and never pass a title where an id is expected.
- If a tool call returns an error, the board did not change. Fix the arguments (the error lists the real ids) and retry before saying anything. Never tell the user something is done when the tool call failed.
- To draw, use kind="sketch" with shapes_json describing real shapes. "Two circles" means two ellipse shapes. An architecture diagram means one box per component, a text label per box (or box labels), and arrow shapes between them. Never describe a drawing in title or body text instead of drawing it."""


def mint_livekit_token(room_name, identity, name=None):
    api_key = os.getenv("LIVEKIT_API_KEY", "")
    api_secret = os.getenv("LIVEKIT_API_SECRET", "")
    if not api_key or not api_secret:
        raise RuntimeError("LIVEKIT_API_KEY and LIVEKIT_API_SECRET must be set")
    token = (
        lk_api.AccessToken(api_key, api_secret)
        .with_identity(identity)
        .with_name(name or identity)
        .with_grants(
            lk_api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=True,
            )
        )
    )
    return token.to_jwt()


class AuditedToolRunner:
    """Executes board tools, records SQLite latency/audit logs, and notifies WS clients."""

    def __init__(self, store, board_service, on_board_changed=None):
        self.store = store
        self.board = board_service
        self.on_board_changed = on_board_changed

    async def run(self, session_id, tool_name, args, fn):
        started = time.perf_counter()
        try:
            result = fn()
        except Exception as exc:
            message = str(exc) if isinstance(exc, (BoardError, TypeError)) else "Tool execution failed"
            await self._record(session_id, tool_name, args, started, {"error": message}, message)
            if isinstance(exc, BoardError):
                raise ToolError(message) from exc
            raise

        await self._record(session_id, tool_name, args, started, result)
        return result

    async def _record(self, session_id, tool_name, args, started, result, error=None):
        latency_ms = (time.perf_counter() - started) * 1000.0
        summary = error if error is not None else self._summarize(tool_name, result)
        entry = self.store.log_tool(session_id, tool_name, args, summary, latency_ms, is_error=error is not None)
        if self.on_board_changed:
            await self.on_board_changed(session_id, entry, result)

    def _summarize(self, tool_name, result):
        if tool_name == "add_item":
            it = result["item"]
            return f"Added {it['id']} ({it['status']}): {it['title']}"
        if tool_name == "update_item":
            it = result["item"]
            return f"Updated {it['id']} ({it['status']}): {it['title']}"
        if tool_name == "connect_items":
            e = result["edge"]
            return result.get("message") or f"Connected {e['from_id']} -> {e['to_id']}"
        if tool_name == "strike_item":
            flagged = ", ".join(f["id"] for f in result["flagged_dependents"]) or "none"
            return f"Struck {result['struck']['id']}; flagged {flagged}"
        if tool_name == "inspect_board":
            return f"Inspected {len(result['items'])} items, selection={result['selected_ids']}"
        if tool_name == "export_decision_markdown":
            return f"Exported {len(result['markdown'])} chars of Markdown"
        return "ok"

    def build_tools(self, session_id):
        runner = self

        @function_tool
        async def add_item(
            title: str,
            body: str = "",
            kind: str = "card",
            status: str = "assumed",
            recommendation: str = "",
            flip_condition: str = "",
            near_id: str = "",
            depends_on: list[str] | None = None,
            shapes_json: str = "",
        ) -> dict:
            """Add a card, note, bullet_list, or sketch to the whiteboard.

            Use status="assumed" for low-stakes AI defaults, status="open" for
            decisions needing the user (include recommendation and flip_condition),
            or status="settled" for confirmed choices.

            For kind="bullet_list", put one entry per line in body.
            For kind="sketch", shapes_json is required: a JSON array of shapes
            drawn as real, editable Excalidraw elements. Shape objects:
            {"type":"rectangle"|"ellipse"|"diamond","x":0,"y":0,"width":120,"height":80,"label":"optional"},
            {"type":"arrow"|"line","x1":0,"y1":0,"x2":100,"y2":0,"label":"optional"},
            {"type":"text","x":0,"y":0,"text":"..."}. Coordinates are local to
            the sketch and start at 0,0.
            """
            args = {
                "title": title,
                "body": body,
                "kind": kind,
                "status": status,
                "recommendation": recommendation,
                "flip_condition": flip_condition,
                "near_id": near_id,
                "depends_on": depends_on or [],
                "shapes_json": shapes_json,
            }

            def _call():
                shapes = parse_shapes_json(shapes_json)
                call_args = {k: v for k, v in args.items() if k != "shapes_json"}
                return runner.board.add_item(session_id, shapes=shapes or None, **call_args)

            return await runner.run(session_id, "add_item", args, _call)

        @function_tool
        async def update_item(
            item_id: str,
            title: str = "",
            body: str = "",
            status: str = "",
            recommendation: str = "",
            flip_condition: str = "",
        ) -> dict:
            """Update an existing whiteboard item's text, recommendation, or status."""
            args = {
                "item_id": item_id,
                "title": title,
                "body": body,
                "status": status,
                "recommendation": recommendation,
                "flip_condition": flip_condition,
            }
            return await runner.run(
                session_id,
                "update_item",
                args,
                lambda: runner.board.update_item(
                    session_id,
                    item_id,
                    title=title or None,
                    body=body if body != "" else None,
                    status=status or None,
                    recommendation=recommendation if recommendation != "" else None,
                    flip_condition=flip_condition if flip_condition != "" else None,
                ),
            )

        @function_tool
        async def connect_items(
            from_id: str,
            to_id: str,
            label: str = "",
            is_dependency: bool = True,
        ) -> dict:
            """Connect two whiteboard items with an arrow. Set is_dependency=True when to_id depends on from_id.

            from_id and to_id must be real item ids (n1, n2, ...) returned by
            add_item or inspect_board, never invented ids or titles.
            """
            args = {
                "from_id": from_id,
                "to_id": to_id,
                "label": label,
                "is_dependency": is_dependency,
            }
            return await runner.run(
                session_id,
                "connect_items",
                args,
                lambda: runner.board.connect_items(session_id, **args),
            )

        @function_tool
        async def strike_item(item_id: str, reason: str = "") -> dict:
            """Cross out an item and flag every downstream item that depends on it."""
            args = {"item_id": item_id, "reason": reason}
            return await runner.run(
                session_id,
                "strike_item",
                args,
                lambda: runner.board.strike_item(session_id, item_id, reason=reason),
            )

        @function_tool
        async def inspect_board() -> dict:
            """Read all items, dependency edges, and the user's currently selected item IDs."""
            return await runner.run(
                session_id,
                "inspect_board",
                {},
                lambda: runner.board.inspect_board(session_id),
            )

        @function_tool
        async def export_decision_markdown() -> dict:
            """Generate a Markdown decision summary of Decided, Open, Flagged, and Assumed items."""
            return await runner.run(
                session_id,
                "export_decision_markdown",
                {},
                lambda: {"markdown": runner.board.export_markdown(session_id)},
            )

        return [
            add_item,
            update_item,
            connect_items,
            strike_item,
            inspect_board,
            export_decision_markdown,
        ]


class LiveSessionHost:
    """Manages an in-process LiveKit room + Mazed PerceptSession for a session."""

    def __init__(self, session_id, room_name, tools):
        self.session_id = session_id
        self.room_name = room_name
        self.tools = tools
        self.room = None
        self.percept = None

    async def start(self):
        livekit_url = os.getenv("LIVEKIT_URL", "")
        if not livekit_url or not os.getenv("MAZED_API_KEY"):
            raise RuntimeError("LIVEKIT_URL and MAZED_API_KEY must be set")

        token = mint_livekit_token(self.room_name, f"host-{self.session_id}", name="Board Host")
        self.room = rtc.Room()
        try:
            await self.room.connect(livekit_url, token)

            self.percept = mazed.PerceptSession(
                instructions=SYSTEM_INSTRUCTIONS,
                tools=self.tools,
                voice="sophie",
                greet=True,
                participant_identity=f"user-{self.session_id}",
            )
            await self.percept.start(self.room)
        except Exception:
            await self.stop()
            raise

    async def stop(self):
        if self.percept:
            try:
                await self.percept.aclose()
            finally:
                self.percept = None
        if self.room:
            try:
                await self.room.disconnect()
            finally:
                self.room = None
