# Available Resources & Sponsors

Reference of all hackathon sponsors, credits, and APIs listed on [cursoraustria.com](https://www.cursoraustria.com/) and the [Luma event page](https://luma.com/spacexai-vienna), mapped to our voice-plus-whiteboard thinking partner ([IDEA.md](./IDEA.md)).

> Keep all API keys and secrets in the ignored root `.env.local` — never commit keys to this repo (it must be public for the 18:00 CET submission).

## Already Configured in `.env.local`

- `MAZED_API_KEY` — Mazed Percept-1 ($50 credits from the 11:40 CET Luma email)
- `LIVEKIT_URL`
- `LIVEKIT_API_KEY`
- `LIVEKIT_API_SECRET`

## Integratable Sponsor APIs & Credits

| Provider | Credits / Access | Env Var(s) | Capabilities | Fit for Our App |
|---|---|---|---|---|
| **[Mazed](https://www.mazed.ai)** | $50 credits (11:40 email) + **EUR 1,000 + EUR 500 credits** challenge prize | `MAZED_API_KEY` | Real-time English voice + speech-driven vision (`Percept-1` via `livekit-plugins-mazed`) | **Core (configured).** Powers the live voice + whiteboard vision loop and qualifies for the Mazed challenge. |
| **[Grok / xAI](https://grok.com/product/build)** | On-site credits for all Grok models, Grok Build, and Grok Bot | `XAI_API_KEY` | Fast & reasoning LLMs (plus Grok Build workflow, asked about on `/submit`) | **High.** Ideal helper model ([IDEA.md](./IDEA.md)) if Percept-1 needs structured canvas mutations/layout, propagating cross-out updates across dependent notes, or generating a closing summary/PRD. |
| **[Olostep](https://www.olostep.com)** | **50k credits** (11:40 email) · Hamza Ali (Olostep) is on the judging panel | `OLOSTEP_API_KEY` | Fast web search, URL scraping to markdown, structured web answers | **High.** Lightweight live research tool (`research_topic` / `fetch_url`) so the agent can fact-check assumptions or pull web context onto whiteboard sticky notes within Percept-1's 55 s tool timeout. |
| **[Langfuse](https://langfuse.com)** | Sponsor on-site (check on-site credits or free cloud tier) | `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | LLM/agent tracing, latency observability, tool-call logs, evals | **Medium–High (low effort).** Quick SDK/OpenTelemetry instrumentation to trace Percept-1 tool calls, Grok calls, and Olostep lookups for live debugging and demo observability. |
| **[Apify](https://apify.com)** | **$50 credits** (11:40 email) | `APIFY_TOKEN` | Web scraping/crawling Actors & RAG Web Browser | **Medium (overlaps with Olostep).** Use only if the demo needs platform-specific structured scraping (Maps, LinkedIn, product catalogs, etc.); otherwise Olostep is faster for live voice tool calls. |
| **[Daytona](https://www.daytona.io)** | Sponsor on-site (check on-site credits) | `DAYTONA_API_KEY` | Isolated cloud sandboxes for AI agent code execution | **Low (optional).** Only useful if the whiteboard agent needs to execute Python simulations/charts or live code from canvas nodes — likely out of scope before 18:00. |

## Challenges & Prizes (EUR 4,000 + EUR 500 credits)

- **1st place (Overall)** — **EUR 1,500** (sponsored by [SpaceXSI](https://spacexsi.com)): Best AI agent overall; every project competes.
- **Mazed challenge** — **EUR 1,000 + EUR 500 Mazed credits** (sponsored by [Mazed](https://www.mazed.ai)): Best voice or video call agent powered by Mazed. *(Target track)*
- **Beyond the Terminal** — **EUR 1,000** (sponsored by [Imploa AI](https://imploa.ai)): Best shared workspace for a team and its AI coding agents without opening a terminal.
- **Onchain agents (Crypto challenge)** — **EUR 500** (sponsored by [Crypto Club Vienna](https://www.linkedin.com/company/crypto-club-vienna/) & [Avalanche Team1](https://team1.network)): Agents integrating Avalanche (mainnet/testnet); also requires submission on the [Team1 Ecosystem Hub](https://hub.team1.network/events/grok-build-hackathon-vienna-3o0w).

## Other Event Partners

- **Community / Ecosystem:** [LabLabs](https://lablab.ai), [WU Ignite Ventures](https://www.wu.ac.at/universitaet/news-und-events/news/details-news/detail/wu-ignite-ventures), [ABC Research](https://abc-research.at), [Crypto Club Vienna](https://www.linkedin.com/company/crypto-club-vienna/)
- **Event / Media:** [Red Bull](https://www.redbull.com), [brutkasten](https://brutkasten.com)

## Recommended Integration Priority (Before 18:00 CET)

1. **Mazed Percept-1 + LiveKit** — Get the core voice + whiteboard vision + live drawing loop solid first.
2. **Grok (xAI API)** — Add if live tests show Percept-1 needs a helper for complex canvas edits, ripple-updating crossed-out assumptions, or generating a final summary.
3. **Olostep** — Wire up a single fast web-grounding tool so the agent can verify assumptions and pin sourced facts onto the canvas.
4. **Langfuse** — Optional quick wrapper around tool and LLM calls once the main loop works.
