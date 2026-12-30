---
name: explain-design-choices
description: Summarize a feature's key design decision, what it does, and a plausible alternative in exactly three concise points when a feature starts or completes.
metadata:
  short-description: Explain feature design choices
---

# Explain Design Choices

When a feature is being started or has just been completed, explain its design at a high level in exactly three bullet points:

- **Decision:** the key choice made or proposed, and why it fits the task.
- **Effect:** what the choice does for users or the system.
- **Alternative:** one plausible alternative and the main tradeoff for not choosing it.

Keep each point concise and grounded in the actual feature. At feature start, describe the planned decision as provisional. After completion, describe the implemented decision and update the explanation if it differs from the plan. Do not claim a feature is complete unless its requested work and required checks have completed successfully; if checks were skipped, failed, or remain outstanding, say so and do not present the feature as fully verified.

## Where to put it

Show the three bullets in the active conversation when the feature starts and/or completes. If the user asks to start the next feature, include the explanation with that task's kickoff. A skill cannot guarantee that a new thread or chat will automatically load this skill or carry prior context, so do not claim cross-thread delivery unless that context is actually available.

If an Obsidian vault is connected or its location and write method are available, add the same three-point explanation to the note that best matches the feature. Prefer an existing feature or project note; otherwise use the vault's established naming and folder conventions. If the correct destination is unclear or unavailable, ask for the vault or note location rather than guessing. Report the note path or link only after confirming the write succeeded.

Ask the user once whether they received and understood the explanation. If they do not answer, do not claim acknowledgement or understanding, and do not send repeated messages in a loop. If they indicate it was missed or unclear, restate or clarify the same three points in the active conversation. Do not require acknowledgement before continuing unrelated work unless the user explicitly asks for that gate.
