"""Porchlight Concierge controller.

    python -m porchlight.main             # the doorbell: camera, voice, light, package spot
    python -m porchlight.main --keyboard  # text-only pilot: Enter = wave, typed text = speech

Flow (hardware mode):
  IDLE        camera checks for a person about 4 times a second
  INVITE      someone stayed near: light and screen say "Wave to talk"; hand tracking on
  CONVERSATION  after a wave (or the fallback button): greet, listen, reply.
                The microphone opens only now. The camera pauses to keep the Pi cool.
  PACKAGE     if the courier was told to leave it: wait for the package spot
  SUMMARY     one line for the homeowner (printed and appended to visits.jsonl)
After a visit the same person is not invited again until they have left;
the button still starts a new conversation.
"""
import argparse
import os
import queue
import threading
import time
from datetime import datetime
from pathlib import Path

from .dialogue import Dialogue
from .policy import load_rules, render
from .summary import payload, summary_line

VISITS_LOG = Path(__file__).resolve().parent.parent / "visits.jsonl"   # on the Pi only; not in git
PACKAGE_WAIT_S = 90     # how long to wait for the package after "leave it on the spot"
THANKS_S = 3


class KeyboardIO:
    def say(self, text):
        print(f"  DOORBELL: {text}")

    def listen(self):
        try:
            return input("  VISITOR > ")
        except EOFError:
            return ""

    def ack(self):
        pass


def keyboard_loop(rules, cloud=False):
    print('Porchlight keyboard mode. Enter = visitor waves, "q" = quit.')
    understand, phraser, _ = cloud_parts(rules, voice=False) if cloud else (None, None, None)
    while True:
        cmd = input("\n[IDLE: Wave to talk] ").strip().lower()
        if cmd == "q":
            return
        visit = Dialogue(rules, KeyboardIO(), understand=understand, phraser=phraser).run()
        if visit.wait_package:
            seen = input('  [WAIT_PACKAGE] "p" = package placed, Enter = courier left > ')
            if seen.strip().lower() == "p":
                visit.package_placed_at = datetime.now()
                print(f"  DOORBELL: {render('package_seen')}")
        print(f"\n  SUMMARY -> {summary_line(visit)}")


def _quietly(fn, *args):
    try:
        fn(*args)
    except Exception:
        pass


def cloud_parts(rules, log=print, voice=True):
    """Claude Haiku understanding + phrasing and the ElevenLabs voice, where keys exist."""
    from .cloud import CloudUnderstander, ElevenLabsTTS, Phraser, load_secrets
    load_secrets()
    understand = phraser = tts = None
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            understand = CloudUnderstander(rules)
            phraser = Phraser(understand.client)
            # the first call took 5.6 s (2026-12-02), over the 4 s timeout: warm up in the background
            threading.Thread(target=lambda: _quietly(understand, "Hi, I have a package."), daemon=True).start()
        except Exception as e:
            log(f"[cloud] Claude unavailable ({e}); keyword understanding and fixed wording")
    if voice and os.environ.get("ELEVENLABS_API_KEY"):
        try:
            tts = ElevenLabsTTS()
        except Exception as e:
            log(f"[cloud] ElevenLabs unavailable ({e}); Piper voice")
    log(f"[cloud] understanding: {'Claude Haiku' if understand else 'keywords'}; "
        f"wording: {'phrased + checked' if phraser else 'templates'}; "
        f"voice: {'ElevenLabs' if tts else 'Piper'}")
    return understand, phraser, tts


