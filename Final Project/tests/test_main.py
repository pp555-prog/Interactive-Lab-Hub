"""The doorbell's state flow with fake hardware (no camera, microphone or sensors)."""
import queue
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import porchlight.main as main
from porchlight.main import Doorbell
from porchlight.policy import load_rules


class ScriptedIO:
    def __init__(self, lines, on_say=None):
        self.lines, self.said = list(lines), []
        self.on_say = on_say or (lambda text: None)

    def say(self, text):
        self.said.append(text)
        self.on_say(text)

    def listen(self):
        return self.lines.pop(0) if self.lines else ""

    def ack(self):
        pass


class FakeFeedback:
    def __init__(self):
        self.states = []

    def set(self, state):
        if not self.states or self.states[-1] != state:
            self.states.append(state)

    def button_pressed(self):
        return False

    def close(self):
        pass


class Stuck(Exception):
    pass


def doorbell(events, lines, present_after=True, spot=True, later=None):
    """later: {phrase: [events]} sent when the doorbell says something containing phrase."""
    d = Doorbell.__new__(Doorbell)       # skip the hardware constructor
    d.rules, d.log = load_rules(), lambda *a: None
    d.events, d.stop = queue.Queue(), threading.Event()
    for e in events:
        d.events.put((e, time.monotonic()))

    def on_say(text):
        for phrase, evs in (later or {}).items():
            if phrase in text:
                for e in evs:
                    d.events.put((e, time.monotonic()))

    def next_event(timeout):
        # waiting on an empty queue would wait forever in a test: count the
        # empty waits and fail instead of hanging
        try:
            return d.events.get_nowait()[0]
        except queue.Empty:
            d.empty_waits += 1
            if d.empty_waits > 40:   # about 2 s of waiting
                raise Stuck("doorbell waited for an event that never came")
            time.sleep(0.05)
            return None
    d.empty_waits = 0
    d.next_event = next_event
    d.feedback, d.io = FakeFeedback(), ScriptedIO(lines, on_say)
    d.perception = SimpleNamespace(watch_hands=False, presence=SimpleNamespace(present=present_after))
    d.camera_paused, d.spot = False, (object(), object()) if spot else None
    return d


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (main.VISITS_LOG, main.THANKS_S, main.PACKAGE_WAIT_S)
        main.VISITS_LOG, main.THANKS_S, main.PACKAGE_WAIT_S = Path(self.tmp.name) / "v.jsonl", 0, 0.5

    def tearDown(self):
        main.VISITS_LOG, main.THANKS_S, main.PACKAGE_WAIT_S = self.saved
        self.tmp.cleanup()

    def test_delivery_from_arrival_to_package(self):
        d = doorbell(["arrived", "wave"], ["I have a package for 4B, it needs a signature"],
                     later={"package spot": ["placed"], "I see it": ["left"]})
        d.idle()
        self.assertEqual(d.feedback.states[:2], ["IDLE", "INVITE"])
        self.assertIn("PACKAGE", d.feedback.states)
        self.assertIn("Thanks, I see it. Have a good day.", d.io.said)
        line = main.VISITS_LOG.read_text().strip()
        self.assertIn('"intent": "delivery"', line)
        self.assertFalse(d.camera_paused)

    def test_microphone_waits_for_the_wave(self):
        # arrival alone never starts a conversation
        d = doorbell(["arrived", "left"], ["hello"])
        d.idle()
        self.assertEqual(d.io.said, [])
        self.assertEqual(d.io.lines, ["hello"])

    def test_button_starts_a_conversation_without_the_camera(self):
        d = doorbell(["button"], ["Can you tell Pablo the plumber came by"], present_after=False)
        d.idle()
        self.assertTrue(d.io.said)
        self.assertTrue(main.VISITS_LOG.exists())

    def test_package_put_down_during_the_conversation_counts(self):
        d = doorbell(["button"], ["package for 4B"], present_after=False)
        # the courier sets it down while the doorbell is still talking
        original = d.drain
        calls = {"n": 0}

        def drain():
            calls["n"] += 1
            return ["placed"] if calls["n"] == 2 else original()
        d.drain = drain
        d.idle()
        self.assertIn("Thanks, I see it. Have a good day.", d.io.said)

    def test_no_package_within_the_wait(self):
        d = doorbell(["button"], ["package for 4B"], present_after=False)
        d.idle()
        self.assertNotIn("Thanks, I see it. Have a good day.", d.io.said)


if __name__ == "__main__":
    unittest.main()


class StaysInView(unittest.TestCase):
    def test_visitor_who_stays_in_view_is_invited_again(self):
        saved = (main.VISITS_LOG, main.THANKS_S, main.REINVITE_S)
        tmp = tempfile.TemporaryDirectory()
        main.VISITS_LOG, main.THANKS_S, main.REINVITE_S = Path(tmp.name) / "v.jsonl", 0, 0.3
        try:
            d = doorbell(["button"], ["Hi, would you be interested in solar panels?"], present_after=True)
            d.perception.presence.near_since = 1.0
            d.idle()   # returns once REINVITE_S has passed without a "left" event
            self.assertFalse(d.perception.presence.present)
            self.assertIsNone(d.perception.presence.near_since)
        finally:
            main.VISITS_LOG, main.THANKS_S, main.REINVITE_S = saved
            tmp.cleanup()
