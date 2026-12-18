"""Remove items, freehand strokes, attached arrows, connecting lines, and emptied frames."""

import json

from livekit.agents import function_tool

from backend.board import BoardError


def parse_ids(item_ids):
    """Turns a list, a JSON array string or a comma-separated string into a list of references."""
    if isinstance(item_ids, str):
        text = item_ids.strip()
        if text.startswith("["):
            try:
                return parse_ids(json.loads(text))
            except ValueError:
                text = text.strip("[]")
        return [ref.strip().strip("\"'") for ref in text.split(",") if ref.strip().strip("\"'")]
    return [str(ref).strip() for ref in item_ids or [] if str(ref).strip()]


def operate(board, session_id, item_ids):
    """Deletes every reference that resolves and reports the rest in missing_ids.

    "all" on its own clears the whole board.
    """
    board.require_session(session_id)
    refs = parse_ids(item_ids)
    if not refs:
        raise BoardError("item_ids is required")
    if [ref.lower() for ref in refs] == ["all"]:
        return board.clear(session_id)
    strokes = {s["id"] for s in board.store.list_strokes(session_id)}
    found, missing = [], []
    for ref in refs:
        try:
            found.append(ref if ref in strokes else board.resolve_item(session_id, ref)["id"])
        except BoardError:
            missing.append(ref)
    if not found:
        listing = "; ".join(f"{it['id']}: {it['title']}" for it in board.store.list_items(session_id)) or "board is empty"
        raise BoardError(f"None of {missing} are on the board. Nothing was changed (current board: {listing}).")
    return {**board.delete_items(session_id, found), "missing_ids": missing}


def summarize(result):
    if result.get("cleared"):
        count = result["removed_items"]
        return f"Cleared the board; removed {count} item{'s' if count != 1 else ''}"
    edges = result["removed_edges"]
    line = f"Deleted {', '.join(result['deleted_ids'])}; removed {edges} connection{'s' if edges != 1 else ''}"
    return line + (f"; not found {', '.join(result['missing_ids'])}" if result["missing_ids"] else "")


def build(runner, session_id):
    @function_tool
    async def delete_items(item_ids: list[str] | str) -> dict:
        """Remove board items and freehand strokes, separately or together.

        Use it when the user wants something gone or rejected. To change or
        redraw an item, use replace_item instead.
        Pass item ids (n1, n2, ...) and/or stroke ids (s1, s2, ...) returned by an
        earlier add_item or inspect_board result in this conversation,
        as a list or a comma-separated string, or "all" to clear the whole board.
        Ids that are no longer on the board are skipped and listed in missing_ids.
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
