---
name: repeatable-ui-checks
description: Verify UI changes with repeatable manual browser or app checks, deterministic assertions, saved replay scripts, screenshots, and a clear reproduction walkthrough.
metadata:
  short-description: Repeatable UI checks with screenshots
---

# Repeatable UI Checks

Use this skill when a task asks for manual UI verification, browser or app-flow checks, screenshots, or a reproducible record of how a UI change was checked.

## Workflow

1. **Define observable outcomes.** Read the task and inspect the changed UI and existing project conventions. Turn each requirement into a concrete action and expected result (for example, submit a valid form and confirm a specific success state). Include relevant empty, invalid, loading, or narrow-viewport states when the change affects them.
2. **Make checks repeatable.** Prefer stable accessible names, labels, roles, test IDs already used by the project, fixed inputs, known initial state, and explicit expected text or state. Wait for a condition or navigation to complete instead of sleeping for an assumed duration. Avoid random inputs, timing guesses, coordinate-only actions, and assertions based on vague visual impressions when an observable condition can be checked. If a check genuinely depends on an external service or nondeterministic behavior, identify that dependency and bound the check with a clear success condition and timeout.
3. **Run the real UI flow.** Use `$playwright` when available and appropriate; otherwise use the project's browser or native app automation, or perform the interaction manually. Follow the tool's local instructions. Snapshot or inspect the current UI before using element references, and refresh them after substantial UI changes. Do not substitute a unit test for a requested manual UI check.
4. **Capture evidence.** Save screenshots of the relevant resulting states. For Playwright CLI artifacts in a repository, use `output/playwright/`; follow the project's established artifact location otherwise. Use descriptive filenames and include the screenshot paths in the final report. A screenshot documents what was visible; pair it with explicit checks for behavior and state where possible.
5. **Save a replay when useful.** When the flow is likely to be rerun, or repeatability materially helps, add or update a small script in the current project branch using the project's existing tooling. Keep it focused on the requested UI behavior, give it deterministic inputs, and make it fail clearly when an expected state is absent. Do not add a new test framework if an existing CLI or lightweight script is enough. If scripting is not feasible, record exact manual steps and explain the limitation.
6. **Explain how to repeat it.** Report the checked scenarios, observed outcomes, and evidence. Give ordered reproduction steps, the command to run any saved script, and a short explanation of what each step/action verifies and why. Keep the walkthrough clear and instructional, similar in clarity to a tutoring guide, but do not start a quiz or Socratic session unless the user asks to be taught.

## Reporting

Distinguish checks that passed, failed, or could not be completed. For a failure, include the expected result, actual result, and relevant screenshot or error. Do not claim a check passed based only on a screenshot or on a script that was not run. Mention the exact command and artifact paths so another person can reproduce and inspect the result.
