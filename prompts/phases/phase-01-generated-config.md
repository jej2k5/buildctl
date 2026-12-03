# Phase 1: Declare generated files

Spec: `docs/planning/large-changes.md`, section 1 ("Rebuild generated files instead of reading them"). Read it first. This phase builds only the declaration and its validation. Phases 2 and 3 build the rebuild and the review.

## Build

A new optional top-level `build.yaml` key, `generated`: a list of entries, each `{"path": "<repo-relative file>", "command": [argv...]}`.

Validation, wherever `build.yaml` is validated today (`buildctl/supervisor/phases.py`, `validate_config`), refusing with a `ConfigurationError` that says what's wrong in plain words:
- `generated` absent, or an empty list, means no generated files (today's behaviour).
- Each `path` is a plain relative path inside the repository: no `..`, no absolute path, no glob, no directory, not a governed file (`build.yaml`, anything under `prompts/` or `templates/`, a governance document, a declared skill folder), and not listed twice.
- Each `command` is a non-empty list of strings. `{python}` is allowed as the first item, the same placeholder the gate commands use.
- An agent can never change the list: `generated` lives in `build.yaml`, which `trust init` already pins. Add a test proving a phase that edits `build.yaml` to add an entry is still refused as it is today.

Expose the parsed list where the gate (phase 2) and the review evidence (phase 3) will read it, without using it yet.

## Docs

- A `generated` row in the configuration reference (`docs/08-reference.md`), and a short subsection explaining the idea with the docs-page example from the spec. Describe only what exists after this phase; the rebuild and its stop arrive in phase 2.
- Rebuild the manual page: `python docs/build.py`. The docs tests check the page matches its Markdown and that every configuration key has a reference row.
- Add a line under `## [Unreleased]` in `CHANGELOG.md`.

## Tests

Kernel tests for every refusal above, a valid list accepted, and an absent key behaving as today. Every existing test still passes (`python scripts/run_tests.py`).

Write the handoff at `docs/handoffs/PHASE_1.md`.
