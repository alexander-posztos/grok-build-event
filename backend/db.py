"""SQLite storage for sessions, whiteboard items, dependency edges, freehand strokes, and tool logs."""

import json
import sqlite3
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "whiteboard.sqlite3"


class Store:
    """Thin SQLite wrapper owned by FastAPI for board state and audit logs."""

    def __init__(self, db_path=DEFAULT_DB_PATH):
        self.db_path = str(db_path)
        self._init_schema()
        self._init_stroke_schema()

    @contextmanager
    def _connect(self):
        # SQLite's transaction context commits or rolls back but leaves the file open.
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            yield conn

    def _init_schema(self):
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    room_name TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT 'Untitled session',
                    selected_ids TEXT NOT NULL DEFAULT '[]',
                    item_seq INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS board_items (
                    id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL DEFAULT 'card',
                    status TEXT NOT NULL DEFAULT 'assumed',
                    recommendation TEXT NOT NULL DEFAULT '',
                    flip_condition TEXT NOT NULL DEFAULT '',
                    near_id TEXT NOT NULL DEFAULT '',
                    flag_reason TEXT NOT NULL DEFAULT '',
                    shapes TEXT NOT NULL DEFAULT '[]',
                    spans TEXT NOT NULL DEFAULT '[]',
                    placement TEXT NOT NULL DEFAULT '{}',
                    icon TEXT NOT NULL DEFAULT '',
                    fill TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (session_id, id),
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS board_edges (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    from_id TEXT NOT NULL,
                    to_id TEXT NOT NULL,
                    label TEXT NOT NULL DEFAULT '',
                    is_dependency INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS tool_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    args_json TEXT NOT NULL,
                    result_summary TEXT NOT NULL,
                    is_error INTEGER NOT NULL DEFAULT 0,
                    latency_ms REAL NOT NULL,
                    created_at REAL NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS local_jobs (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    question TEXT NOT NULL,
                    project TEXT NOT NULL,
                    model TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    result TEXT
                );
                """
            )
            # Databases created before the shapes or spans columns existed get them added here.
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(board_items)")}
            for col in ("shapes", "spans"):
                if col not in cols:
                    conn.execute(
                        f"ALTER TABLE board_items ADD COLUMN {col} TEXT NOT NULL DEFAULT '[]'"
                    )
            session_cols = {r["name"] for r in conn.execute("PRAGMA table_info(sessions)")}
            if "item_seq" not in session_cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN item_seq INTEGER NOT NULL DEFAULT 0")
            if "selected_edges" not in session_cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN selected_edges TEXT NOT NULL DEFAULT '[]'")
            if "placement" not in cols:
                conn.execute("ALTER TABLE board_items ADD COLUMN placement TEXT NOT NULL DEFAULT '{}'")
            if "icon" not in cols:
                conn.execute("ALTER TABLE board_items ADD COLUMN icon TEXT NOT NULL DEFAULT ''")
            if "fill" not in cols:
                conn.execute("ALTER TABLE board_items ADD COLUMN fill TEXT NOT NULL DEFAULT ''")
            # The struck status is gone, so items crossed out before then come back as open.
            conn.execute("UPDATE board_items SET status = 'open', flag_reason = '' WHERE status = 'struck'")

    def _init_stroke_schema(self):
        # Agent freehand strokes. A stroke anchored to an item (target_id) is removed
        # with that item by the cascade. Free strokes keep target_id NULL.
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS board_strokes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    gesture TEXT NOT NULL DEFAULT '',
                    target_id TEXT,
                    points TEXT NOT NULL DEFAULT '[]',
                    color TEXT NOT NULL,
                    label TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE,
                    FOREIGN KEY (session_id, target_id)
                        REFERENCES board_items(session_id, id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS board_strokes_target
                    ON board_strokes (session_id, target_id);
                """
            )

    def enqueue_job(self, session_id, question, project, model):
        job = dict(id=uuid.uuid4().hex, session_id=session_id, question=question,
                   project=project, model=model, created_at=time.time())
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO local_jobs (id, session_id, question, project, model, created_at)
                   VALUES (:id, :session_id, :question, :project, :model, :created_at)""", job
            )
        return job

    def pending_jobs(self):
        with self._connect() as conn:
            return [dict(row) for row in conn.execute(
                "SELECT * FROM local_jobs WHERE result IS NULL ORDER BY created_at"
            )]

    def finish_job(self, job_id, result):
        with self._connect() as conn:
            conn.execute("UPDATE local_jobs SET result = ? WHERE id = ?", (json.dumps(result), job_id))

    def job_result(self, session_id, job_id):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT result FROM local_jobs WHERE session_id = ? AND id = ?", (session_id, job_id)
            ).fetchone()
        if not row:
            return None
        return json.loads(row["result"]) if row["result"] else {"job_id": job_id, "status": "pending"}

    def create_session(self, title="Untitled session", room_name=None):
        session_id = uuid.uuid4().hex[:10]
        room = room_name or f"board-{session_id}"
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO sessions (id, room_name, title, created_at) VALUES (?, ?, ?, ?)",
                (session_id, room, title, now),
            )
        return {"id": session_id, "room_name": room, "title": title, "created_at": now}

    def get_session(self, session_id):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, room_name, title, selected_ids, selected_edges, created_at FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
        if not row:
            return None
        data = dict(row)
        data["selected_ids"] = json.loads(data["selected_ids"])
        data["selected_edges"] = json.loads(data["selected_edges"])
        return data

    def set_selection(self, session_id, selected_ids, selected_edges=None):
        """Stores the user's selected item ids and, when given, selected arrows as [{from, to}]."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET selected_ids = ? WHERE id = ?",
                (json.dumps(list(selected_ids)), session_id),
            )
            if selected_edges is not None:
                conn.execute(
                    "UPDATE sessions SET selected_edges = ? WHERE id = ?",
                    (json.dumps(list(selected_edges)), session_id),
                )

    def next_item_id(self, session_id):
        """Hands out the next id from the session's counter, so a deleted item's id is never reused."""
        with self._connect() as conn:
            # Boards stored before the counter existed start from their highest item.
            conn.execute(
                """
                UPDATE sessions SET item_seq = 1 + MAX(item_seq, COALESCE(
                    (SELECT MAX(CAST(SUBSTR(id, 2) AS INTEGER)) FROM board_items WHERE session_id = sessions.id), 0))
                WHERE id = ?
                """,
                (session_id,),
            )
            seq = conn.execute("SELECT item_seq FROM sessions WHERE id = ?", (session_id,)).fetchone()[0]
        return f"n{seq}"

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
        shapes=None,
        spans=None,
        placement=None,
        icon="",
        fill="",
    ):
        item_id = self.next_item_id(session_id)
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO board_items
                    (id, session_id, title, body, kind, status, recommendation,
                     flip_condition, near_id, flag_reason, shapes, spans, placement, icon,
                     fill, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item_id,
                    session_id,
                    title,
                    body,
                    kind,
                    status,
                    recommendation,
                    flip_condition,
                    near_id,
                    json.dumps(shapes or []),
                    json.dumps(spans or []),
                    json.dumps(placement or {}),
                    icon,
                    fill,
                    now,
                    now,
                ),
            )
        return self.get_item(session_id, item_id)

    def _decode_item(self, row):
        item = dict(row)
        item["shapes"] = json.loads(item.get("shapes") or "[]")
        item["spans"] = json.loads(item.get("spans") or "[]")
        item["placement"] = json.loads(item.get("placement") or "{}")
        return item

    def get_item(self, session_id, item_id):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, session_id, title, body, kind, status, recommendation, flip_condition, near_id, flag_reason, shapes, spans, placement, icon, fill, created_at, updated_at FROM board_items WHERE session_id = ? AND id = ?",
                (session_id, item_id),
            ).fetchone()
        return self._decode_item(row) if row else None

    def update_item(self, session_id, item_id, **fields):
        allowed = {
            "title",
            "body",
            "kind",
            "status",
            "recommendation",
            "flip_condition",
            "flag_reason",
            "shapes",
            "spans",
            "placement",
            "fill",
        }
        updates = {k: v for k, v in fields.items() if k in allowed and v is not None}
        if updates:
            with self._connect() as conn:
                self._set_item(conn, session_id, item_id, updates)
        return self.get_item(session_id, item_id)

    def _set_item(self, conn, session_id, item_id, updates):
        updates = {k: json.dumps(v) if k in ("shapes", "spans", "placement") else v for k, v in updates.items()}
        updates["updated_at"] = time.time()
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(
            f"UPDATE board_items SET {set_clause} WHERE session_id = ? AND id = ?",
            list(updates.values()) + [session_id, item_id],
        )

    def replace_item(self, session_id, item_id, fields, drop_edges=False):
        """Overwrites an item in one transaction, for replace_item. The marks drawn on it go,
        and with drop_edges its arrows too. Returns the ids of the removed marks and the edge count."""
        with self._connect() as conn:
            self._set_item(conn, session_id, item_id, fields)
            marks = [
                f"s{row['id']}"
                for row in conn.execute(
                    "SELECT id FROM board_strokes WHERE session_id = ? AND target_id = ?", (session_id, item_id)
                )
            ]
            conn.execute("DELETE FROM board_strokes WHERE session_id = ? AND target_id = ?", (session_id, item_id))
            removed_edges = 0
            if drop_edges:
                removed_edges = conn.execute(
                    "DELETE FROM board_edges WHERE session_id = ? AND (from_id = ? OR to_id = ?)",
                    (session_id, item_id, item_id),
                ).rowcount
            selected = json.loads(
                conn.execute("SELECT selected_ids FROM sessions WHERE id = ?", (session_id,)).fetchone()["selected_ids"]
                or "[]"
            )
            if set(marks) & set(selected):
                conn.execute(
                    "UPDATE sessions SET selected_ids = ? WHERE id = ?",
                    (json.dumps([i for i in selected if i not in marks]), session_id),
                )
        return marks, removed_edges

    def delete_items(self, session_id, item_ids, stroke_ids=()):
        """Delete strokes and items together. Return the number of removed edges."""
        with self._connect() as conn:
            conn.executemany(
                "DELETE FROM board_strokes WHERE session_id = ? AND id = ?",
                [(session_id, int(stroke_id[1:])) for stroke_id in stroke_ids],
            )
            if not item_ids:
                return 0
            marks = ", ".join("?" for _ in item_ids)
            removed_edges = conn.execute(
                f"DELETE FROM board_edges WHERE session_id = ? AND (from_id IN ({marks}) OR to_id IN ({marks}))",
                [session_id, *item_ids, *item_ids],
            ).rowcount
            conn.execute(
                f"DELETE FROM board_items WHERE session_id = ? AND id IN ({marks})",
                [session_id, *item_ids],
            )
        return removed_edges

    def clear_board(self, session_id):
        """Deletes every item, edge and freehand stroke of a session. Returns how many items went."""
        with self._connect() as conn:
            conn.execute("DELETE FROM board_strokes WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM board_edges WHERE session_id = ?", (session_id,))
            removed = conn.execute("DELETE FROM board_items WHERE session_id = ?", (session_id,)).rowcount
            conn.execute("UPDATE sessions SET selected_ids = '[]' WHERE id = ?", (session_id,))
        return removed

    def add_edge(self, session_id, from_id, to_id, label="", is_dependency=True):
        edge_id = uuid.uuid4().hex[:8]
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO board_edges
                    (id, session_id, from_id, to_id, label, is_dependency, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (edge_id, session_id, from_id, to_id, label, 1 if is_dependency else 0, now),
            )
        return {
            "id": edge_id,
            "session_id": session_id,
            "from_id": from_id,
            "to_id": to_id,
            "label": label,
            "is_dependency": bool(is_dependency),
            "created_at": now,
        }

    def relabel_edges(self, session_id, from_id, to_id, label):
        with self._connect() as conn:
            conn.execute(
                "UPDATE board_edges SET label = ? WHERE session_id = ? AND from_id = ? AND to_id = ?",
                (label, session_id, from_id, to_id),
            )

    def delete_edges(self, session_id, from_id, to_id):
        """Removes the arrows from from_id to to_id. Returns how many went."""
        with self._connect() as conn:
            return conn.execute(
                "DELETE FROM board_edges WHERE session_id = ? AND from_id = ? AND to_id = ?",
                (session_id, from_id, to_id),
            ).rowcount

    def list_items(self, session_id):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, session_id, title, body, kind, status, recommendation, flip_condition, near_id, flag_reason, shapes, spans, placement, icon, fill, created_at, updated_at FROM board_items WHERE session_id = ? ORDER BY created_at ASC, id ASC",
                (session_id,),
            ).fetchall()
        return [self._decode_item(r) for r in rows]

    def list_edges(self, session_id):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM board_edges WHERE session_id = ? ORDER BY created_at ASC",
                (session_id,),
            ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["is_dependency"] = bool(item["is_dependency"])
            out.append(item)
        return out

    def add_stroke(self, session_id, gesture, target_id, points, color, label):
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO board_strokes
                    (session_id, gesture, target_id, points, color, label, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (session_id, gesture, target_id or None, json.dumps(points), color, label, time.time()),
            )
            row = conn.execute("SELECT * FROM board_strokes WHERE id = ?", (cur.lastrowid,)).fetchone()
        return self._decode_stroke(row)

    def _decode_stroke(self, row):
        stroke = dict(row)
        stroke["id"] = f"s{stroke['id']}"
        stroke["target_id"] = stroke["target_id"] or ""
        stroke["points"] = json.loads(stroke["points"])
        return stroke

    def list_strokes(self, session_id, target_id=None):
        """Lists a session's freehand strokes, or only those anchored to target_id."""
        query = "SELECT * FROM board_strokes WHERE session_id = ?"
        params = [session_id]
        if target_id is not None:
            query += " AND target_id = ?"
            params.append(target_id)
        with self._connect() as conn:
            rows = conn.execute(query + " ORDER BY id ASC", params).fetchall()
        return [self._decode_stroke(r) for r in rows]

    def get_board(self, session_id):
        session = self.get_session(session_id)
        if not session:
            return None
        return {
            "session": session,
            "items": self.list_items(session_id),
            "edges": self.list_edges(session_id),
            "strokes": self.list_strokes(session_id),
        }

    def log_tool(self, session_id, tool_name, args, result_summary, latency_ms, is_error=False):
        now = time.time()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO tool_logs
                    (session_id, tool_name, args_json, result_summary, is_error, latency_ms, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    tool_name,
                    json.dumps(args, default=str),
                    result_summary[:500],
                    1 if is_error else 0,
                    round(latency_ms, 2),
                    now,
                ),
            )
            log_id = cur.lastrowid
        return {
            "id": log_id,
            "session_id": session_id,
            "tool_name": tool_name,
            "args": args,
            "result_summary": result_summary[:500],
            "is_error": bool(is_error),
            "latency_ms": round(latency_ms, 2),
            "created_at": now,
        }

    def list_logs(self, session_id, limit=50):
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, session_id, tool_name, args_json, result_summary,
                       is_error, latency_ms, created_at
                FROM tool_logs
                WHERE session_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()
        out = []
        for r in rows:
            entry = dict(r)
            entry["args"] = json.loads(entry.pop("args_json"))
            entry["is_error"] = bool(entry["is_error"])
            out.append(entry)
        return out
