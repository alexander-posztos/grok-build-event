"""move_item lays an existing item out again next to or between other items."""

from livekit.agents import function_tool

from backend.board import BoardError


def operate(board, session_id, item_id, near_id="", relation="", between=None):
    board.require_session(session_id)
    item = board.resolve_item(session_id, item_id)
    placement = board.resolve_placement(session_id, near_id, relation, between)
    if not placement:
        raise BoardError(
            "Say where to move it: near_id with relation left_of, right_of, above or below, "
            "or between=[id_a, id_b]"
        )
    return {"item": board.reposition(session_id, item, placement)}


def summarize(result):
    it = result["item"]
    placement = it["placement"]
    return f"Moved {it['id']} {placement['relation'].replace('_', ' ')} {' and '.join(placement['ids'])}"


def build(runner, session_id):
    @function_tool
    async def move_item(
        item_id: str,
        near_id: str = "",
        relation: str = "",
        between: list[str] | None = None,
    ) -> dict:
        """Move an existing item on the whiteboard without recreating it. Only
        when the user asks to move something that is otherwise right. To change
        or redraw it, use replace_item.

        Pass near_id with relation left_of, right_of, above, or below, or
        between=[id_a, id_b] to put it between two items. Neighbors move aside
        to make room. Ids are real ids (n1, n2, ...) from add_item or inspect_board.
        """
        args = {"item_id": item_id, "near_id": near_id, "relation": relation, "between": between or []}
        return await runner.run(
            session_id,
            "move_item",
            args,
            lambda: operate(runner.board, session_id, **args),
        )

    return move_item
