# Idea

A solo voice-plus-whiteboard thinking partner on a shared infinite canvas (tldraw style) for general brainstorming, planning, breaking down problems, and making decisions.

The goal is reducing decision fatigue through cognitive offloading. The agent takes care of minor details on its own so the user only spends energy on decisions that actually matter.

## How it works

- Natural back-and-forth voice conversation in English, not a rigid questionnaire.
- The agent draws and writes live when helpful or when asked, using shapes, diagrams, arrows, freehand pen, labels, text, and bullet points in a whiteboard style.
- The whiteboard stays freeform. Status is shown by visual style (muted for agent assumptions, bright for open decisions, solid for settled choices) rather than fixed columns.
- The agent assumes low-stakes, easy-to-undo details on its own and places them visibly on the board. It asks the user about consequential choices.
- For open decisions, the agent recommends one clear choice and states what would change its pick instead of asking open-ended questions.
- The user steers by speaking, pointing with the cursor, circling items, or crossing out assumptions. Because Percept-1 vision is speech-driven, gestures pair with speech (for example saying "not this one" while crossing out).
- Crossing out an assumption updates or marks every related note on the whiteboard while leaving unrelated parts intact.
- The agent stays quiet while the user thinks aloud and gives a brief verbal recap when asked.

## Current scope and open questions

- One person per session, English only, starting with Percept-1 as the only model (add a second model for drawing only if live tests show Percept-1 needs help).
- Any closing artifact (PRD, summary, or handoff) is secondary to the live session.
- Live testing still needs to settle whether to show all minor assumptions or only material ones, and whether a cross-out should rewrite dependent notes live or only mark them.
- Demo scenario and final scope for the 18:00 submission are still open.
