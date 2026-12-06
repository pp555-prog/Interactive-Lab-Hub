"""MQTT publishing of visit summaries, with a fake publisher (no broker needed)."""
import json
import unittest
from datetime import datetime

from porchlight.dialogue import Visit
from porchlight.summary import TOPIC, publish


def sample():
    return Visit(started=datetime(2026, 12, 2, 11, 31), intent="delivery", unit="4B", signature=True,
                 outcome="told to leave it on the package spot", wait_package=True,
                 package_placed_at=datetime(2026, 12, 2, 11, 31, 40))


class Publish(unittest.TestCase):
    def test_summary_goes_to_the_topic_as_json(self):
        sent = {}

        def single(topic, payload, **kw):
            sent.update(topic=topic, payload=payload, **kw)
        self.assertTrue(publish(sample(), single=single))
        self.assertEqual(sent["topic"], TOPIC)
        self.assertEqual(sent["hostname"], "localhost")
        data = json.loads(sent["payload"])
        self.assertEqual(data["intent"], "delivery")
        self.assertIn("signature requested", data["summary"])

    def test_broker_down_does_not_raise(self):
        def single(*a, **kw):
            raise ConnectionRefusedError
        self.assertFalse(publish(sample(), single=single))


if __name__ == "__main__":
    unittest.main()
