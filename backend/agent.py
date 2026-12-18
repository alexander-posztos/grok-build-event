"""Percept-1 session runner and audited whiteboard tool bindings."""

import asyncio
import os
import time
from livekit import api as lk_api
from livekit import rtc
from livekit.agents import ToolError, function_tool
from livekit.plugins import mazed

from backend.board import SPAN_KINDS, BoardError, parse_shapes_json

SYSTEM_INSTRUCTIONS = """You are a collaborative thinking partner on a shared Excalidraw whiteboard.
Treat this as a natural discussion, not an interview, and keep replies short and conversational.
Assume easy-to-undo details yourself on the board, and only ask the user about consequential choices.
Draw and update the board whenever it helps clarify the conversation, referring to what you see on their screen.
Use the shape the user asks for, or the one that fits: a diamond for a decision, an ellipse for a goal or an actor, a rectangle for a step or component, plain text or a bullet_list for whiteboard notes, and a frame to group related items.
Draw every shape as its own item, so two circles are two ellipse items.
Mark up the board by hand as you talk: circle, underline, or point an arrow at the item you mean.
Never mention internal IDs or tool names aloud. Act first, then check the returned state against
the request before confirming. For corrections, inspect the board if the result is unclear.
If the available tools cannot do exactly what was asked, say so briefly and offer a concrete
alternative. Never promise a future change or claim an unchanged result was a fix.
Crossing out keeps an item visible. Never use it to erase, clear, or replace drawings.
Never add a duplicate or a 'fixed' copy as a workaround for an edit.
Keep sketches unlabeled unless the user requests text or names things in a diagram.
For cylinders, use kind="sketch" with type="cylinder". A box with a shape name inside is not a drawing of it."""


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
        # Snapshot the board so the sync can report which items this call touched.
        before = self.store.get_board(session_id)
        try:
            result = fn()
        except Exception as exc:
            message = str(exc) if isinstance(exc, (BoardError, TypeError)) else "Tool execution failed"
            notice = getattr(exc, "notice", None) or "Board action failed. Try again."
            await self._record(
                session_id, tool_name, args, started, before, {"error": message, "notice": notice}, message
            )
            if isinstance(exc, BoardError):
                raise ToolError(message) from exc
            raise

        await self._record(session_id, tool_name, args, started, before, result)
        return result

    async def _record(self, session_id, tool_name, args, started, before, result, error=None):
        latency_ms = (time.perf_counter() - started) * 1000.0
        summary = error if error is not None else self._summarize(tool_name, result)
        entry = self.store.log_tool(session_id, tool_name, args, summary, latency_ms, is_error=error is not None)
        if self.on_board_changed:
            await self.on_board_changed(session_id, entry, result, before)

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
        if tool_name == "delete_items":
            edges = result["removed_edges"]
            return f"Deleted {', '.join(result['deleted_ids'])}; removed {edges} connection{'s' if edges != 1 else ''}"
        if tool_name == "strike_item":
            flagged = ", ".join(f["id"] for f in result["flagged_dependents"]) or "none"
            return f"Struck {result['struck']['id']}; flagged {flagged}"
        if tool_name == "draw_freehand":
            st = result["stroke"]
            return result.get("message") or (
                f"Drew {st['id']}: {st['gesture'] or 'stroke'}" + (f" on {st['target_id']}" if st["target_id"] else "")
            )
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
            kind: str = "rectangle",
            status: str = "assumed",
            recommendation: str = "",
            flip_condition: str = "",
            near_id: str = "",
            depends_on: list[str] | None = None,
            shapes_json: str = "",
            spans: list[str] | None = None,
            allow_duplicate: bool = False,
            relation: str = "",
            between: list[str] | None = None,
        ) -> dict:
            """Add one item to the whiteboard. Every shape is its own item: "two
            circles" is two calls with kind="ellipse", never one item describing both.

            kind is rectangle, ellipse, or diamond (a shape holding the title and
            body), text or bullet_list (written on the board without a box), note
            (a sticky note), line, frame, or sketch.
            Generic shape titles like "Circle 1" stay in the list. Put such a name
            in body as well only if the user explicitly wants it on the shape.

            Use status="assumed" for low-stakes AI defaults, status="open" for
            decisions needing the user, or status="settled" for confirmed choices.

            To position the item, pass between=[id_a, id_b] to put it between two
            items, or near_id with relation left_of, right_of, above, or below.
            Neighbors move aside to make room.

            For kind="bullet_list", put one entry per line in body.
            For kind="frame", add the items first, then pass their ids in spans.
            The title is the frame's name. For kind="line", spans holds the two
            item ids the line runs between, or stays empty for a free divider.
            Use connect_items instead when one item depends on the other.
            For kind="sketch", shapes_json is required (never describe a drawing
            in text): a JSON array of real editable Excalidraw shapes:
            {"type":"rectangle"|"ellipse"|"diamond"|"cylinder","x":0,"y":0,"width":120,"height":80},
            {"type":"arrow"|"line","x1":0,"y1":0,"x2":100,"y2":0,"label":"optional"},
            {"type":"text","x":0,"y":0,"text":"..."}. Coordinates are local to
            the sketch and start at 0,0. The title is for the board list only.
            Use label for meaningful names, omit generic shape names and numbers.
            Set show_label=true if the user explicitly requests a generic label.
            Set allow_duplicate only when the user explicitly wants another identical sketch.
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
                "spans": spans or [],
                "allow_duplicate": allow_duplicate,
                "relation": relation,
                "between": between or [],
            }

            def _call():
                shapes = parse_shapes_json(shapes_json)
                if kind == "sketch" and shapes and not allow_duplicate:
                    for item in runner.store.list_items(session_id):
                        if (item["status"] != "struck" and item["shapes"] == shapes
                                and item["near_id"] == near_id.strip()):
                            raise BoardError(
                                f"Sketch {item['id']} already has these shapes. Do not copy it to make an edit.",
                                notice="That drawing is already on the board.",
                            )
                call_args = {k: v for k, v in args.items() if k not in {"shapes_json", "allow_duplicate"}}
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
            spans: list[str] | None = None,
        ) -> dict:
            """Update an existing whiteboard item's text or status. Renaming a sketch
            only changes its list entry, never its position or geometry.

            item_id must be a real id (n1, n2, ...) from add_item or inspect_board.
            For a frame or line, spans replaces the full list of item ids it spans.
            """
            args = {
                "item_id": item_id,
                "title": title,
                "body": body,
                "status": status,
                "recommendation": recommendation,
                "flip_condition": flip_condition,
                "spans": spans or [],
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
                    spans=spans or None,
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
        async def delete_items(item_ids: list[str]) -> dict:
            """Remove one or more items from the whiteboard, with the arrows attached to them.

            Use it when the user wants something gone or redrawn. Use strike_item
            instead when they reject an idea that should stay visible, crossed out.
            item_ids must be real ids (n1, n2, ...) from add_item or inspect_board.
            """
            args = {"item_ids": item_ids}
            return await runner.run(
                session_id,
                "delete_items",
                args,
                lambda: runner.board.delete_items(session_id, item_ids),
            )

        @function_tool
        async def strike_item(item_id: str, intent: str, reason: str = "") -> dict:
            """Cross out an item and flag every downstream item that depends on it.

            Set intent to the user's goal: "reject" or "cross_out". This leaves the
            drawing visible. Never substitute this for deleting, clearing or editing.
            """
            args = {"item_id": item_id, "intent": intent, "reason": reason}

            def _call():
                if intent not in {"reject", "cross_out"}:
                    raise BoardError(
                        "Crossing out leaves the item visible. It cannot erase or edit it.",
                        notice="Crossing out keeps drawings visible. The board is unchanged.",
                    )
                return runner.board.strike_item(session_id, item_id, reason=reason)

            return await runner.run(
                session_id,
                "strike_item",
                args,
                _call,
            )

        @function_tool
        async def draw_freehand(
            gesture: str = "",
            target_id: str = "",
            points: list[list[float]] | None = None,
            color: str = "",
            label: str = "",
        ) -> dict:
            """Draw a hand-drawn stroke on the whiteboard.

            To mark an item, set gesture to circle, underline, or pointer_arrow
            and target_id to its real id (n1, n2, ...). The stroke is placed
            around the item for you. To sketch freely, leave gesture empty and
            pass points as [[x, y], ...] along the stroke: canvas coordinates,
            or offsets from the top-left corner of target_id when it is set.
            color is red, orange, green, blue, purple, black, or a hex color.
            label is an optional callout of a few words written next to the stroke.
            """
            args = {
                "gesture": gesture,
                "target_id": target_id,
                "points": points or [],
                "color": color,
                "label": label,
            }
            return await runner.run(
                session_id,
                "draw_freehand",
                args,
                lambda: runner.board.draw_freehand(session_id, **args),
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
            delete_items,
            strike_item,
            draw_freehand,
            inspect_board,
            export_decision_markdown,
        ]


PAUSE_INSTRUCTIONS = """The user has paused the conversation with Mute All and cannot hear you.
Stay completely silent until this paragraph is removed. Say nothing, never check in or ask whether they are still there, and call no tools."""


RESUME_INSTRUCTIONS = """The user just unmuted after pausing with Mute All. In one short sentence, pick up exactly where the conversation left off, or ask whether to continue with the current open point. Do not greet them again or recap the board.

