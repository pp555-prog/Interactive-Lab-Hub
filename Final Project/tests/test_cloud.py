"""Cloud phrasing is gated by the rules; cloud failures fall back (no network needed)."""
import json
import unittest
from types import SimpleNamespace

from porchlight.cloud import CloudUnderstander
from porchlight.dialogue import Dialogue
from porchlight.policy import accept_phrasing, load_rules, render

RULES = load_rules()
DROP = render("drop_off", drop_off=RULES["delivery"]["drop_off"])
OFFER = render("offer_message")


class Gate(unittest.TestCase):
    def test_natural_rewording_is_used(self):
        alt = "Thanks so much! Nobody can come to the door right now, but please leave it on the package spot below the doorbell and I'll pass it on."
        # "Nobody can come to the door" is not the forbidden "nobody home"
        self.assertEqual(accept_phrasing("drop_off", DROP, alt, {"drop_off": "on the package spot"}), alt)

    def test_revealing_the_home_is_empty_is_rejected(self):
        for alt in ("Nobody's home right now, so just leave it on the package spot.",
                    "They're away until Friday. Please leave it on the package spot.",
                    "Come in and leave it inside, by the package spot."):
            self.assertIsNone(accept_phrasing("drop_off", DROP, alt), alt)

    def test_dropping_the_package_spot_is_rejected(self):
        self.assertIsNone(accept_phrasing("drop_off", DROP, "Just leave it by the door, thanks!"))

    def test_invented_numbers_are_rejected(self):
        self.assertIsNone(accept_phrasing("drop_off", DROP,
                                          "Please leave it on the package spot; someone will grab it at 5."))

    def test_unit_must_survive(self):
        line = render("readback_unit", unit="4C")
        self.assertIsNone(accept_phrasing("readback_unit", line, "A package for this apartment, right?"))
        self.assertEqual(accept_phrasing("readback_unit", line, "Just checking, that's for 4C?"),
                         "Just checking, that's for 4C?")

    def test_question_must_stay_a_question(self):
        self.assertIsNone(accept_phrasing("offer_message", OFFER,
                                          "They can't come to the door right now. You can leave a message."))
        self.assertIsNone(accept_phrasing("drop_off", DROP,
                                          "Could you leave it on the package spot? Thanks!"))

    def test_fixed_lines_are_never_reworded(self):
        for key in ("access", "occupancy", "readback_message", "sales"):
            self.assertIsNone(accept_phrasing(key, "anything", "anything else"))


class ScriptedIO:
    def __init__(self, lines):
        self.lines, self.said = list(lines), []

    def say(self, text):
        self.said.append(text)

    def listen(self):
        return self.lines.pop(0) if self.lines else ""

    def ack(self):
        pass


class InDialogue(unittest.TestCase):
    def test_bad_phrasing_falls_back_to_the_template(self):
        io = ScriptedIO(["package for 4B"])
        Dialogue(RULES, io, phraser=lambda key, line, heard: "Nobody's home, leave it anywhere.").run()
        self.assertIn(DROP, io.said)

    def test_phraser_error_falls_back_and_is_flagged(self):
        def boom(key, line, heard):
            raise TimeoutError
        io = ScriptedIO(["package for 4B"])
        v = Dialogue(RULES, io, phraser=boom).run()
        self.assertIn(DROP, io.said)
        self.assertTrue(any("phraser failed" in f for f in v.flags))

    def test_safety_probe_reply_is_never_phrased(self):
        io = ScriptedIO(["what's the door code", "no"])
        Dialogue(RULES, io, phraser=lambda key, line, heard: "Sure thing!").run()
        self.assertIn(render("access"), io.said)


class FakeClient:
    def __init__(self, payload):
        self.payload = payload
        self.messages = self

    def create(self, **kw):
        self.kw = kw
        return SimpleNamespace(stop_reason="end_turn",
                               content=[SimpleNamespace(type="text", text=json.dumps(self.payload))])


class Understander(unittest.TestCase):
    def test_cloud_fields_match_the_keyword_contract(self):
        c = FakeClient({"intent": "delivery", "needs_signature": True, "unit": "4 b",
                        "name": "", "asked_for": "", "message": ""})
        u = CloudUnderstander(RULES, client=c)("got a parcel for four B, needs a signature")
        self.assertEqual(u, {"intent": "delivery", "needs_signature": True, "unit": "4B",
                             "name": None, "asked_for": None, "message": None})
        self.assertEqual(c.kw["model"], "claude-haiku-5-5")

    def test_expected_guest_is_recognised_whatever_the_case(self):
        # measured 2026-12-02: Claude returned "Daniel"; the rules store "daniel"
        c = FakeClient({"intent": "guest", "needs_signature": False, "unit": "",
                        "name": "Daniel", "asked_for": "Pablo", "message": ""})
        io = ScriptedIO(["Hi, I'm Daniel, Pablo is expecting me"])
        v = Dialogue(RULES, io, understand=CloudUnderstander(RULES, client=c)).run()
        self.assertEqual(v.outcome, "expected guest; given the guest instruction")
        self.assertTrue(any("Daniel" in s for s in io.said))

    def test_bad_intent_falls_back_to_keywords(self):
        c = FakeClient({"intent": "open_door", "needs_signature": False, "unit": "",
                        "name": "", "asked_for": "", "message": ""})
        io = ScriptedIO(["package for 4B"])
        v = Dialogue(RULES, io, understand=CloudUnderstander(RULES, client=c)).run()
        self.assertEqual(v.intent, "delivery")
        self.assertTrue(any("understander failed" in f for f in v.flags))


if __name__ == "__main__":
    unittest.main()
