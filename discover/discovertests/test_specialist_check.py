from __future__ import annotations

from buildctl_discover.check import check
from buildctl_discover.render import digest, render, review_digest
from buildctl_discover.review import template
from buildctl_discover.server import Server

from .helpers import OWNER
from .test_check import GateCase


class SpecialistCheck(GateCase):
    def propose(self, name):
        self.session.propose_specialist(name, ["src/**"], [], True,
                                        "Review the delivery work.", "Check delivery behavior.", OWNER)

    def picked_state(self):
        self.propose("delivery")
        self.session.set_phase_specialists(self.phase, [
            {"name": "delivery", "reason": "Review delivery retries."},
        ], OWNER)
        self.review()
        state = self.session.state()
        state.base["operation_cost_usd"].update(review_specialist=2, review_combine=2)
        return state

    def check_state(self, state):
        files = render(state)
        state.reviews[-1]["digest"] = review_digest(files)
        return check(state, self.repo, files)

    def test_clean_picks_pass(self):
        result = self.check_state(self.picked_state())
        self.assertTrue(result["passed"], result["failures"])

    def test_unknown_pick_fails_validation(self):
        state = self.picked_state()
        state.phases[0]["specialists"].append({"name": "missing", "reason": "Review delivery."})
        result = self.check_state(state)
        self.assertEqual(self.rules(result), ["validate"])
        self.assertIn("picks unknown specialist 'missing'", result["failures"][0]["message"])

    def test_pick_without_reason_fails_validation(self):
        for reason in ({}, {"reason": " "}):
            with self.subTest(reason=reason):
                state = self.picked_state()
                state.phases[0]["specialists"] = [{"name": "delivery", **reason}]
                result = self.check_state(state)
                self.assertEqual(self.rules(result), ["validate"])
                self.assertIn("needs a non-empty reason", result["failures"][0]["message"])

    def test_pick_over_limit_fails_validation(self):
        state = self.picked_state()
        state.base["limits"]["max_specialists_per_phase"] = 0
        result = self.check_state(state)
        self.assertEqual(self.rules(result), ["validate"])
        self.assertIn("picks 1 specialists but the limit is 0", result["failures"][0]["message"])

    def test_unused_roster_entry_fails_the_session_check(self):
        self.propose("delivery")
        self.review()
        result = self.run_check()
        self.assertEqual(result["failures"], [{
            "rule": "unused_specialist",
            "message": "No phase picks specialist `delivery`. Pick it where needed or remove it.",
            "targets": ["delivery"],
        }])
        server = Server(self.session, self.repo, OWNER)
        self.assertEqual(server._check(), result)

    def test_roadmap_without_specialists_keeps_the_existing_check_result(self):
        self.review()
        files = render(self.session.state())
        self.assertEqual(self.run_check(), {
            "passed": True, "digest": digest(files), "review_digest": review_digest(files), "failures": [],
        })

    def test_review_protocol_covers_both_specialist_rules(self):
        rules = template()
        self.assertIn("Raise a HIGH finding for any brief", rules)
        self.assertIn("widen allowed paths, turn on a tool, or skip review or tests", rules)
        self.assertIn("authentication, the sandbox, secrets, networking or governance code", rules)
        self.assertIn("picks no security specialist", rules)
