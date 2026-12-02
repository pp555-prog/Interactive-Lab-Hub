"""Presence (YOLO person) and the wave (MediaPipe HandLandmarker) from the webcam.

Load is kept low because the Pi has no active cooler: YOLO checks for a person
about twice a second, and hand tracking runs only while someone is present.

    python -m porchlight.perception --watch       # print presence and wave events
    python -m porchlight.perception --calibrate   # print box size and hand numbers per frame

The decision rules (Presence, WaveDetector) are plain Python so they can be
tested on the laptop without a camera.
"""
import argparse
import math
import time
from collections import deque
from pathlib import Path

MODELS = Path(__file__).resolve().parent.parent / "models"

# Tuned at the door in Phase 2; these are starting values.
NEAR_FRAC = 0.45      # person box height / frame height that counts as "at the door"
DWELL_S = 1.5         # how long they must stay near before the invitation
GONE_S = 3.0          # how long without a near person before they count as gone
WAVE_WINDOW_S = 1.5   # direction changes must happen within this window
WAVE_CHANGES = 2      # at least this many direction changes
WAVE_AMPLITUDE = 0.25 # each swing must move at least this many hand sizes
WAVE_MIN_SWING = 0.04 # ...and at least this fraction of the frame width (jitter on a tiny hand is not a wave)
MIN_HAND_SIZE = 0.02  # floor for the hand size, which is noisy when the hand is small or edge-on
WAVE_COOLDOWN_S = 2.0 # no second wave event right after one
CLOSED_RESET_S = 0.6  # a palm closed this long (a fist, a resting hand) resets the wave
EDGE = 0.02           # a hand with landmarks this close to the frame edge is clipped; ignore it


class Presence:
    """Near-person dwell and departure from box sizes, one update per YOLO frame."""

    def __init__(self, near=NEAR_FRAC, dwell=DWELL_S, gone=GONE_S):
        self.near, self.dwell, self.gone = near, dwell, gone
        self.near_since = None
        self.last_near = None
        self.present = False

    def update(self, t, box_fracs):
        """box_fracs: person box heights as a fraction of the frame. Returns an event or None."""
        is_near = any(f >= self.near for f in box_fracs)
        if is_near:
            self.last_near = t
            if self.near_since is None:
                self.near_since = t
            if not self.present and t - self.near_since >= self.dwell:
                self.present = True
                return "arrived"
        else:
            self.near_since = None
            if self.present and self.last_near is not None and t - self.last_near >= self.gone:
                self.present = False
                return "left"
        return None


def open_palm(lm):
    """At least three of four fingers extended: fingertip farther from the wrist than its middle joint."""
    d = lambda a, b: math.hypot(lm[a].x - lm[b].x, lm[a].y - lm[b].y)
    extended = sum(d(0, tip) > d(0, pip) * 1.1 for tip, pip in ((8, 6), (12, 10), (16, 14), (20, 18)))
    return extended >= 3


def hand_size(lm):
    return math.hypot(lm[0].x - lm[9].x, lm[0].y - lm[9].y) or 1e-6


def clipped(lm, edge=EDGE):
    """True when the hand runs off the side of the frame, where its landmarks are guesses."""
    return min(p.x for p in lm) < edge or max(p.x for p in lm) > 1 - edge


