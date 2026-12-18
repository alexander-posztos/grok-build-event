from datetime import datetime

from dotenv import load_dotenv
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    ToolError,
    cli,
    function_tool,
)
from livekit.plugins import mazed

import notepad

load_dotenv(".env.local")

INSTRUCTIONS = """You are Sophie, a demo assistant at a hackathon in Vienna.
You can hear the user and see their camera or screen share.
Keep replies short and conversational. When the user asks about something
they are showing, describe what you actually see. If they ask about their
camera or screen while nothing is shared, ask them to turn it on.
When the user asks you to write, type or note something down, use the
write_in_notepad tool. It types into the Notepad++ window on their computer,
which you can see when they share their screen."""


@function_tool
async def current_time() -> str:
    """Get the current local date and time."""
    return datetime.now().strftime("%A, %d %B %Y, %H:%M")


@function_tool
async def write_in_notepad(text: str) -> str:
    """Type text into the Notepad++ window on the user's computer.

    The text is inserted at the cursor position of the open document.

    Args:
        text: exactly what to write; use line breaks for new lines
    """
    try:
        notepad.insert_text(notepad.find_editor(), text)
    except notepad.NotepadNotFound as error:
        raise ToolError(str(error)) from error
    except OSError as error:
        raise ToolError(f"Could not write to Notepad++: {error}") from error
    return "written"


server = AgentServer()


# No agent_name: the agent is dispatched automatically to every new room.
@server.rtc_session()
async def entrypoint(ctx: JobContext):
    await ctx.connect()

    session = AgentSession(llm=mazed.realtime.RealtimeModel(voice="sophie"))
    await session.start(
        agent=Agent(instructions=INSTRUCTIONS, tools=[current_time, write_in_notepad]),
        room=ctx.room,
    )
    await session.generate_reply(
        instructions="Greet the user and say you can see their camera or screen if they share it."
    )


if __name__ == "__main__":
    cli.run_app(server)
