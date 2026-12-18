"""draw_freehand adds a hand-drawn stroke: a gesture around an item, or raw points."""

import math
import re

from livekit.agents import function_tool

from backend.board import BoardError

# Freehand gestures the frontend draws around an existing item.
GESTURES = {"circle", "underline", "pointer_arrow"}
STROKE_COLORS = {
    "red": "#e03131",
    "orange": "#f08c00",
    "green": "#2f9e44",
    "blue": "#1971c2",
    "purple": "#9c36b5",
    "black": "#1e1e1e",
}
MAX_STROKE_POINTS = 2000


def operate(board, session_id, gesture="", target_id="", points=None, color="", label=""):
    """Raw points are canvas coordinates, or offsets from the target's top-left corner when target_id is given."""
    board.require_session(session_id)
    gesture = (gesture or "").strip()
    if gesture and gesture not in GESTURES:
        raise BoardError(f"gesture must be one of {sorted(GESTURES)}, or empty with points")
    if gesture and points:
        raise BoardError("Pass either a gesture or points, not both")
    if gesture or (target_id or "").strip():
        target_id = board.resolve_item(session_id, target_id, role="target_id")["id"]
    else:
        target_id = ""

    if not gesture:
        if not isinstance(points, list) or not 2 <= len(points) <= MAX_STROKE_POINTS:
            raise BoardError(
                f"points must be a list of 2 to {MAX_STROKE_POINTS} [x, y] pairs, "
                f"or pass a gesture ({sorted(GESTURES)}) with target_id"
            )
        for point in points:
            if (
                not isinstance(point, (list, tuple))
                or len(point) != 2
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in point)
            ):
                raise BoardError("Each point must be an [x, y] pair of numbers")

    color = (color or "red").strip().lower()
    color = STROKE_COLORS.get(color, color)
    if not re.fullmatch(r"#(?:[0-9a-f]{3}|[0-9a-f]{6})", color):
        raise BoardError(f"color must be one of {sorted(STROKE_COLORS)} or a hex color like #e03131")

    # Marking an item the same way twice would only stack strokes on it.
    for existing in board.store.list_strokes(session_id, target_id=target_id) if gesture else []:
        if existing["gesture"] == gesture:
            return {"stroke": existing, "message": f"{target_id} already has a {gesture}"}

    stroke = board.store.add_stroke(
        session_id,
        gesture=gesture,
        target_id=target_id,
        points=[list(point) for point in points or []],
        color=color,
        label=(label or "").strip(),
    )
    return {"stroke": stroke}


def summarize(result):
    st = result["stroke"]
    return result.get("message") or (
        f"Drew {st['id']}: {st['gesture'] or 'stroke'}" + (f" on {st['target_id']}" if st["target_id"] else "")
    )


def build(runner, session_id):
    @function_tool
    async def draw_freehand(
        gesture: str = "",
        target_id: str = "",
        points: list[list[float]] | None = None,
        color: str = "",
        label: str = "",
    ) -> dict:
        """Draw a hand-drawn stroke on the whiteboard. Use this often while talking
        whenever you refer to an existing item, highlight a risk or bottleneck, or
        emphasize a key choice so the board feels alive and hand-annotated.

        To mark an item, set gesture to circle, underline, or pointer_arrow
        and target_id to its real id (n1, n2, ...) returned by an earlier
        add_item or inspect_board result in this conversation. The stroke is placed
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
            lambda: operate(runner.board, session_id, **args),
        )

    return draw_freehand