Current board:
{board}"""


# The decision state Percept-1 needs to resume, one line per item, grouped by status.
def board_snapshot(board):
    lines = [
        f"- {status}: {it['title']}" + (f" ({' '.join(it['body'].split())})" if it["body"].strip() else "")
        for status in ("settled", "open", "flagged", "assumed")
        for it in board["items"]
        if it["status"] == status and it["kind"] not in SPAN_KINDS
    ]
    return "\n".join(lines) or "(empty)"


class LiveSessionHost:
    """Manages an in-process LiveKit room + Mazed PerceptSession for a session."""

    def __init__(self, session_id, room_name, tools, board):
        self.session_id = session_id
        self.room_name = room_name
        self.tools = tools
        self.board = board
        self.room = None
        self.percept = None
        self.paused = False

    async def start(self):
        livekit_url = os.getenv("LIVEKIT_URL", "")
        if not livekit_url or not os.getenv("MAZED_API_KEY"):
            raise RuntimeError("LIVEKIT_URL and MAZED_API_KEY must be set")

        token = mint_livekit_token(self.room_name, f"host-{self.session_id}", name="Board Host")
        self.room = rtc.Room()
        try:
            await self.room.connect(livekit_url, token)
            self.room.on("active_speakers_changed", self._on_active_speakers)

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

    # Mute All. Percept-1 has no pause control and checks in after a long silence on its own,
    # so the pause instructions are backed by interrupts: one now, and one for every reply it
    # still starts while paused (see _on_active_speakers). Unpausing drops the check-in Percept-1
    # has queued and starts a resume turn grounded in the current board instead.
    async def set_paused(self, paused):
        resuming = self.paused and not paused
        self.paused = paused
        if not self.percept:
            return
        pause = f"\n\n{PAUSE_INSTRUCTIONS}" if paused else ""
        await self.percept.update_instructions(SYSTEM_INSTRUCTIONS + pause)
        if paused:
            await self.percept.interrupt()
        elif resuming:
            board = board_snapshot(self.board.inspect_board(self.session_id))
            await self.percept.interrupt()
            await self.percept.generate_reply(instructions=RESUME_INSTRUCTIONS.format(board=board))

    def _on_active_speakers(self, speakers):
        if self.paused and self.percept and any(p.identity.startswith("percept-1-") for p in speakers):
            asyncio.create_task(self.percept.interrupt())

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
