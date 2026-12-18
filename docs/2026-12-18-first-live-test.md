# First live test with Percept-1 (18 Dec 2026, 12:20 to 13:10)

Konstantin set up the project, ran a demo agent on his PC and had Percept-1 write into Notepad++ while he shared his screen. It worked. This note records what was done and what we learned.

## What is in the repo now

- `pyproject.toml` and `uv.lock` declare `livekit-plugins-mazed` 0.1.0 (from Mazed's wheel URL, it is not on PyPI), `livekit-agents~=1.8` and `python-dotenv`. `uv sync` installs everything, so the long `uv run --with ...` command from `docs/README.md` is no longer needed.
- `agent.py` is the demo agent "Sophie". It is Mazed's quickstart with two tools: `current_time` and `write_in_notepad`.
- `notepad.py` inserts text into an open Notepad++ window. `tests/test_notepad.py` tests it against a separate Notepad++ instance (`uv run pytest tests`).

## How to run it

```sh
uv sync
uv run python agent.py dev
```

Then open https://agents-playground.livekit.io, pick the `grok-build-event` LiveKit project and connect. Share the screen with Notepad++ open and ask Sophie in English to write something.

The agent has no `agent_name`, so it joins every new room in the project on its own. The step "dispatch the named agent `support`" in `docs/README.md` does not apply to this agent. A side effect is that every running copy of the agent answers every new room, so only one person should run it at a time on the shared LiveKit project, or we get two Sophies in one room.

## What we verified

- The Mazed key works. A session started and logged `Percept-1 ready`, and Percept-1 joined the room about five seconds after the user.
- Voice works in the playground, and Sophie could read what was on the shared screen.
- Tool calls work. Asked by voice to write something, Sophie called `write_in_notepad` and the text appeared in Notepad++ on the shared screen.

## What we learned

- Percept-1 runs on Mazed's servers, the room runs in LiveKit Cloud, and only our agent process runs locally. Tools execute in that local process with the rights of whoever started it. Percept-1 sees only a tool's name, description, parameters and result. So the agent can do exactly what our tools allow, on the machine that hosts it.
- This makes "the agent acts on what it sees" simple to build. For the whiteboard idea in `docs/IDEA.md`, drawing on the canvas would be tools of the same kind as `write_in_notepad`, and Percept-1 watches the result through the screen share.
- The Notepad++ tool writes through Windows messages to the editor control, so it needs no keyboard focus and the user can stay in the browser. It is Windows only.
- `python agent.py dev` prints a deprecation notice pointing to `lk agent dev`. It still works. Hot reload is gone from the Python CLI, so the agent has to be restarted after each code change.
- `console` mode does not work with Percept-1, and it is English only.
