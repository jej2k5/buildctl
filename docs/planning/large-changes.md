# Spec: changes too big for one reviewer

Status: captured 2026-12-03 against `271967d`. Not built. Item 1 is next; item 2 waits for a real need.

## Where things stand

buildctl commits only what the reviewer read. Everything the reviewer reads goes into one Claude call, so `limits.max_review_file_bytes` (default 100,000, unchanged since the first import on 2026-10-06 and never measured) caps how much of one file it is shown. The default stays at 100 KB; see Decided below.

Since 2026-11-25 (`ac2986e`), an edit to an existing file over the limit is shown as its diff with 40 lines of context, after MCPxy phase 7 stopped on a small edit to its 212 KB `server.py`. What still stops at [UNREVIEWABLE_DELTA](../06-stops.md#UNREVIEWABLE_DELTA):

- a new text file over the limit,
- an edit whose diff alone is over the limit,
- a binary file.

Removing the limit was considered and rejected. A reviewer handed far more than it can read closely still says "approved", so a loud stop becomes a quiet pass with a receipt that still says "reviewed". A large file is also the easiest place for a bad line to hide. An oversized call fails and retries at full price, and the flat review estimate stops matching the real cost, so the daily cap stops being a good brake.

In practice, most of what still stops is generated output (lockfiles, built docs, generated clients). The rest is an agent writing one giant file, which is worth stopping on.

## 1. Rebuild generated files instead of reading them

**The problem.** A lockfile or a built page can't be meaningfully read by a reviewer, and is often over the limit. Today the only choices are raising the limit or keeping the phase from touching the file.

**What to build.** The project declares its generated files in `build.yaml`, each with the command that produces it:

```yaml
generated:
  - path: ui/buildctl_ui/web/docs/index.html
    command: ["python3", "docs/build.py"]
```

At the gate, buildctl:
1. Runs each command whose output path is in the change, inside the same sandbox as the acceptance commands, on the phase's workspace with the generated paths restored to the phase base.
2. Compares the digest of what the command wrote with the agent's bytes.
3. On a match, shows the reviewer the source change and a line saying the file was rebuilt and matched, not the file itself. The receipt records the command and both digests.
4. On a mismatch, stops at a new `GENERATED_FILE_MISMATCH` with the first differing lines.

**Rules.**
- `generated` lives in `build.yaml`, so it is pinned by `trust init`. An agent can't add an entry or change a command.
- A declared path the command didn't write is a mismatch, not a pass.
- Generated paths still have to be in the phase's allowed paths.
- A file is either declared generated or reviewed; never both, never neither.

**The catch.** The sandbox is offline. Commands that work offline (docs builds, code generators, `uv lock --offline` against a warm cache) work from day one. Lockfiles that need the package registry (`npm install --package-lock-only`) wait for the network allowlist spec.

**Also, a phase rule.** The implementer's standing instructions gain one line: keep each new hand-written file under `limits.max_review_file_bytes`, and split a module rather than grow it past the limit. The stop already enforces this; the rule just stops agents from walking into it.

**Where it goes.** `buildctl/supervisor/git.py` (`review_evidence`), the gate, the config schema, `docs/06-stops.md` and `docs/08-reference.md`. First real user: buildctl's own manual page, which is rebuilt by `docs/build.py` and committed.

## 2. Chunked review, for changes that are genuinely too big

**When to build it.** When a real phase stops at `UNREVIEWABLE_DELTA` on a hand-written change that shouldn't be split and isn't generated. That has not happened yet.

**The risk it has to answer.** Chunking fixes reading and breaks the view across chunks. A function's return value changes in chunk 2 and its caller sits untouched in chunk 5. Each reviewer sees a clean piece, and nobody sees the break. Renames, shared state and a security check done in one place but relied on in another fail the same way. The design below exists to close that gap.

**Design.**
1. **Only above the limit.** Changes that fit go to one reviewer exactly as today.
2. **Cut along the code's structure.** Split at top-level functions and classes (Python `ast`; other languages at top-level blank-line boundaries until a parser is added), with a small overlap. Never cut by byte count alone.
3. **Every chunk reviewer gets a map.** An outline of the whole file (each function's name, inputs and outputs), the list of every changed symbol across the change, and the phase brief. The chunk 5 reviewer knows chunk 2 changed a return type.
4. **One combining review decides.** A final reviewer gets the map, the full list of changes and every chunk's findings, and looks only for problems between chunks: changed contracts and their callers, renames, shared state, checks done in one place and relied on elsewhere. It merges duplicate findings by `claim_key` and gives the single verdict.
5. **Receipts per chunk.** Agent evidence records which reviewer read which line range, plus the combining review, so the receipt says exactly who read what.

**Cost and limits.**
- A new `review_chunk` entry in `operation_cost_usd`, reserved per chunk before the calls run, so the daily cap still holds.
- A cap on chunks per change (say 12). Over it, stop as today.
- Binary files stay unreviewable.

**Where it goes.** A new `buildctl/supervisor/chunked_review.py`, called from the review step when `review_evidence` marks a text file unreviewable.

## Decided

- The default stays 100 KB (JJ, 2026-12-03). Projects can still raise `limits.max_review_file_bytes` themselves and re-pin.

## Open question

- Should there also be a limit on the whole change, not just each file? Today a phase that changes ten 90 KB files passes the per-file check, yet hands the reviewer 900 KB in one call, the same shallow-review risk the per-file limit exists to prevent. Undecided.