class Doorbell:
    def __init__(self, rules, log=print, cloud=True, view=False):
        from .feedback import Feedback
        from .perception import Camera, Perception
        from .voice import Voice, VoiceIO
        self.view = None
        if view:
            from .debugview import DebugView
            self.view = DebugView(self)

            def log(text, _print=log):   # everything logged also appears on the proof video
                _print(text)
                self.view.note(text)
        self.rules, self.log = rules, log
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.feedback = Feedback(log)
        self.feedback.set("STARTING")
        self.understand, self.phraser, tts = cloud_parts(rules, log) if cloud else (None, None, None)
        self.voice = Voice(on_state=self.feedback.set, tts=tts)
        self.io = VoiceIO(self.voice, log)
        self.perception = Perception(Camera(), on_event=lambda e: self.events.put((e, time.monotonic())))
        self.camera_paused = False
        self.spot = self._open_spot()

    def _open_spot(self):
        try:
            from .package_spot import Sensor, SpotRule
            return Sensor(), SpotRule()
        except Exception as e:
            self.log(f"[spot] package spot unavailable ({e}); deliveries are confirmed by voice only")
            return None

    # --- background loops: each turns hardware into events on one queue --------------
    def _camera_loop(self):
        p, last = self.perception, 0.0
        while not self.stop.is_set():
            if self.camera_paused:
                if self.view:   # keep the proof video running, without the vision models
                    try:
                        p.last_frame, p.last_hands = p.camera.read(), []
                    except Exception:
                        pass
                time.sleep(0.25)
                continue
            t = time.monotonic()
            try:
                last = p.step(t, last)
            except Exception as e:
                self.log(f"[camera] {e}")
                time.sleep(1)
            time.sleep(max(0.0, p.frame_period() - (time.monotonic() - t)))

    def _spot_loop(self):
        from .package_spot import READ_PERIOD
        sensor, rule = self.spot
        while not self.stop.is_set():
            try:
                event = rule.update(time.monotonic(), sensor.read())
                if event:
                    self.events.put((event, time.monotonic()))
            except OSError as e:
                self.log(f"[spot] read failed: {e}")
            time.sleep(READ_PERIOD)

    def _button_loop(self):
        was = False
        while not self.stop.is_set():
            now = self.feedback.button_pressed()
            if now and not was:
                self.events.put(("button", time.monotonic()))
            was = now
            time.sleep(0.05)

    def next_event(self, timeout):
        try:
            return self.events.get(timeout=timeout)[0]
        except queue.Empty:
            return None

    def drain(self):
        seen = []
        while True:
            try:
                seen.append(self.events.get_nowait()[0])
            except queue.Empty:
                return seen

    # --- states -----------------------------------------------------------------------
    def run(self):
        loops = [self._camera_loop, self._button_loop] + ([self._spot_loop] if self.spot else [])
        for loop in loops:
            threading.Thread(target=loop, daemon=True).start()
        self.log("Porchlight ready.")
        if self.view:
            self.view.start()
            self.log("[view] live: ssh -L 8090:localhost:8090 pi@pablo98pi.local, then http://localhost:8090")
            if self.view.path:
                self.log(f"[view] recording {self.view.path.name}")
            time.sleep(1.0)
            self.view.sync()
        try:
            while True:
                self.idle()
        except KeyboardInterrupt:
            pass
        finally:
            self.stop.set()
            self.feedback.close()
            if self.view:
                self.view.close()

    def idle(self):
        self.feedback.set("IDLE")
        self.perception.watch_hands = False
        while True:
            e = self.next_event(timeout=5)
            self.feedback.set("IDLE")  # keeps the screen's state fresh
            if e == "arrived":
                return self.invite()
            if e == "button":
                return self.conversation(trigger="button")
            if e == "placed":
                self.log(f"[spot] package placed with no visit at {datetime.now():%H:%M}")

    def invite(self):
        self.log("[state] INVITE")
        self.feedback.set("INVITE")
        self.perception.watch_hands = True
        while True:
            e = self.next_event(timeout=5)
            self.feedback.set("INVITE")
            if e in ("wave", "button"):
                return self.conversation(trigger=e)
            if e == "left":
                self.log("[state] visitor left without waving")
                return

    def conversation(self, trigger):
        self.log(f"[state] CONVERSATION (started by {trigger})")
        self.perception.watch_hands = False
        self.camera_paused = True
        self.drain()
        try:
            visit = Dialogue(self.rules, self.io, understand=getattr(self, "understand", None),
                             phraser=getattr(self, "phraser", None)).run()
        finally:
            self.camera_paused = False
        pending = self.drain()   # e.g. the package was put down during the conversation
        if visit.wait_package:
            self.wait_for_package(visit, already_placed="placed" in pending)
        self.feedback.set("THANKS")
        line = summary_line(visit)
        self.log(f"SUMMARY -> {line}")
        try:
            with VISITS_LOG.open("a", encoding="utf-8") as f:
                f.write(payload(visit) + "\n")   # payload() is already a JSON string
        except OSError as e:
            self.log(f"[summary] could not write {VISITS_LOG}: {e}")
        time.sleep(THANKS_S)
        self.after_visit()

    def wait_for_package(self, visit, already_placed):
        if not self.spot:
            return
        self.log("[state] PACKAGE")
        self.feedback.set("PACKAGE")
        if not already_placed:
            deadline = time.monotonic() + PACKAGE_WAIT_S
            while time.monotonic() < deadline:
                e = self.next_event(timeout=2)
                self.feedback.set("PACKAGE")
                if e == "placed":
                    break
            else:
                self.log("[spot] no package on the spot")
                return
        visit.package_placed_at = datetime.now()
        self.io.say(render("package_seen"))

    def after_visit(self):
        """Do not invite the same person again: wait until they leave (the button still works)."""
        self.feedback.set("IDLE")
        if not self.perception.presence.present:
            return
        while True:
            e = self.next_event(timeout=5)
            self.feedback.set("IDLE")
            if e == "left":
                return
            if e == "button":
                return self.conversation(trigger="button")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--keyboard", action="store_true", help="text-only pilot mode")
    parser.add_argument("--rules", help="path to a house_rules.yaml")
    parser.add_argument("--no-cloud", action="store_true", help="local only: keywords, templates, Piper")
    parser.add_argument("--cloud", action="store_true", help="keyboard mode: use Claude for understanding/phrasing")
    parser.add_argument("--view", action="store_true", help="live camera view + MP4 recording for the proof video")
    parser.add_argument("--minutes", type=float, help="stop by itself after this long (closes the recording cleanly)")
    args = parser.parse_args()
    rules = load_rules(args.rules) if args.rules else load_rules()
    if args.minutes:
        import os as _os
        import signal
        threading.Timer(args.minutes * 60, lambda: _os.kill(_os.getpid(), signal.SIGINT)).start()
    if args.keyboard:
        keyboard_loop(rules, cloud=args.cloud)
    else:
        Doorbell(rules, cloud=not args.no_cloud, view=args.view).run()


if __name__ == "__main__":
    main()