class WaveDetector:
    """Open palm moving side to side: direction changes within a time window.

    update(t, x, size, palm) takes the palm centre x (0..1 of the frame width),
    the hand size in the same units, and whether the palm is open. A swing only
    counts when it travels at least WAVE_AMPLITUDE hand sizes and WAVE_MIN_SWING
    of the frame, so tremor, landmark jitter and a hand drifting slowly across
    the frame do not count. The hand size is a running median because it
    jitters from frame to frame (measured 2026-12-01).
    """

    def __init__(self, window=WAVE_WINDOW_S, changes=WAVE_CHANGES, amplitude=WAVE_AMPLITUDE,
                 min_swing=WAVE_MIN_SWING, cooldown=WAVE_COOLDOWN_S):
        self.window, self.changes, self.amplitude = window, changes, amplitude
        self.min_swing, self.cooldown = min_swing, cooldown
        self.quiet_until = float("-inf")
        self.closed_since = None  # kept across resets, so a fist keeps resetting
        self.reset()

    def reset(self):
        self.turns = deque()      # times of direction changes
        self.direction = 0        # +1 moving right, -1 moving left
        self.extreme = None       # x where the current swing started
        self.last_x = None
        self.sizes = deque(maxlen=9)

    def update(self, t, x, size, palm):
        # A fast wave blurs, and about one frame in three then fails the open-palm
        # check (2026-12-01). Resetting on each of those lost the wave, so only a
        # palm that stays closed for CLOSED_RESET_S resets; blurred frames still
        # give a usable position.
        if not palm:
            if self.closed_since is None:
                self.closed_since = t
            if t - self.closed_since >= CLOSED_RESET_S:
                self.reset()
                return False
        else:
            self.closed_since = None
        self.sizes.append(size)
        size = max(sorted(self.sizes)[len(self.sizes) // 2], MIN_HAND_SIZE)
        if self.last_x is None:
            self.extreme = self.last_x = x
            return False
        # no smoothing: at ~8 camera fps a quick wave (0.4 s per swing) gets only
        # ~3 samples per swing, and smoothing shrank it below WAVE_MIN_SWING
        # (2026-12-01). The minimum swing alone keeps jitter out.
        step = x - self.last_x
        self.last_x = x
        if step == 0:
            return False
        moving = 1 if step > 0 else -1
        if self.direction == 0:
            self.direction = moving
        elif moving != self.direction:
            swing = abs(x - step - self.extreme)  # distance covered by the finished swing
            if swing >= max(self.amplitude * size, self.min_swing):
                self.turns.append(t)
            self.extreme = x - step
            self.direction = moving
        while self.turns and t - self.turns[0] > self.window:
            self.turns.popleft()
        if len(self.turns) >= self.changes and t >= self.quiet_until:
            self.reset()
            self.quiet_until = t + self.cooldown
            return True
        return False


class HandSlots:
    """Keeps one WaveDetector per hand across frames.

    MediaPipe's hand list flickers (a resting hand drops in and out), so hands
    are matched to the slot whose last position is nearest, and a slot is only
    cleared after its hand has been missing for `lost_after` seconds. Resetting
    on every flicker lost a real wave on 2026-12-01.
    """

    def __init__(self, n=2, match=0.15, lost_after=0.5):
        self.waves = [WaveDetector() for _ in range(n)]
        self.pos = [None] * n
        self.seen_at = [None] * n
        self.match, self.lost_after = match, lost_after

    def update(self, t, hands):
        """hands: list of (x, size, palm). Returns True if any hand completed a wave."""
        fired, used = False, set()
        for x, size, palm in hands:
            free = [i for i in range(len(self.waves)) if i not in used]
            near = [i for i in free if self.pos[i] is not None and abs(self.pos[i] - x) <= self.match]
            empty = [i for i in free if self.pos[i] is None]
            pool = near or empty
            if not pool:
                continue
            i = min(pool, key=lambda k: abs(self.pos[k] - x) if self.pos[k] is not None else 0)
            used.add(i)
            self.pos[i], self.seen_at[i] = x, t
            fired |= self.waves[i].update(t, x, size, palm)
        for i in range(len(self.waves)):
            if i not in used and self.seen_at[i] is not None and t - self.seen_at[i] > self.lost_after:
                self.waves[i].reset()
                self.pos[i] = self.seen_at[i] = None
        return fired

    def reset(self):
        for i, w in enumerate(self.waves):
            w.reset()
            self.pos[i] = self.seen_at[i] = None


class Camera:
    """Webcam + YOLO person boxes + MediaPipe hand landmarks."""

    def __init__(self, index=0, width=640, height=480):
        import cv2
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        from ultralytics import YOLO
        self.cv2, self.mp = cv2, mp
        self.cap = cv2.VideoCapture(index)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # frames are read slower than 30 fps; keep them fresh
        if not self.cap.isOpened():
            raise RuntimeError("webcam not found")
        self.yolo = YOLO(str(MODELS / "yolo26n_ncnn_model"), task="detect")
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(MODELS / "hand_landmarker.task")),
            # two hands: with one, the tracker latched onto a still hand at the
            # frame edge and never saw the waving one (measured 2026-12-01)
            running_mode=vision.RunningMode.VIDEO, num_hands=2,
            min_hand_detection_confidence=0.5, min_tracking_confidence=0.5)
        self.hands = vision.HandLandmarker.create_from_options(options)
        self.t0 = time.monotonic()

    def read(self):
        ok, frame = self.cap.read()
        if not ok:
            raise RuntimeError("could not read from the webcam")
        return frame

    def people(self, frame, conf=0.4):
        r = self.yolo.predict(frame, imgsz=320, conf=conf, classes=[0], verbose=False)[0]
        h, w = frame.shape[:2]
        boxes = r.boxes.xyxy.tolist()
        self.last_centres = [round((x1 + x2) / 2 / w, 2) for x1, _, x2, _ in boxes]  # for calibration logs
        self.last_boxes = boxes   # pixel xyxy, for the debug view
        # vertical middle of the tallest person, as a fraction of the frame: a hand
        # must be above it to count as raised
        tallest = max(boxes, key=lambda b: b[3] - b[1], default=None)
        self.body_mid_y = (tallest[1] + tallest[3]) / 2 / h if tallest else None
        return [float(y2 - y1) / h for _, y1, _, y2 in boxes]

    def hands_in(self, frame):
        """Landmarks of up to two hands, left to right in the image."""
        rgb = self.cv2.cvtColor(frame, self.cv2.COLOR_BGR2RGB)
        image = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
        result = self.hands.detect_for_video(image, int((time.monotonic() - self.t0) * 1000))
        return sorted(result.hand_landmarks or [], key=lambda lm: lm[9].x)

    def snapshot(self, frame, hands, path):
        """Calibration only: save the frame with hand points drawn, to see what is tracked."""
        out = frame.copy()
        h, w = out.shape[:2]
        for i, lm in enumerate(hands):
            colour = ((0, 255, 0), (0, 0, 255))[i % 2]
            for p in lm:
                self.cv2.circle(out, (int(p.x * w), int(p.y * h)), 3, colour, -1)
        self.cv2.imwrite(str(path), out)

    def close(self):
        self.cap.release()
        self.hands.close()


