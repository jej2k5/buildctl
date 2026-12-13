# Phase 55: How it works diagrams on the site

## Objective

Put the "How buildctl works" page on the manual's site at `how-it-works/`, next to the manual, and link to it. The page already exists: `docs/diagrams/diagrams.py` draws it. It has five animated walks (one build start to finish, who can touch what, one phase step by step, with your existing project, and a code map for contributors), a narrator, and a paper receipt that prints one line per step. It was made by hand outside buildctl for claude.ai, so it needs these changes to work as a page on GitHub Pages and in the console. Keep the drawings, captions, receipt lines and look as they are unless one is wrong about the code.

**Changes to make:**

1. **Narration as separate files.** Today `clips()` packs every narration clip into the page as base64, which makes it about 4.5MB. Instead, the page refers to each clip by a relative URL, `voice/<view>-<step two digits>-<hash>.mp3`, and loads a clip only when narration is on and that step is shown. The file name rule is the one `docs/diagrams/record_voice.py` uses: `<hash>` is the first 10 hex characters of the SHA-1 of the spoken text, which is `speakable(title + ". " + caption)`. Move `speakable` into `diagrams.py` (one copy, used by both scripts) and keep the browser-voice fallback: when a clip fails to load, the page reads the text with the browser's own voice. The page must stay under 600,000 bytes.
2. **Where the clips live.** The clips stay in `docs/diagrams/voice/` and are never copied into `ui/buildctl_ui/web/docs/` by this phase. The site's publishing workflow copies them next to the page. The console serves the same docs folder offline without them, so the console copy narrates with the browser's voice. Don't edit, rename or add `.mp3` files or `clips.json`; the operator records clips on the host. If you change a caption, its clip no longer matches, so don't change caption text unless it is wrong about the code; if you must, say which captions in the handoff so the operator can record them.
3. **Saving the receipt.** The Save receipt button uses claude.ai's `claude.use("downloads")`. Replace it with an ordinary browser download of the same plain-text receipt (a `Blob` and a link with a `download` attribute), shown once the receipt tears off. Remove every `claude.use` call.
4. **Build and check.** `diagrams.py` writes `ui/buildctl_ui/web/docs/how-it-works/index.html` (it is a declared generated file; the gate rebuilds it and compares). Add `--check`, like `docs/build.py --check`: exit 1 if the page on disk differs from a fresh build. The script stays standard library only.
5. **Links.** Link the page from the How it works chapter (`docs/02-how.md`) near the top, and from the README, as `https://jej2k5.github.io/buildctl/how-it-works/`. Add a link from the page back to the manual.
6. **A short note** in `docs/diagrams/README.md`: what the page is, how to rebuild it, that clips are recorded on the host with `record_voice.py`, and that the workflow copies them to the site.

**Add one test** in a new file under `ui/uitests/` whose test method name contains `diagram_narration_matches_captions`. For every step of every view in `diagrams.py`, it computes the clip file name from the rule above and fails, naming the view and step, unless that file exists in `docs/diagrams/voice/`. This keeps captions and recorded narration in step.

**Tests (operator note):** run tests only with `python scripts/run_tests.py`, never `unittest` or `pytest` directly. It keeps temporary files out of the workspace. Leave nothing in the workspace the phase didn't mean to write; buildctl stops a phase that does.

**Files to leave alone (operator note):** do not edit `tests/test_evidence.py`, `tests/test_secret_pattern_precision.py` or `buildctl/supervisor/safety.py`. Never write a literal secret-shaped string in any file.

**Docs:** add a `CHANGELOG.md` line under `## [Unreleased]`. Rebuild the manual with `python docs/build.py` and the page with `python docs/diagrams/diagrams.py`.

**Writing rules:** plain words, short sentences, no em dashes. Say what a feature does, not how good it is. Commands, flags, keys and file names keep their real names in backticks.

## Constraints

Read `PRODUCT.md`, `DESIGN.md`, `docs/ROADMAP.md`, `scripts/run_tests.py`, `.github/workflows/docs.yml` and the previous phase handoff first. Keep every invariant in `build.yaml`. Change only these paths:

- `docs/diagrams/diagrams.py`
- `docs/diagrams/README.md`
- `ui/buildctl_ui/web/docs/`
- `ui/uitests/`
- `README.md`
- `docs/0*.md`
- `CHANGELOG.md`
- `docs/handoffs/PHASE_55.md`

## Acceptance

- `docs/handoffs/PHASE_55.md` exists.
- `/Users/Shared/buildctl-gate/bin/python scripts/run_tests.py` exits 0, sandboxed with no network.
- A test whose name contains `diagram_narration_matches_captions` exists under `ui/uitests/` (see `build.yaml`).
- The page is under 600,000 bytes, has no embedded audio and no `claude.use` call, the manual links to `how-it-works/`, and the README links to the page's site address (see `build.yaml`).
- The reviewer checks these invariants: only_reviewed_bytes_committed, agents_never_touch_state_git_or_budget, sandbox_fail_closed, kernel_stays_dependency_free, ui_mutates_only_through_the_cli, plain_words_on_screen.
