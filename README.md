# grok-build-event

Built at the Grok Build Hackathon in Vienna (18 Dec 2026) for the Mazed Percept-1 challenge.

We are building a voice-plus-whiteboard thinking partner. You talk through a problem on a shared Excalidraw canvas while Percept-1 listens, watches the shared tab, draws and writes alongside you, handles low-stakes details on its own, and updates dependent notes when you cross something out.

The stack is a local Vite, React, and Excalidraw frontend, a local FastAPI backend with SQLite, LiveKit Cloud for WebRTC media, and Mazed Percept-1. See `demo/` for our initial working Percept-1 test agent and `docs/` for project notes.
