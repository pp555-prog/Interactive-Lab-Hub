"""Package-spot rule on simulated readings (no sensor needed)."""
import unittest

from porchlight.package_spot import SpotRule


def run(timeline, period=0.2):
    rule, t, events = SpotRule(), 0.0, []
    for seconds, reading in timeline:
        for _ in range(round(seconds / period)):
            e = rule.update(t, reading)
            if e:
                events.append((round(t, 1), e))
            t += period
    return events


class SpotRuleTest(unittest.TestCase):
    def test_package_placed_then_picked_up(self):
        events = run([(2, 5), (5, 3000), (5, 5)])
        self.assertEqual([e for _, e in events], ["placed", "picked_up"])
        self.assertAlmostEqual(events[0][0], 3.0)  # covered at 2.0 s + 1.0 s

    def test_hand_passing_over_is_not_a_package(self):
        self.assertEqual(run([(2, 5), (0.4, 3000), (3, 5)]), [])

    def test_brief_dip_does_not_count_as_picked_up(self):
        events = run([(3, 3000), (1, 5), (3, 3000)])
        self.assertEqual([e for _, e in events], ["placed"])

    def test_reading_between_thresholds_keeps_the_state(self):
        # hysteresis: a reading in the gap neither places nor clears
        self.assertEqual(run([(5, 1000)]), [])
        events = run([(3, 3000), (5, 1000)])
        self.assertEqual([e for _, e in events], ["placed"])


if __name__ == "__main__":
    unittest.main()
