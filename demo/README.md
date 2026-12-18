# grok-build-event

Demo agent for Mazed's Percept-1, a model that hears, sees and speaks. It runs as a LiveKit agent and joins a room in our LiveKit Cloud project.

## Run

```bash
uv sync
uv run python demo/agent.py dev
```

Credentials are read from local `.env.local` (gitignored, not committed).

## Talk to it

Open https://agents-playground.livekit.io, sign in to LiveKit Cloud, pick the `grok-build-event` project and connect. The agent joins every new room automatically. Turn on the camera or share the screen to let it see.

## Limits

Percept-1 speaks and understands English only. `python agent.py console` does not work, because the model needs a real room. Docs: https://percept.mazed.ai
