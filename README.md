# grok-build-event

Built at the Grok Build Hackathon in Vienna (18 Dec 2026) for the Mazed Percept-1 challenge.

We are building a voice-plus-whiteboard thinking partner. You talk through a problem on a shared Excalidraw canvas while Percept-1 listens, watches the shared tab, draws and writes alongside you, handles low-stakes details on its own, and updates dependent notes when you cross something out.

The stack is a local Vite, React, and Excalidraw frontend, a local FastAPI backend with SQLite, LiveKit Cloud for WebRTC media, and Mazed Percept-1. See `demo/` for our initial working Percept-1 test agent and `docs/` for project notes.

## Optional project lookup

Use Python 3.11+ and run `uv sync`. Project lookups use your ChatGPT account through Pi's Codex provider. If you haven't already signed in, run `pi auth login openai-codex` with the official Pi CLI and complete the ChatGPT sign-in. Pi saves its login in `~/.pi/agent/auth.json` or the directory set by `PI_CODING_AGENT_DIR`. Keep that directory outside the project. The Python agent refreshes the login when necessary. The next lookup or health check picks up sign-in changes.

The default model is `gpt-6-luna`. Set `LOCAL_AGENT_MODEL` in the backend's ignored `.env.local` to choose another model from Pi's `openai-codex` catalog and restart the backend. Check `local_agent_model` at `/api/health` for the configured model. This check does not use any model quota. Lookups use the ChatGPT plan's Codex limits and never fall back to API keys.

The Python port of Pi Durable runs inside FastAPI. It can list, search and read source files in this repository, or in the absolute directory set by `LOCAL_AGENT_ROOT`. **Questions and retrieved excerpts go to the configured model provider.** Only point it at projects you are comfortable sharing. The tools skip hidden paths, symlinks, common credential files and build directories. Filtering cannot catch every embedded secret.

Try asking “Which database do we use, and separately, where do we connect to voice?” Percept calls `ask_local_agent` once per question and immediately gets a job ID. Up to four jobs run at once, with up to 16 accepted overall. Each gets 45 seconds of running time and returns up to 1,500 answer characters. Percept receives results during a quiet moment in the same live session. Mute All holds speech until resumed.

The board database stores jobs and answers. Temporary per-job SQLite checkpoints live in `.pi-jobs/` alongside it. On startup, unfinished jobs resume with the same project and model. A server restart ends the voice connection. Results remain available in the session's debug history and via `ask_local_agent(job_id=...)`. Run one backend process per database.
