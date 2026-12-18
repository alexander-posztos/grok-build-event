"""update_item changes an item's text, status or spans in place."""

from livekit.agents import function_tool

from backend.board import VALID_STATUSES, BoardError, normalize_text, validate_shapes


def operate(
    board,
    session_id,
    item_id,
    title=None,
    body=None,
    status=None,
    recommendation=None,
    flip_condition=None,
    shapes=None,
    spans=None,
):
    board.require_session(session_id)
    existing = board.resolve_item(session_id, item_id)
    item_id = existing["id"]
    if status is not None and status != "":
        if status == "struck":
            raise BoardError("Use strike_item to cross out an item so dependents are flagged")
        if status not in VALID_STATUSES:
            raise BoardError(f"status must be one of {sorted(VALID_STATUSES)}")

    fields = {}
    if title and title.strip():
        fields["title"] = title.strip()
    if body is not None and body != "":
        fields["body"] = normalize_text(body, existing["kind"])
    if status:
        fields["status"] = status
        if status in {"settled", "assumed", "open"}:
            fields["flag_reason"] = ""
    if recommendation is not None and recommendation != "":
        fields["recommendation"] = recommendation.strip()
    if flip_condition is not None and flip_condition != "":
        fields["flip_condition"] = flip_condition.strip()
    if shapes is not None:
        if existing["kind"] != "sketch":
            raise BoardError('shapes are only allowed with kind="sketch"')
        fields["shapes"] = validate_shapes(shapes)
    # Replaces the whole list, so a frame can take in items added after it.
    if spans is not None:
        fields["spans"] = board.resolve_spans(session_id, existing["kind"], spans, own_id=item_id)

    if all(existing[key] == value for key, value in fields.items()):
        raise BoardError(
            "No change. These values already match the item. Inspect it before retrying.",
            notice="Nothing changed. Those values already match the item.",
        )
    updated = board.store.update_item(session_id, item_id, **fields)
    return {"item": updated}


def summarize(result):
    it = result["item"]
    return f"Updated {it['id']} ({it['status']}): {it['title']}"


def build(runner, session_id):
    @function_tool
    async def update_item(
        item_id: str,
        title: str = "",
        body: str = "",
        status: str = "",
        recommendation: str = "",
        flip_condition: str = "",
        spans: list[str] | None = None,
    ) -> dict:
        """Update an existing whiteboard item's text or status. Renaming a sketch
        only changes its list entry, never its position or geometry.

        item_id must be a real id (n1, n2, ...) from add_item or inspect_board.
        For a frame or line, spans replaces the full list of item ids it spans.
        """
        args = {
            "item_id": item_id,
            "title": title,
            "body": body,
            "status": status,
            "recommendation": recommendation,
            "flip_condition": flip_condition,
            "spans": spans or [],
        }
        return await runner.run(
            session_id,
            "update_item",
            args,
            lambda: operate(
                runner.board,
                session_id,
                item_id,
                title=title or None,
                body=body if body != "" else None,
                status=status or None,
                recommendation=recommendation if recommendation != "" else None,
                flip_condition=flip_condition if flip_condition != "" else None,
                spans=spans or None,
            ),
        )

    return update_item
