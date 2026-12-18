# Vienna · 18 Dec 2026

**Mazed challenge + overall.** We are still finding our idea.

## First call

1. Get the $50 `MAZED_API_KEY` from the 11:40 CET Luma email (“Percept-1 model”). Create a [LiveKit Cloud project](https://cloud.livekit.io/). Put the key plus `LIVEKIT_URL`, `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` in the repo root’s ignored `.env.local`. Keep secrets server-side.
2. With Python 3.10+ and uv, copy [Mazed’s quickstart](https://percept.mazed.ai/#quickstart) into `agent.py`. Run from the repo root:

```sh
uv run --with python-dotenv --with 'livekit-plugins-mazed @ https://percept.mazed.ai/downloads/livekit_plugins_mazed-0.1.0-py3-none-any.whl' python agent.py dev
```

3. Dispatch the named agent `support` in a real room via LiveKit’s Agent Console or [Playground](https://agents-playground.livekit.io/). CLI console mode fails. Ask about order A1234 to test the tool, then share a listing and ask it to read check-in hours.

## Group-call test

- [English only](https://percept.mazed.ai/#top). [One participant](https://percept.mazed.ai/#guide-participants) supplies audio and video, defaulting to the first user. Start with two people sharing one mic and screen. Remote callers would need mixed audio.
- Remove the greeting. Ask it to stay quiet during banter. Test whether it actually does. Mention arriving after check-in closes and see if it notices without prompting. [Vision](https://percept.mazed.ai/#guide-vision) is speech-driven.
- For a late result, try `await session.generate_reply(instructions="…")`. Tool timeout 55 s, reply start timeout 20 s. No separate STT, TTS or VAD needed.

## Submission

Everyone needs Luma QR check-in. Build today from noon. Organizers check repo history. [Submit once per team before 18:00 Vienna time](https://www.cursoraustria.com/submit). Repo must be public. Check history for secrets before publishing. Expect seven project questions and three or four on how we used Grok Build. Demo a working agent without slides.

The same 11:40 email has Grok Build credits, $50 Apify and 50k Olostep credits.
