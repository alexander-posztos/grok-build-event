"""Remove items, freehand strokes, attached arrows, connecting lines, and emptied frames."""

import re

from livekit.agents import function_tool

from backend.board import BoardError


def operate(board, session_id, item_ids):
    """Frames drop the deleted items and go away with their last one."""
    board.require_session(session_id)
    if not item_ids:
        raise BoardError("item_ids is required")
    # Resolve everything first, so an unknown id leaves the board untouched.
    strokes = {s["id"]: s["target_id"] for s in board.store.list_strokes(session_id)}
    doomed, marks = set(), set()
    for ref in item_ids:
        ref = (ref or "").strip()
        if re.fullmatch(r"s[0-9]+", ref):
            if ref not in strokes:
                raise BoardError(f"Unknown stroke {ref!r}. Nothing was changed. Check inspect_board for current ids.")
            marks.add(ref)
        else:
            doomed.add(board.resolve_item(session_id, ref)["id"])
    deleted = set(doomed)
    shrunk = {}
    items = board.store.list_items(session_id)
    for item in items:
        if item["id"] in deleted or not doomed.intersection(item["spans"]):
            continue
        left = [i for i in item["spans"] if i not in doomed]
        if item["kind"] == "line" or not left:
            deleted.add(item["id"])
        else:
            shrunk[item["id"]] = left
    for frame_id, spans in shrunk.items():
        board.store.update_item(session_id, frame_id, spans=spans)
    ordered = [it["id"] for it in items if it["id"] in deleted]
    removed_edges = board.store.delete_items(session_id, ordered, marks)
    # SQLite also removes strokes anchored to deleted items. Report each once.
    ordered.extend(stroke_id for stroke_id, target in strokes.items() if stroke_id in marks or target in deleted)
    selected = board.store.get_session(session_id)["selected_ids"]
    removed = set(ordered)
    if removed.intersection(selected):
        board.store.set_selection(session_id, [i for i in selected if i not in removed])
    return {"deleted_ids": ordered, "removed_edges": removed_edges}


def summarize(result):
    edges = result["removed_edges"]
    return f"Deleted {', '.join(result['deleted_ids'])}; removed {edges} connection{'s' if edges != 1 else ''}"


def build(runner, session_id):
    @function_tool
    async def delete_items(item_ids: list[str]) -> dict:
        """Remove board items and freehand strokes, separately or together.

        Use it when the user wants something gone or redrawn. Use strike_item
        instead when they reject an idea that should stay visible, crossed out.
        Pass item ids (n1, n2, ...) and/or stroke ids (s1, s2, ...) from inspect_board.
        To erase only a mark, pass its stroke id. Removing an item also removes
        its attached strokes and arrows.
        """
        args = {"item_ids": item_ids}
        return await runner.run(
            session_id,
            "delete_items",
            args,
            lambda: operate(runner.board, session_id, item_ids),
        )

    return delete_items
