"""Remove items, freehand strokes, attached arrows, connecting lines, and emptied frames."""


from livekit.agents import function_tool

from backend.board import BoardError


def operate(board, session_id, item_ids):
    board.require_session(session_id)
    if not item_ids:
        raise BoardError("item_ids is required")
    return board.delete_items(session_id, item_ids)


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
