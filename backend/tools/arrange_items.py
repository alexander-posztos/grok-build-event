"""arrange_items lines up a group of items in a row, a column or a grid.

The first item stays where it is. Every other item is moved next to the one before it,
or below the item above it in a grid, so the canvas lays them out with move_item's placement.
"""

import math

from livekit.agents import function_tool

from backend.board import SPAN_KINDS, BoardError

LAYOUTS = {"row", "column", "grid"}


def operate(board, session_id, item_ids, layout="row"):
    board.require_session(session_id)
    if layout not in LAYOUTS:
        raise BoardError(f"layout must be one of {sorted(LAYOUTS)}")
    items = []
    for ref in item_ids or []:
        item = board.resolve_item(session_id, ref)
        if item["kind"] in SPAN_KINDS:
            raise BoardError("Lines and frames follow the items they span and cannot be arranged")
        if all(it["id"] != item["id"] for it in items):
            items.append(item)
    if len(items) < 2:
        raise BoardError("arrange_items needs at least two different items")

    columns = {"row": len(items), "column": 1, "grid": math.ceil(math.sqrt(len(items)))}[layout]
    moved = [items[0]]
    for i, item in enumerate(items[1:], start=1):
        if i < columns:
            placement = {"relation": "right_of", "ids": [items[i - 1]["id"]]}
        else:
            placement = {"relation": "below", "ids": [items[i - columns]["id"]]}
        moved.append(board.reposition(session_id, item, placement))
    return {"layout": layout, "items": moved}


def summarize(result):
    return f"Arranged {', '.join(it['id'] for it in result['items'])} in a {result['layout']}"


def build(runner, session_id):
    @function_tool
    async def arrange_items(item_ids: list[str], layout: str = "row") -> dict:
        """Tidy a group of items into a row, column, or grid, in the order given.

        The first item stays put and the rest line up from it. Use it when the
        user asks to align, line up, or tidy items. item_ids are real ids
        (n1, n2, ...) from add_item or inspect_board.
        """
        args = {"item_ids": item_ids, "layout": layout}
        return await runner.run(
            session_id,
            "arrange_items",
            args,
            lambda: operate(runner.board, session_id, item_ids, layout),
        )

    return arrange_items
