"""Voice-only access to the local project. No HTTP endpoint for file queries."""

from livekit.agents import function_tool


def summarize(result):
    return result["status"]


def build(runner, session_id):
    @function_tool
    async def ask_local_agent(question: str = "", job_id: str = "") -> dict:
        """Start a read-only project lookup. Returns immediately. Multiple questions can run
        concurrently. Only pass job_id instead of a question to retrieve a prior result."""
        if not job_id:
            await runner.local_agent.sync_login()
        args = {"job_id": job_id} if job_id else {"question": question}
        return await runner.run(
            session_id, "ask_local_agent", args, lambda: runner.local_agent.ask(session_id, **args)
        )

    return ask_local_agent
