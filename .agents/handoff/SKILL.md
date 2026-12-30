---
name: handoff
description: Create a concise repository handoff document that records a feature's goal, current state, changes, failures, next steps, verification, and suggested commit message.
---

# Handoff

When asked to create a handoff, write a new Markdown file in the repository root named `<feature>_handoff.md`. Replace `<feature>` with a short, filesystem-safe identifier such as `feature-2`; do not overwrite an existing handoff unless the user asks to update it.

Build the handoff from the user's goal, referenced plans/specifications, current worktree, and actual verification output. Distinguish completed work from pre-existing edits and deferred work. State blockers plainly (failed checks, unavailable services or credentials, or pending user decisions); never report a check as passed unless it was run successfully. Do not expose secrets or copy credentials into the handoff.

Include these sections, adapting headings and detail to the task:

- **Goal:** what feature or outcome was requested.
- **Current status:** complete, in progress, blocked, or awaiting input, with the reason and any scope boundary.
- **Files changed:** each relevant path and a brief description of its change; separate pre-existing work when authorship is uncertain.
- **What failed:** failed checks and their observed cause, or state that none were observed.
- **What comes next:** concrete next actions, required user input, or the next feature to plan. Do not begin that work unless requested.
- **Verification and manual checks:** commands and observed outcomes, plus safe, task-relevant manual procedures.
- **Suggested commit message:** one concise message. Do not commit unless separately authorized.

Keep it useful to someone resuming the task without access to hidden reasoning. Prefer evidence, paths, commands, and explicit dependencies over narrative. Do not invent an implementation plan beyond what the current state supports.
