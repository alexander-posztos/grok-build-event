"""zoom_board moves the user's camera: zoom in or out, fit the whole board, or focus on items.

The board itself never changes. The result's viewport goes out to every browser as a
{"type": "viewport", ...} WebSocket message (backend/app.py), applied in frontend/src/useBoardSync.ts.
"""

import math

from livekit.agents import function_tool

from backend.board import BoardError

ACTIONS = ("in", "out", "fit", "focus")
DEFAULT_STEP = 1.35
# A step below MIN_STEP barely moves the camera, one above MAX_STEP jumps past what the user meant.
MIN_STEP, MAX_STEP = 1.1, 3.0


def operate(board, session_id, action, item_ids=None, step=DEFAULT_STEP):
    board.require_session(session_id)
    action = (action or "").strip().lower()
    if action not in ACTIONS:
        raise BoardError(f"action must be one of {list(ACTIONS)}")
    if type(step) not in (int, float) or not math.isfinite(step):
        raise BoardError("step must be a number, like 1.35")
    # Only focus aims at items. Focus without any fits the whole board in the browser.
    ids = []
    if action == "focus":
        for ref in item_ids or []:
            item_id = board.resolve_item(session_id, ref)["id"]
            if item_id not in ids:
                ids.append(item_id)
    return {"viewport": {"action": action, "item_ids": ids, "step": min(max(step, MIN_STEP), MAX_STEP)}}


def summarize(result):
    view = result["viewport"]
    if view["action"] == "focus" and view["item_ids"]:
        return f"Focused on {', '.join(view['item_ids'])}"
    if view["action"] in ("in", "out"):
        return f"Zoomed {view['action']} x{view['step']:g}"
    return "Fit the whole board"


def build(runner, session_id):
    @function_tool
    async def zoom_board(action: str, item_ids: list[str] | None = None, step: float = DEFAULT_STEP) -> dict:
        """Move the user's view of the board. Only when the user asks to zoom or to see something.

        action is "in" or "out" to zoom around the middle of the screen by step
        (default 1.35), "fit" to show the whole board, or "focus" to zoom onto
        the items in item_ids, like the database when the user says "zoom in on
        the database". Ids are real ids from add_item or inspect_board. The board
        itself does not change.
        """
        args = {"action": action, "item_ids": item_ids or [], "step": step}
        return await runner.run(
            session_id,
            "zoom_board",
            args,
            lambda: operate(runner.board, session_id, **args),
        )

    return zoom_board
