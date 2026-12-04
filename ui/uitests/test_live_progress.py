"""The web console's heartbeat, elapsed clocks and activity entry motion."""
import json
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta, timezone

from buildctl_ui.demo import running_heartbeat
from buildctl_ui.server import WEB
from buildctl_ui.words import ACTIVITY_WORDS, HEARTBEAT_WORDS, PHASE_DETAIL_WORDS


class LiveProgressTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is needed to render the browser templates")
    def test_rendered_progress(self):
        script = """
const assert = require("node:assert/strict");
const boot = new Date(2026, 11, 3, 14, 2).getTime();
Date.now = () => boot;
const stamp = (seconds) => new Date(boot + seconds * 1000).toISOString();
const phase = {number: 13, track: {steps: [
  {name: "Implement", aspect: "clear"},
  {name: "Tests", aspect: "clear"},
  {name: "Review", aspect: "occupied"},
  {name: "Commit", aspect: "pending"},
]}};
const model = {
  phases: Array.from({length: 20}, (_, number) => ({number})),
  config: {limits: {max_phase_minutes: 30}},
  current: {number: 13, deadline_at: stamp(1200)},
  heartbeat: {
    phase: 13, at: stamp(0), track_step: "Review",
    step_started_at: stamp(-400), last_activity_at: stamp(-360), status: "working",
  },
};
const track = () => stepTrack(model, phase);
const working = track();
assert.match(working, /Phase 14 of 20 · step 3 of 4 \\(Review\\)/);
assert.equal((working.match(/step-pulse/g) || []).length, 1);
assert.match(working, /step-pulse[^]*<span class="name">Review/);
assert.match(working, /in progress/);
assert.match(working, /Phase elapsed <time data-progress-start="[^"]+"/);
assert.ok(working.includes(stamp(-600)));
assert.ok(working.includes(stamp(-400)));
assert.doesNotMatch(working, /%|time left/);
assert.doesNotMatch(stepTrack(model, {...phase, number: 12}), /step-pulse/);

const clocks = [stamp(-600), stamp(-400)].map((start) => ({dataset: {progressStart: start}}));
document.querySelectorAll = (selector) => selector === "[data-progress-start]" ? clocks : [];
S.model = model;
S.renderedHeartbeat = "working";
tick();
assert.deepEqual(clocks.map((el) => el.textContent), ["10m 00s", "6m 40s"]);
Date.now = () => boot + 1000;
tick();
assert.deepEqual(clocks.map((el) => el.textContent), ["10m 01s", "6m 41s"]);

model.heartbeat.status = "quiet";
assert.match(track(), /step-pulse step-quiet/);
assert.match(track(), /no output for 6m/);
assert.equal(heartbeatStatus(model.heartbeat, boot + 14999), "quiet");
assert.equal(heartbeatStatus(model.heartbeat, boot + 15000), "stopped_responding");
Date.now = () => boot + 15000;
assert.doesNotMatch(track(), /step-pulse/);
assert.match(track(), /buildctl stopped responding at 14:02/);
assert.match(track(), /Run buildctl status to check the build/);
assert.match(track(), /#sig-unknown/);
assert.doesNotMatch(track(), /#sig-occupied/);
assert.ok(track().includes('data-until="' + stamp(0) + '"'));

model.heartbeat = {status: "stopped_responding"};
assert.equal(heartbeatMessage(model.heartbeat), "buildctl stopped responding");
model.heartbeat = {status: "absent"};
assert.doesNotMatch(track(), /step-pulse|elapsed|no output|stopped responding/);

(async () => {
  const feedModel = {evidence: {recording: true}, state: {current_phase: 13}};
  const row = {record: "call", seq: 1, kind: "ran", source: "observed", at: stamp(0)};
  let feed = {phase: 13, rows: [row]};
  global.fetch = async () => ({ok: true, json: async () => feed});
  document.querySelector = () => ({dataset: {activityPhase: "13"}});

  await loadActivity(feedModel);
  assert.doesNotMatch(activityPanel(feedModel, 13), /activity-arrived/);
  feed = {...feed, rows: [row, {...row, seq: 2}]};
  await loadActivity(feedModel);
  const html = activityPanel(feedModel, 13);
  assert.equal((html.match(/activity-arrived/g) || []).length, 1);
  assert.match(html, /activity-arrived" tabindex="0" data-record="call" data-seq="2"/);
  S.newActivityRows.clear();
  assert.equal(await loadActivity(feedModel), false);
  assert.doesNotMatch(activityPanel(feedModel, 13), /activity-arrived/);
})().catch((error) => { console.error(error); process.exitCode = 1; });
"""
        source = (WEB / "app.js").read_text().split("// ---------- start ----------")[0]
        prelude = (
            "const document = {addEventListener() {}}; const window = {addEventListener() {}};\n"
            f"const ACTIVITY_WORDS = {json.dumps(ACTIVITY_WORDS)};\n"
            f"const PHASE_DETAIL_WORDS = {json.dumps(PHASE_DETAIL_WORDS)};\n"
            f"const HEARTBEAT_WORDS = {json.dumps(HEARTBEAT_WORDS)};\n"
        )
        result = subprocess.run(["node", "-"], input=prelude + source + script,
                                text=True, capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_reduced_motion_disables_both_animations(self):
        css = (WEB / "app.css").read_text()
        rule = css.split("@media (prefers-reduced-motion: reduce)", 1)[1].split("@media", 1)[0]
        self.assertRegex(rule, r"\.step-pulse \.sig, \.feed \.activity-arrived \{ animation: none;")
        self.assertIn(".steps .motion-label { display: block; }", rule)
        self.assertIn("step-pulse 3s ease-out infinite", css)
        self.assertIn(".step-quiet .sig { animation-duration: 7s; }", css)

    def test_running_demo_cycles(self):
        launch = datetime(2026, 12, 3, tzinfo=timezone.utc)
        for elapsed, expected in [(0, "working"), (20, "quiet"), (40, "stopped_responding"),
                                  (60, "absent"), (80, "working")]:
            with self.subTest(elapsed=elapsed):
                model = {"generated_at": (launch + timedelta(seconds=elapsed)).isoformat(),
                         "lock": {"held": True, "pid": 123, "at": launch.isoformat()}}
                heartbeat = running_heartbeat(model)
                self.assertEqual(heartbeat["status"], expected)
                if expected != "absent":
                    self.assertEqual(heartbeat["step_started_at"], (launch - timedelta(minutes=14)).isoformat())
