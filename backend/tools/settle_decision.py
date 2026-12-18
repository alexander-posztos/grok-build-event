"""settle_decision collapses a decided question into one line on the board's single Decisions card."""

from livekit.agents import function_tool

from backend.board import BoardError

DECISIONS_TITLE = "Decisions"
# One bullet line on a card, so the Decisions card never wraps an entry.
MAX_DECISION_CHARS = 30


def find_decisions_card(board, session_id):
    for item in board.store.list_items(session_id):
        if item["title"].lower() == DECISIONS_TITLE.lower() and item["kind"] == "rectangle" and item["status"] != "struck":
            return item
    return None


def operate(board, session_id, decision, remove_ids=None):
    """Removes the question and its options first, then appends the line, creating the card if needed."""
    board.require_session(session_id)
    line = " ".join((decision or "").split())
    if not line:
        raise BoardError("decision is required, one short line like 'Database: SQLite'")
    if len(line) > MAX_DECISION_CHARS:
        raise BoardError(
            f"decision must fit one line of {MAX_DECISION_CHARS} characters, like 'Database: SQLite'. Nothing was changed."
        )
    card = find_decisions_card(board, session_id)
    # Resolve before changing anything, so a bad id leaves the board as it was.
    doomed = [board.resolve_item(session_id, ref, role="remove_ids id")["id"] for ref in remove_ids or []]
    if card and card["id"] in doomed:
        raise BoardError("remove_ids must not include the Decisions card")

    deleted = board.delete_items(session_id, doomed)["deleted_ids"] if doomed else []
    entry = f"• {line}"
    if card is None:
        card = board.store.add_item(
            session_id=session_id,
            title=DECISIONS_TITLE,
            body=entry,
            kind="rectangle",
            status="settled",
            recommendation="",
            flip_condition="",
            near_id="",
            shapes=[],
            spans=[],
            placement={},
        )
    elif entry not in card["body"].split("\n"):
        body = f"{card['body']}\n{entry}" if card["body"].strip() else entry
        card = board.store.update_item(session_id, card["id"], body=body)
    return {"decision": line, "decisions": card, "deleted_ids": deleted}


def summarize(result):
    removed = ", ".join(result["deleted_ids"]) or "nothing"
    return f"Settled {result['decision']}; removed {removed}"


def build(runner, session_id):
    @function_tool
    async def settle_decision(decision: str, remove_ids: list[str] | None = None) -> dict:
        """Record a settled decision and clear it from the board.

        Call it when the user picks an option, by circling it or by saying so.
        decision is one short line of at most 30 characters, "Topic: choice",
        like "Database: SQLite". It is appended to the single Decisions card,
        which is created the first time. remove_ids holds the real ids of the
        decision's question and all of its options, chosen one included, which
        are removed from the board together with the strokes drawn on them.
        """
        args = {"decision": decision, "remove_ids": remove_ids or []}
        return await runner.run(
            session_id,
            "settle_decision",
            args,
            lambda: operate(runner.board, session_id, decision, remove_ids or []),
        )

    return settle_decision
