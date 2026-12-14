"""Proof view: what the doorbell's camera sees and what the doorbell is doing.

Draws on each camera frame: person boxes, hand points, the doorbell's state (in
its light colour), a wall clock to a tenth of a second, the latest events and the
last lines spoken and heard. The annotated view is

  * served live as MJPEG on 127.0.0.1:8090 (reach it from the laptop through
    ssh:  ssh -L 8090:localhost:8090 pi@pablo98pi.local  then open
    http://localhost:8090 ); bound to localhost so others on the Wi-Fi cannot watch;
  * recorded to recordings/porchlight-<time>.avi (MJPEG: readable even after a forced stop, unlike MP4) at a steady 10 fps (on the Pi
    only; recordings are ignored by git).

A short beep plus a white "SYNC" flash at the start marks the same instant in this
recording and in a first-person video, for stitching.
"""
import collections
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RECORDINGS = Path(__file__).resolve().parent.parent / "recordings"
PORT = 8090
FPS = 10
STATE_BGR = {   # matches feedback.LOOK, in OpenCV's BGR order
    "IDLE": (120, 120, 120), "STARTING": (120, 120, 120), "INVITE": (40, 150, 255),
    "LISTENING": (120, 230, 40), "THINKING": (255, 110, 60), "SPEAKING": (255, 120, 200),
    "PACKAGE": (40, 150, 255), "THANKS": (120, 230, 40),
}


class DebugView:
    def __init__(self, doorbell, record=True):
        import cv2
        self.cv2, self.bell = cv2, doorbell
        self.lines = collections.deque(maxlen=6)   # (wall time, text)
        self.sync_until = 0.0
        self.jpeg = None
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.writer = None
        self.path = None
        if record:
            RECORDINGS.mkdir(exist_ok=True)
            self.path = RECORDINGS / f"porchlight-{datetime.now():%Y%m%d-%H%M%S}.avi"

    def note(self, text):
        """Called with every log line the doorbell prints."""
        self.lines.append((datetime.now(), text.strip()))

    def sync(self):
        """Beep and flash together: the same instant in both videos."""
        import numpy as np
        import sounddevice as sd
        v = self.bell.voice
        t = np.arange(int(v.output_rate * 0.25)) / v.output_rate
        beep = (0.5 * np.sin(2 * np.pi * 1000 * t)).astype(np.float32)
        self.sync_until = time.monotonic() + 0.5
        sd.play(beep, samplerate=v.output_rate, device=v.output)
        sd.wait()
        self.note("SYNC beep")

    # --- drawing -------------------------------------------------------------------
    def annotate(self, frame):
        cv2 = self.cv2
        img = frame.copy()
        h, w = img.shape[:2]
        p = self.bell.perception
        for x1, y1, x2, y2 in getattr(p.camera, "last_boxes", []) or []:
            cv2.rectangle(img, (int(x1), int(y1)), (int(x2), int(y2)), (0, 200, 255), 2)
        for i, lm in enumerate(getattr(p, "last_hands", []) or []):
            for pt in lm:
                cv2.circle(img, (int(pt.x * w), int(pt.y * h)), 3, ((0, 255, 0), (255, 0, 255))[i % 2], -1)
        state = self.bell.feedback.state or "STARTING"
        colour = STATE_BGR.get(state, (200, 200, 200))
        cv2.rectangle(img, (0, 0), (w, 34), (0, 0, 0), -1)
        cv2.circle(img, (18, 17), 10, colour, -1)
        cv2.putText(img, state, (36, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, colour, 2)
        clock = datetime.now().strftime("%H:%M:%S.") + f"{datetime.now().microsecond // 100000}"
        cv2.putText(img, clock, (w - 150, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)
        # copy first: the doorbell thread appends lines while this thread draws, and
        # iterating the live deque crashed the render thread (frozen view, 2026-12-07)
        lines = list(self.lines)
        y = h - 8 - 18 * (len(lines) - 1)
        cv2.rectangle(img, (0, y - 18), (w, h), (0, 0, 0), -1)
        for when, text in lines:
            cv2.putText(img, f"{when:%H:%M:%S} {text[:70]}", (6, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                        (230, 230, 230), 1)
            y += 18
        if time.monotonic() < self.sync_until:
            cv2.rectangle(img, (0, 0), (w, h), (255, 255, 255), 18)
            cv2.putText(img, "SYNC", (w // 2 - 70, h // 2), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (255, 255, 255), 5)
        return img

    # --- loops ---------------------------------------------------------------------
    def _render_loop(self):
        """Steady FPS: draw the newest frame and write it, so video time = wall time."""
        cv2 = self.cv2
        next_t = time.monotonic()
        while not self.stop.is_set():
            frame = getattr(self.bell.perception, "last_frame", None)
            if frame is not None:
                try:
                    img = self.annotate(frame)
                except Exception as e:   # one bad frame must never stop the view
                    print(f"[view] frame skipped: {type(e).__name__}: {e}", flush=True)
                    next_t += 1 / FPS
                    time.sleep(max(0.0, next_t - time.monotonic()))
                    continue
                if self.path and self.writer is None:
                    h, w = img.shape[:2]
                    self.writer = cv2.VideoWriter(str(self.path), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (w, h))
                if self.writer is not None:
                    self.writer.write(img)
                ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
                if ok:
                    with self.lock:
                        self.jpeg = buf.tobytes()
            next_t += 1 / FPS
            time.sleep(max(0.0, next_t - time.monotonic()))

    def start(self):
        threading.Thread(target=self._render_loop, daemon=True).start()
        view = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path.split("?")[0] == "/frame.jpg":   # latest frame, polled by the visits page
                    with view.lock:
                        jpeg = view.jpeg
                    if not jpeg:
                        self.send_response(503)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(jpeg)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(jpeg)
                    return
                if self.path.split("?")[0] != "/stream":
                    page = (b"<html><body style='margin:0;background:#000'>"
                            b"<img src='/stream' style='width:100%;height:auto'></body></html>")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(page)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.end_headers()
                try:
                    while not view.stop.is_set():
                        with view.lock:
                            jpeg = view.jpeg
                        if jpeg:
                            self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n")
                        time.sleep(1 / FPS)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.stop.set()
        time.sleep(2 / FPS)
        if self.writer is not None:
            self.writer.release()
        try:
            self.server.shutdown()
        except Exception:
            pass
