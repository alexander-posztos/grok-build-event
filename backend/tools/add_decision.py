"""add_decision draws an open decision in one call: a question diamond with one arrow to each of its options.

Options are siblings, so arrows between them (or back to the question) are removed. That also makes
it the repair for a decision that was chained from its first option."""

import re

from livekit.agents import function_tool

from backend.board import SPAN_KINDS, BoardError, edge_ref


def find(board, session_id, ref, role):
    """The existing item a reference names, or None when it is a new title. Unknown ids still fail."""
    ref = (ref or "").strip()
    if not ref:
        raise BoardError(f"{role} needs a title or an existing item id")
    same = [it["id"] for it in board.store.list_items(session_id) if it["title"].casefold() == ref.casefold()]
    if len(same) > 1 and not board.store.get_item(session_id, ref):
        raise BoardError(f"{role} {ref!r} names several items ({', '.join(same)}). Pass one id. Nothing was changed.")
    try:
        item = board.resolve_item(session_id, ref, role=role)
    except BoardError:
        if re.fullmatch(r"n[0-9]+", ref):
            raise
        return None
    if item["kind"] in SPAN_KINDS:
        raise BoardError(f"{role} {ref!r} is a line or frame. A decision connects shapes or text.")
    return item


def operate(board, session_id, question, options, near_id="", relation=""):
    """Everything is resolved and checked before the first write, so a bad call leaves the board as it was."""
    board.require_session(session_id)
    refs = [ref.strip() for ref in options or [] if ref and ref.strip()]
    if len(refs) < 2:
        raise BoardError("options needs at least two choices. Nothing was changed.")
    asked = find(board, session_id, question, "question")
    chosen = [find(board, session_id, ref, "option") for ref in refs]
    keys = [it["id"] if it else ref.casefold() for it, ref in zip(chosen, refs)]
    if len(set(keys)) != len(keys):
        raise BoardError("Each option must be a different item. Nothing was changed.")
    if (asked["id"] if asked else question.strip().casefold()) in keys:
        raise BoardError("The question cannot also be one of its options. Nothing was changed.")
    if near_id and not relation:
        relation = "right_of"
    placement = board.resolve_placement(session_id, near_id, relation, None) if not asked else {}

    if asked is None:
        asked = board.store.add_item(
            session_id=session_id, title=question.strip(), kind="diamond", status="open", placement=placement
        )
    # New options stack beside the question.
    chosen = [
        it or board.store.add_item(session_id=session_id, title=ref, kind="option", status="open", near_id=asked["id"])
        for it, ref in zip(chosen, refs)
    ]

    group = {asked["id"], *(it["id"] for it in chosen)}
    wanted = {(asked["id"], it["id"]) for it in chosen}
    # Keep one arrow from the question to each option and drop every other arrow inside the group.
    kept, removed, doubled = {}, [], set()
    for edge in board.store.list_edges(session_id):
        pair = (edge["from_id"], edge["to_id"])
        if not set(pair) <= group:
            continue
        if pair in kept:
            doubled.add(pair)
        elif pair in wanted:
            kept[pair] = edge
        else:
            if board.store.delete_edges(session_id, *pair):
                removed.append(edge_ref(edge))
    for pair in wanted:
        old = kept.get(pair)
        if pair in doubled:
            board.store.delete_edges(session_id, *pair)
        if pair in doubled or not old:
            board.store.add_edge(
                session_id, *pair, label=old["label"] if old else "", is_dependency=bool(old and old["is_dependency"])
            )
    edges = [{"from": asked["id"], "to": it["id"]} for it in chosen]
    return {"question": asked, "options": chosen, "edges": edges, "removed_edges": removed}


def summarize(result):
    q = result["question"]
    options = ", ".join(it["id"] for it in result["options"])
    return f"Decision {q['id']} ({q['title']}) -> {options}"


def build(runner, session_id):
    @function_tool
    async def add_decision(question: str, options: list[str], near_id: str = "", relation: str = "") -> dict:
        """Draw an open decision: a diamond holding the question with one arrow to each option.

        question is the decision's short title, like "Bot Strategy?". options
        holds two or more choices, each a one to four word title. Either may
        instead be an existing item's id, which is reused as it is, so call
        this with a decision's existing question and options to redraw its
        arrows the right way round. Arrows between the options are removed,
        because options are alternatives, never steps of one another. Never
        connect options with connect_items. near_id with relation left_of,
        right_of, above, or below places a new question. The result holds the
        real ids of the question and every option.
        """
        args = {"question": question, "options": options, "near_id": near_id, "relation": relation}
        return await runner.run(
            session_id, "add_decision", args, lambda: operate(runner.board, session_id, **args)
        )

    return add_decision
