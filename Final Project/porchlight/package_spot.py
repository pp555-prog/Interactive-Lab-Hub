"""Package spot: a VCNL4040 looking up through the marked drop-off spot.

Adapted from Lab 4's Thirst Nudge coaster: a reading must stay high for a
moment before it counts as "placed" and low for longer before "picked up", so
a hand passing over or a single noisy reading does not count.

    python -m porchlight.package_spot --calibrate   # print raw readings
    python -m porchlight.package_spot --watch       # print placed / picked_up events

The decision rule (SpotRule) is plain Python so it can be tested without the sensor.
"""
import argparse
import time

# Starting values; tuned on the bench with a box and envelopes (Day 3).
PLACED_AT = 1500     # reading at or above this counts as covered
CLEAR_BELOW = 500    # reading below this counts as empty (gap = hysteresis)
PLACED_S = 1.0       # covered this long -> "placed"
CLEARED_S = 2.0      # empty this long -> "picked_up"
READ_PERIOD = 0.2


class SpotRule:
    def __init__(self, placed_at=PLACED_AT, clear_below=CLEAR_BELOW,
                 placed_s=PLACED_S, cleared_s=CLEARED_S):
        self.placed_at, self.clear_below = placed_at, clear_below
        self.placed_s, self.cleared_s = placed_s, cleared_s
        self.occupied = False
        self.since = None  # when the reading started disagreeing with the state

    def update(self, t, reading):
        """Returns "placed", "picked_up" or None."""
        if self.occupied:
            changing = reading < self.clear_below
        else:
            changing = reading >= self.placed_at
        if not changing:
            self.since = None
            return None
        if self.since is None:
            self.since = t
        if t - self.since >= (self.cleared_s if self.occupied else self.placed_s):
            self.occupied = not self.occupied
            self.since = None
            return "placed" if self.occupied else "picked_up"
        return None


class Sensor:
    """SparkFun Qwiic VCNL4040 (address 0x60)."""

    def __init__(self, tries=5):
        import qwiic_proximity
        self.dev = qwiic_proximity.QwiicProximity()
        if not self.dev.connected:
            raise RuntimeError("VCNL4040 not found on I2C (expected 0x60); check the Qwiic cable")
        for attempt in range(tries):
            try:  # begin() fails about 1 start in 10 on this board (Lab 4), so retry
                if self.dev.begin() is not False:
                    return
            except OSError:
                pass
            time.sleep(0.2)
        raise RuntimeError("VCNL4040 found but begin() kept failing")

    def read(self):
        return self.dev.get_proximity()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--seconds", type=float, default=60)
    args = parser.parse_args()
    sensor, rule = Sensor(), SpotRule()
    start = time.monotonic()
    while (now := time.monotonic()) - start < args.seconds:
        reading = sensor.read()
        event = rule.update(now, reading)
        if args.calibrate:
            print(f"{now - start:6.1f}s  {reading:5d}  {'covered' if rule.occupied else 'empty'}", flush=True)
        if event:
            print(f"{now - start:6.1f}s  EVENT {event} (reading {reading})", flush=True)
        time.sleep(READ_PERIOD)


if __name__ == "__main__":
    main()
