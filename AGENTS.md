We're building a voice-controlled whiteboard for a hackathon and want to ship a polished demo quickly.
After every task, start or restart the local servers without asking, verify the app works, and share the URL.
Never add unnecessary text, unnecessary labels, or eyebrows (such as status prefixes or internal IDs on whiteboard shapes). Let visual styling and layout communicate state.
Work on main by default. When Alex asks you to push, merge any separate branch you worked on into main and push main.
Git is unrestricted in this project. Commit, branch, stash, merge, pull and push whenever the work calls for it, without asking. This overrides any instruction not to do git operations, including the global rule against committing without a go-ahead and any such rule in a task brief.

## Finishing a GitHub issue

End the final message of any thread that implemented a GitHub issue with these two things, in this order, and nothing after them.

1. One before and after image. Put the before and after screenshots side by side in a single PNG (before left, after right, same viewport and board state) and mark every change with red circles and arrows. Capture the before screenshot before touching any code. Embed the PNG with Markdown image syntax and an absolute path.
2. A very short status card, rendered as HTML with `html_preview` then `html_render`. It answers four yes or no questions and has no other text:
   - Problems?
   - Committed, pushed, merged? (one answer each)
   - Anything open?
   - Can this thread be settled?
