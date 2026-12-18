"""Board operations, cross-out dependency ripple, and Markdown export."""

from collections import deque

VALID_STATUSES = {"assumed", "open", "settled", "struck", "flagged"}
VALID_KINDS = {"card", "note", "bullet_list", "sketch"}


class BoardError(ValueError):
    pass


class BoardService:
    """Applies semantic board mutations against SQLite and computes veto ripples."""

    def __init__(self, store):
        self.store = store

    def _require_session(self, session_id):
        session = self.store.get_session(session_id)
        if not session:
            raise BoardError(f"Unknown session: {session_id}")
        return session

    def add_item(
        self,
        session_id,
        title,
        body="",
        kind="card",
        status="assumed",
        recommendation="",
        flip_condition="",
        near_id="",
        depends_on=None,
    ):
        self._require_session(session_id)
        if not title or not title.strip():
            raise BoardError("title is required")
        if status not in VALID_STATUSES:
            raise BoardError(f"status must be one of {sorted(VALID_STATUSES)}")
        if kind not in VALID_KINDS:
            raise BoardError(f"kind must be one of {sorted(VALID_KINDS)}")

        dep_ids = list(depends_on or [])
        for dep_id in dep_ids:
            if not self.store.get_item(session_id, dep_id):
                raise BoardError(f"Unknown dependency item: {dep_id}")

        item = self.store.add_item(
            session_id=session_id,
            title=title.strip(),
            body=body.strip(),
            kind=kind,
            status=status,
            recommendation=recommendation.strip(),
            flip_condition=flip_condition.strip(),
            near_id=near_id.strip(),
        )

        edges = []
        for dep_id in dep_ids:
            edges.append(
                self.store.add_edge(
                    session_id,
                    from_id=dep_id,
                    to_id=item["id"],
                    label="depends on",
                    is_dependency=True,
                )
            )
        return {"item": item, "edges": edges}

    def update_item(
        self,
        session_id,
        item_id,
        title=None,
        body=None,
        status=None,
        recommendation=None,
        flip_condition=None,
    ):
        self._require_session(session_id)
        existing = self.store.get_item(session_id, item_id)
        if not existing:
            raise BoardError(f"Unknown item: {item_id}")
        if status is not None and status != "":
            if status == "struck":
                raise BoardError("Use strike_item to cross out an item so dependents are flagged")
            if status not in VALID_STATUSES:
                raise BoardError(f"status must be one of {sorted(VALID_STATUSES)}")

        fields = {}
        if title and title.strip():
            fields["title"] = title.strip()
        if body is not None and body != "":
            fields["body"] = body.strip()
        if status:
            fields["status"] = status
            if status in {"settled", "assumed", "open"}:
                fields["flag_reason"] = ""
        if recommendation is not None and recommendation != "":
            fields["recommendation"] = recommendation.strip()
        if flip_condition is not None and flip_condition != "":
            fields["flip_condition"] = flip_condition.strip()

        updated = self.store.update_item(session_id, item_id, **fields)
        return {"item": updated}

    def connect_items(self, session_id, from_id, to_id, label="", is_dependency=True):
        self._require_session(session_id)
        if not self.store.get_item(session_id, from_id):
            raise BoardError(f"Unknown from_id: {from_id}")
        if not self.store.get_item(session_id, to_id):
            raise BoardError(f"Unknown to_id: {to_id}")
        edge = self.store.add_edge(
            session_id,
            from_id=from_id,
            to_id=to_id,
            label=label.strip(),
            is_dependency=is_dependency,
        )
        return {"edge": edge}

    def strike_item(self, session_id, item_id, reason=""):
        """Strike an item and propagate flagged state to downstream dependency nodes."""
        self._require_session(session_id)
        target = self.store.get_item(session_id, item_id)
        if not target:
            raise BoardError(f"Unknown item: {item_id}")

        strike_reason = reason.strip() or f"Crossed out {item_id}"
        struck = self.store.update_item(
            session_id,
            item_id,
            status="struck",
            flag_reason=strike_reason,
        )

        edges = self.store.list_edges(session_id)
        adjacency = {}
        for edge in edges:
            if edge["is_dependency"]:
                adjacency.setdefault(edge["from_id"], []).append(edge["to_id"])

        flagged = []
        visited = {item_id}
        queue = deque([item_id])
        while queue:
            current = queue.popleft()
            for child_id in adjacency.get(current, []):
                if child_id in visited:
                    continue
                visited.add(child_id)
                queue.append(child_id)
                child = self.store.get_item(session_id, child_id)
                if child and child["status"] != "struck":
                    updated_child = self.store.update_item(
                        session_id,
                        child_id,
                        status="flagged",
                        flag_reason=f"Depends on crossed-out {item_id} ({target['title']})",
                    )
                    flagged.append(updated_child)

        all_items = self.store.list_items(session_id)
        untouched_ids = [
            it["id"]
            for it in all_items
            if it["id"] != item_id and all(f["id"] != it["id"] for f in flagged)
        ]
        return {
            "struck": struck,
            "flagged_dependents": flagged,
            "untouched_ids": untouched_ids,
        }

    def inspect_board(self, session_id):
        board = self.store.get_board(session_id)
        if not board:
            raise BoardError(f"Unknown session: {session_id}")
        compact_items = [
            {
                "id": it["id"],
                "title": it["title"],
                "body": it["body"],
                "kind": it["kind"],
                "status": it["status"],
                "recommendation": it["recommendation"],
                "flip_condition": it["flip_condition"],
                "flag_reason": it["flag_reason"],
            }
            for it in board["items"]
        ]
        compact_edges = [
            {
                "from": e["from_id"],
                "to": e["to_id"],
                "label": e["label"],
                "is_dependency": e["is_dependency"],
            }
            for e in board["edges"]
        ]
        return {
            "session_id": session_id,
            "selected_ids": board["session"]["selected_ids"],
            "items": compact_items,
            "edges": compact_edges,
        }

    def export_markdown(self, session_id):
        board = self.store.get_board(session_id)
        if not board:
            raise BoardError(f"Unknown session: {session_id}")

        sections = [
            ("Decided", "settled"),
            ("Open Decisions", "open"),
            ("Needs Review (Affected by Cross-Out)", "flagged"),
            ("Agent Assumptions", "assumed"),
            ("Crossed Out", "struck"),
        ]
        lines = [f"# {board['session']['title']}", ""]
        items_by_status = {status: [] for _, status in sections}
        for item in board["items"]:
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

        return "\n".join(lines).rstrip() + "\n"
