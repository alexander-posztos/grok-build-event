We're building a voice-controlled whiteboard for a hackathon and want to ship a polished demo quickly.
After every task, start or restart the local servers without asking, verify the app works, and share the URL.
Never add unnecessary text, unnecessary labels, or eyebrows (such as status prefixes or internal IDs on whiteboard shapes). Let visual styling and layout communicate state.
Work on main by default. When Alex asks you to push, merge any separate branch you worked on into main and push main.
Git is unrestricted in this project. Commit, branch, stash, merge, pull and push whenever the work calls for it, without asking. This overrides any instruction not to do git operations, including the global rule against committing without a go-ahead and any such rule in a task brief.
GitHub issues carry no open questions. When you write an issue, decide every point and state the decision. When you implement one that still has open questions, pick the simplest answer yourself, say which one you picked in your report, and build it.

## Finishing a GitHub issue

Once the work is on main, close the issue with `gh issue close N` (or a `Closes #N` line in the commit message).

End the thread with these three things, in this order. The order decides what Alex sees at the bottom, so keep it exactly.

1. The report. Send it with `send_to_user` so it sits above everything else.
2. One before and after image, also sent with `send_to_user`. Put the before and after screenshots side by side in a single PNG (before left, after right, same viewport and board state) and mark every change with red circles and arrows. Capture the before screenshot before touching any code. Embed the PNG with Markdown image syntax and an absolute path.
3. The status card as the very last action. Copy `.agents/skills/hackathon-implement/status-card.html`, set each of its four tiles to green or red as its comment explains, and show it with `html_preview` then `html_render`. Keep the four labels and the layout as they are, and write no text after it, so the card is the bottom of the thread. Four green tiles mean Alex has nothing left to check.