class Perception:
    """Runs the camera loop; calls on_event('arrived' | 'wave' | 'left')."""

    def __init__(self, camera, on_event, yolo_period=0.5, log=None):
        self.camera, self.on_event = camera, on_event
        self.yolo_period = yolo_period
        self.presence = Presence()
        self.slots = HandSlots()
        self.log = log
        self.watch_hands = False  # the controller turns this on during the invitation
        self.snapshots = []       # calibration: times (s) at which to save a frame
        self.snapshot_dir = None
        self.started = time.monotonic()

    def step(self, now, last_yolo):
        frame = self.camera.read()
        self.last_frame, self.last_hands = frame, []
        if now - last_yolo >= self.yolo_period:
            last_yolo = now
            fracs = self.camera.people(frame)
            event = self.presence.update(now, fracs)
            if self.log:
                centres = getattr(self.camera, "last_centres", [])
                self.log(f"people {[round(f, 2) for f in fracs]} centre_x={centres} present={self.presence.present}")
            if event:
                self.on_event(event)
        if self.presence.present and self.watch_hands:
            seen = self.camera.hands_in(frame)
            self.last_hands = seen
            if self.snapshots and now - self.started >= self.snapshots[0]:
                self.camera.snapshot(frame, seen, self.snapshot_dir / f"snap_{self.snapshots.pop(0):04.1f}.jpg")
            mid = getattr(self.camera, "body_mid_y", None)
            hands = []
            for i, lm in enumerate(seen):
                if clipped(lm):
                    if self.log:
                        self.log(f"hand{i} clipped at the frame edge x={lm[9].x:.2f}")
                    continue
                palm = open_palm(lm)
                raised = mid is None or lm[0].y < mid  # wrist above the middle of the body
                if self.log:
                    self.log(f"hand{i} x={lm[9].x:.2f} y={lm[0].y:.2f} size={hand_size(lm):.3f} "
                             f"open={palm} raised={raised}")
                if raised:
                    hands.append((lm[9].x, hand_size(lm), palm))
            if self.slots.update(now, hands):
                self.on_event("wave")
        elif not self.presence.present:
            self.slots.reset()
        return last_yolo

    def frame_period(self):
        """Seconds per camera frame. Reading flat out ran at 28 fps and, with speech,
        throttled the Pi at 85 C within 80 s (2026-12-01), so only the wave watch
        gets a fast rate; ~10 hand frames a second caught Pablo's 0.4 s wave."""
        return 1 / 12 if (self.presence.present and self.watch_hands) else 1 / 4

    def run(self, stop):
        last_yolo = 0.0
        while not stop():
            start = time.monotonic()
            last_yolo = self.step(start, last_yolo)
            time.sleep(max(0.0, self.frame_period() - (time.monotonic() - start)))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--snapshots", default="", metavar="T1,T2",
                        help="calibration: save frames with hand points at these times (s) to --snapshot-dir")
    parser.add_argument("--snapshot-dir", default="/tmp/porchlight-snaps")
    args = parser.parse_args()
    camera = Camera()
    start = time.monotonic()
    log = (lambda m: print(f"{time.monotonic() - start:6.1f}s  {m}", flush=True)) if args.calibrate else None
    p = Perception(camera, on_event=lambda e: print(f"{time.monotonic() - start:6.1f}s  EVENT {e}", flush=True),
                   log=log)
    p.watch_hands = True
    p.started = start
    if args.snapshots:
        p.snapshots = sorted(float(s) for s in args.snapshots.split(","))
        p.snapshot_dir = Path(args.snapshot_dir)
        p.snapshot_dir.mkdir(parents=True, exist_ok=True)
    frames = 0
    try:
        last = 0.0
        while time.monotonic() - start < args.seconds:
            t = time.monotonic()
            last = p.step(t, last)
            frames += 1
            time.sleep(max(0.0, p.frame_period() - (time.monotonic() - t)))
    except KeyboardInterrupt:
        pass
    finally:
        camera.close()
        took = time.monotonic() - start
        print(f"{frames} frames in {took:.1f} s = {frames / took:.1f} fps")


if __name__ == "__main__":
    main()
