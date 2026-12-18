"""Voice-only access to the local project. No HTTP endpoint for file queries."""

import asyncio

from livekit.agents import function_tool

from backend.board import BoardError
from backend.project_files import project_card


def summarize(result):
    return f"Showed {result['path']}" if "path" in result else result["status"]


# Puts a finished path lookup on the board, updating the card an earlier lookup of the same path drew.
def show(board, session_id, card):
    board.require_session(session_id)
    if isinstance(card, Exception):
        raise BoardError(str(card))
    existing = next((it for it in board.store.get_board(session_id)["items"]
                     if it["title"] == card["title"] and it["kind"] == card["kind"]), None)
    if existing:
        item = board.store.update_item(session_id, existing["id"], body=card["body"])
    else:
        item = board.store.add_item(session_id, title=card["title"], body=card["body"], kind=card["kind"])
    return {"status": "done", "path": card["path"], "item_id": item["id"], "text": card["body"],
            "truncated": card["truncated"]}


def build(runner, session_id):
    @function_tool
    async def ask_local_agent(question: str = "", path: str = "", job_id: str = "") -> dict:
        """Look something up in the project. Pass path (a relative path or a bare file or folder
        name) to show that folder's entries or that file's source. That draws the card on the
        board for you and returns its literal text at once. Pass question for anything else. A
        question returns immediately and several can run concurrently. Only pass job_id instead
        of a question to retrieve a prior result."""
        if path:
            board = runner.board
            try:
                card = await asyncio.to_thread(project_card, runner.local_agent.root, path)
            except (ValueError, OSError) as exc:
                card = exc if isinstance(exc, ValueError) else ValueError(f"{path} could not be read.")
            return await runner.run(
                session_id, "ask_local_agent", {"path": path}, lambda: show(board, session_id, card)
            )
        if not job_id:
            await runner.local_agent.sync_login()
        args = {"job_id": job_id} if job_id else {"question": question}
        return await runner.run(
            session_id, "ask_local_agent", args, lambda: runner.local_agent.ask(session_id, **args)
        )

    return ask_local_agent
