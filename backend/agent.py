"""Percept-1 session runner and audited whiteboard tool bindings."""

import asyncio
import os
import time
from livekit import api as lk_api
from livekit import rtc
from livekit.agents import ToolError
from livekit.plugins import mazed

from backend.board import SPAN_KINDS, BoardError
from backend.tools import TOOLS, inspect_board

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
        summary = error if error is not None else TOOLS[tool_name].summarize(result)
        entry = self.store.log_tool(session_id, tool_name, args, summary, latency_ms, is_error=error is not None)
        if self.on_board_changed:
            await self.on_board_changed(session_id, entry, result, before)

    # The voice tools for one session, one per module in backend/tools.
    def build_tools(self, session_id):
        return [tool.build(self, session_id) for tool in TOOLS.values()]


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
            board = board_snapshot(inspect_board.operate(self.board, self.session_id))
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
