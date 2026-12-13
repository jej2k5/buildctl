# Phase 55 handoff

The manual links to the five animated walks at `how-it-works/`. The page
loads one recording at a time when narration is on. It uses browser speech if
a clip fails to load. The finished example receipt can be saved as text.

The drawings, captions and receipt lines kept their original content. Every
step has a matching clip. The Pages workflow already copies those clips to the
published site.

The caption for Who can touch what, step 5, says agents can reach only their
providers. `isolation.py` permits outbound traffic when a role enables
network access. Correcting the caption needs a new host recording for that
step so the narration check can pass.

The page uses local CSS and JavaScript so it can run under the console's
existing security policy. The repository console can serve the page. The
regular UI package needs a change to `ui/pyproject.toml` to include the nested
page and its assets.

`record_voice.py` still has its own copy of `speakable`. Update it to use
`diagrams.speakable` once the recorder is in scope.

The manual and diagram rebuild checks passed. The test runner passed with
`BUILDCTL_GATE_PROCESS=1`, including all 103 UI tests. A regular run hit the
workspace's restrictions on nested sandboxes and local socket binds.
The phase gate still needs to run in buildctl's sandbox.
