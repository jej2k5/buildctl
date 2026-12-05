## A real build, end to end {#end-to-end}

I gave buildctl a one-page request for a small app and left it alone. Eight minutes later, the code was written, checked, reviewed and documented, and the build was waiting for my signature. I wrote the plan on 27 November 2026 and ran it that day. I ran the same plan again on 29 November, after buildctl's screens changed to plain words, and a third time on 4 December, on buildctl 0.4.0. This chapter follows the third run, with the earlier ones where they went differently, and gives the commands so you can repeat it. The times and costs come from buildctl's own logs.

AI agents write decent code now. What I couldn't do was leave one alone. An agent says it's done, and the proof is tests it wrote itself. It edits files nobody asked about. It doesn't stop when it should, and nobody counts what it spends. Afterwards, all I had was its word. buildctl sits between me and the agents. It locks a written plan, including what "done" means, before any code. It checks the work with tests the builder didn't write. A second AI reviews the work with read-only tools. The agents run in a sandbox. It stops at a daily spending limit, waits for my signature where the plan says to, and logs everything.

| Step | Time | Cost |
|---|---|---|
| The plan, 27 November (my Claude subscription, outside buildctl's budget; the interviewer's reported usage, without the 12 review calls) | 43 min | $8.50 |
| The run, both pieces, 4 December (buildctl's estimate; the Claude reviewer reported $1.56) | 7 min 52 s | $12.00 |
| Recorded demo | 10 s | $0 |
| Release notes and demo script | 73 s | $4.00 |

### The plan {#e2e-discovery}

The test project was a bill splitter: bill, people and tip in, exact shares out. The shares add up to the total, and no one pays more than a cent extra. It needed a command line and a small local web page. I wrote that on one page, and wrote one more file by hand: the steps for the demo recording at the end.

```json
{"title": "Split a dinner bill three ways", "steps": [
  {"name": "The page opens", "open": "/", "expect": "Split the bill", "hold": 1.5},
  {"name": "Enter the total", "type": {"target": "css:#total", "text": "84.50"}},
  {"name": "Three people", "type": {"target": "css:#people", "text": "3"}},
  {"name": "Eighteen percent tip", "type": {"target": "css:#tip", "text": "18"}},
  {"name": "Split it", "click": "Split", "expect": "Each person pays", "hold": 3}]}
```

An AI interviewer turned my page into a plan through `buildctl-discover`:

```sh
buildctl-discover start
claude -p "Run discovery for the splitbill repository…" \
  --mcp-config mcp.json --allowedTools mcp__discover
```

It recorded every decision (18, of which 16 still stand after two were replaced), two pieces of work, and the checks each piece has to pass. It can't write the plan files; buildctl renders them from what it recorded. A separate, read-only Claude session reviewed the plan and sent it back with problems, twelve times over.

**A check that fails correct code costs money on every attempt. I found one before spending anything.** Before paying for a run, I wrote a quick throwaway version of the app and ran all 13 checks against it. Twelve passed. One banned `urllib.parse`, the standard module for reading the web form, and the instructions never mentioned the ban. A short third round of discovery fixed only that.

The reviewer caught a second one. I'd asked for a test that the web server answers on its port, but on macOS buildctl runs checks with the network off completely, so that test could never pass. I changed the plan: test the page's logic directly, and prove the live port with the recorded demo, which is allowed to serve locally. I caught a third problem myself. A browser's number box rejects `84.50` unless it's told to allow cents (`step="0.01"`), so the demo would have stalled on the first field.

`buildctl-ui --session default` [shows the plan](#console-discovery) while it is still a draft:

![The finished plan in the console: ready to finalize, two pieces of work and the stop after them, no open problems, and the interviewer's log ending with the open question parked and the plan finalized. Filmed on 27 November, before the screens changed to plain words.](media/e2e-discovery.gif)

My one open question, whether to support uneven splits, I parked as an accepted risk; only the operator can do that. Then I locked the plan:

```sh
$ buildctl-discover finalize --confirm 16f65177
Wrote 8 files from proposal 16f6517796c8.
$ git commit -q -m "Roadmap from discovery"
$ buildctl trust init --to f343765e8db7… --confirm f343765e8db7…
$ buildctl isolation verify
{ "backend": "macos-sandbox-exec-v2-deny-default", … "status": "PASS", … }
$ buildctl auth check
{ "implementer": { "auth_method": "ChatGPT", "authenticated": true, … },
  "reviewer": { "auth_method": "claude.ai", "authenticated": true, … }, "status": "PASS" }
```

On the second and third runs, the same `trust init` printed the same fingerprint of the plan, `4ed25b91…`, byte for byte. That is how I know all three runs built from the same plan. `trust init` records a fingerprint of the plan, the instructions, the exact agent programs and buildctl itself. If any of those change, work stops until someone looks. `isolation verify` checks that the sandbox actually holds on this machine. The first `finalize` refused because `build.yaml` wasn't committed yet; it won't overwrite a file Git can't restore.

![The console as the run starts: two pieces of work in plain words and a stop after the web page, then Setup with the pinned commit and a sandbox checked just now.](media/e2e-plan.gif)

### The run {#e2e-run}

```sh
buildctl start
```

I did something else. For each piece, Codex wrote the code and the checks ran in the sandbox. A documentation pass updated the README and changelog, then Claude reviewed the code and docs together, read-only. Only then did buildctl commit.

![Mid-run: the first piece being written, $2 spent, Start locked while work is running, with the reason in plain words.](media/e2e-running.gif)

Both pieces were done in 7 minutes 52 seconds.

| Piece | What it took | Estimate | Reviewer reported | Time |
|---|---|---|---|---|
| Core and command line | build, docs, review | $6.00 | $1.09 | 4 min 0 s |
| Web page | build, docs, review | $6.00 | $0.47 | 3 min 52 s |

Every check passed on the first attempt, as on the second run. The first run had cost $16 because the first piece failed its check twice, and that was my fault. My starter files included an empty `tests/__init__.py`, and buildctl won't accept an empty required file. It sent the work back until the file had content, which cost $4. For the later runs I gave that file one line.

**The estimate is a budget, not a bill.** buildctl reserves a flat $2 before every agent call, so a call that can't be paid for never starts. Since 0.4.0 it also keeps what each agent reports. Here the Claude reviewer reported $1.56 for both reviews, against $4 reserved for them. Codex runs on a ChatGPT plan, so it reports tokens, not dollars: about 981,000 input tokens, most of them repeats it had already read. On buildctl's own much larger changes, the same reviews averaged about $5 each, so the flat rate runs high on a small app and low on a big one. `buildctl costs` shows both numbers side by side.

**The third run failed once before it started for real, and that was my fault too.** I had reinstalled buildctl the day before on a copy of Python kept inside my home folder. The sandbox hides the home folder from every check, so the test environment buildctl built from that Python couldn't start, and every check failed before running a line of the app. The builder spent three fix rounds, $8, trying to repair tests that had never run. I reinstalled buildctl on a Python outside the home folder and ran the plan again from the start. buildctl should catch that setup before spending anything; that fix is next.

On the first run, the reviewer flagged a real risk: the number parser accepted numbers of any length, and the web page passed it whatever anyone typed, so a huge number could tie up the server. The later runs capped the head count at 50 and answer bad input with an error page. The reviewer passed both pieces this time, with one low note on each about the same corner: a fallback that reads amounts longer than Python's usual 4,300-digit limit, which no test exercises. Low notes stay open as "fix later" and don't block the sign-off.

The documentation pass left this in the changelog:

```markdown
- Added `python -m splitbill TOTAL --people N --tip PCT` to print each person's share
  and the total with tip. The command rounds tips half up to the cent and assigns
  leftover cents to the first people.
- Added `python -m splitbill.web PORT` to serve a bill-splitting form on `127.0.0.1`
  only. Submitting the form shows each person's share and the total with tip.
```

### Seeing it work {#e2e-demo}

```sh
$ buildctl-drafts record --milestone mvp
  ok    1. The page opens
  ok    2. Enter the total
  ok    3. Three people
  ok    4. Eighteen percent tip
  ok    5. Split it
Recording in …/drafts/20261205-020855/demo. Nothing was committed or published.
```

buildctl started the finished app from a clean copy of the code awaiting sign-off, in a sandbox where it can serve a local page and reach nothing else, and a browser locked to that address followed my steps. Ten seconds, no cost.

![The app the build produced: $84.50 for three at 18% comes to $33.24, $33.24 and $33.23, total $99.71.](media/e2e-product.gif)

### Signing off {#e2e-checkpoint}

The plan said to stop after the web page, so it stopped ([CHECKPOINT_REQUIRED](#CHECKPOINT_REQUIRED)). The sign-off screen lists exactly what I'm approving, down to a fingerprint of the code ("tree hash"). To sign, I type its first seven characters. That doesn't prove I read the code. It proves I'm approving this exact version, and if the code changes afterwards, the signature no longer counts.

![Waiting for sign-off: a plain sentence on what is waiting, what happened, and only the actions buildctl will accept.](media/e2e-checkpoint.gif)

![The signature: the one open low note, marked fix later, and the field for the first seven characters of the tree hash.](media/e2e-sign.gif)

### Release notes {#e2e-drafts}

Last, buildctl drafted release notes and a demo script. Each factual sentence has to cite the line it came from, and buildctl checks that the line exists. All 17 claims in the release notes checked out. The first:

> It splits a restaurant bill between friends, tip included, down to the cent.
> (README.md, line 3)

On the first run my own tool told me no. I asked for four drafts. Four could cost up to $16, and only $9 of the day's $25 limit was left, so the console refused. From the terminal, two drafts fit, for $4. The later runs had the same $9 left, so I asked for the same two:

```sh
$ buildctl-drafts make --milestone mvp --only release-notes,demo-script
  release-notes  sourced    17 of 17 claims backed
  demo-script    sourced    24 of 24 claims backed
```

![The release notes with each claim's source beside it, the demo script, and the sign-off for a draft, which only records a decision.](media/e2e-drafts.gif)

### What I took from it {#e2e-lessons}

Run the plan's checks against a throwaway version before you pay; it found a check that would have failed correct code. It missed the empty-file rule, which cost $4 on the first run, so model the file checks too. Check your own setup the same way; the third run lost $8 to mine. The same plan ran three times and wrote different code each time. What stayed the same is what buildctl controls: the pinned plan, the checks, the review and the stop. On macOS, write tests that don't need a network, and let the recorded demo prove the live parts. The spending limit applies to you too.

This run didn't hit the harder cases: two agents disagreeing about a design, a reviewer refusing to pass the work, a docs pass editing files it shouldn't. The [built-in demos](#demo) show each one for free: `buildctl-ui --demo debate`, `--demo blocked` and `--demo docs`.

The real question isn't whether AI can build it. It's whether you can walk away while it does.
