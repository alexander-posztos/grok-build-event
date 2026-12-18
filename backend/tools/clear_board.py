"""clear_board wipes every item, arrow and stroke so the user can start fresh."""

from livekit.agents import function_tool


def operate(board, session_id):
    board.require_session(session_id)
    return {"removed_items": board.store.clear_board(session_id)}


def summarize(result):
    count = result["removed_items"]
    return f"Cleared the board; removed {count} item{'s' if count != 1 else ''}"


def build(runner, session_id):
    @function_tool
    async def clear_board() -> dict:
        """Wipe the whole whiteboard, including the user's own drawings, to start fresh.

        Only when the user asks to clear, wipe, or start over on the entire board.
        Use delete_items to remove some items.
        """
        return await runner.run(session_id, "clear_board", {}, lambda: operate(runner.board, session_id))

    return clear_board
