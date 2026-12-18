"""export_decision_markdown writes the board up as a Markdown decision summary, grouped by status.

The export download endpoint serves the same Markdown.
"""

from livekit.agents import function_tool

from backend.board import SPAN_KINDS, BoardError


def operate(board, session_id):
    state = board.store.get_board(session_id)
    if not state:
        raise BoardError(f"Unknown session: {session_id}")

    sections = [
        ("Decided", "settled"),
        ("Open Decisions", "open"),
        ("Needs Review (Affected by Cross-Out)", "flagged"),
        ("Agent Assumptions", "assumed"),
        ("Crossed Out", "struck"),
    ]
    lines = [f"# {state['session']['title']}", ""]
    items_by_status = {status: [] for _, status in sections}
    for item in state["items"]:
        # Lines and frames are layout, not decisions.
        if item["kind"] in SPAN_KINDS:
            continue
        items_by_status.setdefault(item["status"], []).append(item)

    for heading, status in sections:
        group = items_by_status.get(status, [])
        if not group:
            continue
        lines.append(f"## {heading}")
        lines.append("")
        for it in group:
            line = f"- **{it['id']} {it['title']}**"
            if it["body"]:
                line += f" ({it['body']})"
            lines.append(line)
            if it["recommendation"]:
                rec = f"  - Recommendation: {it['recommendation']}"
                if it["flip_condition"]:
                    cond = it["flip_condition"]
                    if cond.lower().startswith("if "):
                        cond = cond[3:].strip()
                    rec += f" (flips if {cond})"
                lines.append(rec)
            if it["flag_reason"]:
                lines.append(f"  - Note: {it['flag_reason']}")
        lines.append("")

    if len(lines) == 2:
        lines.append("No items on the board yet.")
        lines.append("")

    return {"markdown": "\n".join(lines).rstrip() + "\n"}


def summarize(result):
    return f"Exported {len(result['markdown'])} chars of Markdown"


def build(runner, session_id):
    @function_tool
    async def export_decision_markdown() -> dict:
        """Generate a Markdown decision summary of Decided, Open, Flagged, and Assumed items."""
        return await runner.run(
            session_id,
            "export_decision_markdown",
            {},
            lambda: operate(runner.board, session_id),
        )

    return export_decision_markdown
