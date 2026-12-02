"""Presence and wave rules on simulated data (no camera needed)."""
import math
import random
import unittest

from porchlight.perception import HandSlots, Presence, WaveDetector

FPS = 12


def frames(seconds, fps=FPS):
    return [i / fps for i in range(int(seconds * fps))]


def run_wave(xs, size=0.1, palm=True):
    w = WaveDetector()
    return [t for t, x in xs if w.update(t, x, size, palm)]


class WaveRule(unittest.TestCase):
    def test_wave_is_detected_within_about_a_second(self):
        # palm swings 0.08 of the frame width each side, about 1.5 swings per second
        xs = [(t, 0.5 + 0.08 * math.sin(2 * math.pi * 0.8 * t)) for t in frames(3)]
        hits = run_wave(xs)
        self.assertTrue(hits)
        self.assertLess(hits[0], 1.6)

    def test_small_tremor_is_not_a_wave(self):
        xs = [(t, 0.5 + 0.01 * math.sin(2 * math.pi * 3 * t)) for t in frames(3)]
        self.assertEqual(run_wave(xs), [])

    def test_hand_drifting_across_is_not_a_wave(self):
        xs = [(t, 0.2 + 0.2 * t) for t in frames(3)]
        self.assertEqual(run_wave(xs), [])

    def test_closed_hand_waving_does_not_count(self):
        xs = [(t, 0.5 + 0.08 * math.sin(2 * math.pi * 0.8 * t)) for t in frames(3)]
        self.assertEqual(run_wave(xs, palm=False), [])

    def test_slow_back_and_forth_is_not_a_wave(self):
        # one direction change every 2 s never gives two changes within 1.5 s
        xs = [(t, 0.5 + 0.08 * math.sin(2 * math.pi * 0.25 * t)) for t in frames(8)]
        self.assertEqual(run_wave(xs), [])

    def test_far_small_hand_still_counts(self):
        # far from the camera: hand and swing both smaller, same ratio
        xs = [(t, 0.5 + 0.03 * math.sin(2 * math.pi * 0.8 * t)) for t in frames(3)]
        self.assertTrue(run_wave(xs, size=0.04))


    def test_still_hand_with_jitter_and_noisy_size_is_not_a_wave(self):
        # measured on the Pi 2026-12-01: a hand held still near the frame edge,
        # x jittering about 0.01, size jumping between 0.001 and 0.04
        rng = random.Random(1)
        w = WaveDetector()
        hits = [t for t in frames(20, fps=15)
                if w.update(t, 0.05 + rng.uniform(-0.01, 0.01), rng.choice([0.001, 0.015, 0.03, 0.04]), True)]
        self.assertEqual(hits, [])

    def test_real_wave_with_jitter_still_counts(self):
        rng = random.Random(2)
        xs = [(t, 0.5 + 0.08 * math.sin(2 * math.pi * 0.8 * t) + rng.uniform(-0.01, 0.01))
              for t in frames(3, fps=15)]
        self.assertTrue(run_wave(xs, size=0.05))

    def test_one_long_wave_gives_one_event(self):
        xs = [(t, 0.5 + 0.08 * math.sin(2 * math.pi * 0.8 * t)) for t in frames(2.5)]
        self.assertEqual(len(run_wave(xs)), 1)


class TwoHands(unittest.TestCase):
    def test_wave_survives_a_resting_hand_flickering_in_and_out(self):
        # measured 2026-12-01: the waving hand swings 0.53-0.62 about every 0.4 s
        # while the other hand drops in and out of detection
        slots, hits = HandSlots(), []
        for k, t in enumerate(frames(3, fps=10)):
            wave = (0.575 + 0.045 * math.sin(2 * math.pi * 1.25 * t), 0.055, True)
            hands = [(0.25, 0.05, True), wave] if k % 2 else [wave]
            if slots.update(t, hands):
                hits.append(t)
        self.assertTrue(hits)
        self.assertLess(hits[0], 1.5)

    def test_quick_wave_at_low_frame_rate_still_counts(self):
        # measured 2026-12-01 with the capped camera loop: ~8 hand frames a second,
        # swing 0.53-0.62 every ~0.4 s
        slots, hits = HandSlots(), []
        for t in frames(3, fps=8):
            if slots.update(t, [(0.575 + 0.045 * math.sin(2 * math.pi * 1.25 * t), 0.055, True)]):
                hits.append(t)
        self.assertTrue(hits)
        self.assertLess(hits[0], 1.5)

    def test_blurred_frames_do_not_break_a_wave(self):
        # measured 2026-12-01: during a fast wave about one frame in three fails
        # the open-palm check because of motion blur
        slots, hits = HandSlots(), []
        for k, t in enumerate(frames(3, fps=8)):
            x = 0.52 + 0.04 * math.sin(2 * math.pi * 1.25 * t)
            if slots.update(t, [(x, 0.058, k % 3 != 1)]):
                hits.append(t)
        self.assertTrue(hits)
        self.assertLess(hits[0], 1.5)

    def test_two_still_hands_are_not_a_wave(self):
        slots = HandSlots()
        self.assertFalse(any(slots.update(t, [(0.25, 0.05, True), (0.58, 0.05, True)])
                             for t in frames(5, fps=10)))


class PresenceRule(unittest.TestCase):
    def run_presence(self, timeline, period=0.5):
        p = Presence()
        events, t = [], 0.0
        for seconds, fracs in timeline:
            for _ in range(int(seconds / period)):
                e = p.update(t, fracs)
                if e:
                    events.append((round(t, 1), e))
                t += period
        return events

    def test_walking_past_does_not_invite(self):
        self.assertEqual(self.run_presence([(5, []), (1, [0.6]), (5, [])]), [])

    def test_far_person_does_not_invite(self):
        self.assertEqual(self.run_presence([(10, [0.2])]), [])

    def test_visit_arrives_then_leaves(self):
        events = self.run_presence([(2, []), (10, [0.6]), (6, [])])
        self.assertEqual([e for _, e in events], ["arrived", "left"])
        self.assertAlmostEqual(events[0][0], 3.5)  # near at 2.0 s + 1.5 s dwell

    def test_brief_dropout_does_not_end_the_visit(self):
        # YOLO misses the person for 1 s mid-visit
        events = self.run_presence([(5, [0.6]), (1, []), (5, [0.6]), (5, [])])
        self.assertEqual([e for _, e in events], ["arrived", "left"])


if __name__ == "__main__":
    unittest.main()
