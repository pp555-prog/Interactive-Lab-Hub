"""Homeowner view: each visit's summary, live, as it arrives over MQTT.

    python -m porchlight.viewer            # on the Pi; or `python -m porchlight.main --viewer`

The doorbell publishes every visit summary to the local Mosquitto broker
(localhost:1883, topic porchlight/visits). This page subscribes and shows the
visits newest first, updating by itself (Server-Sent Events). It is bound to
127.0.0.1:8091 because summaries can hold visitors' messages: open it from the
laptop through ssh,
    ssh -L 8091:localhost:8091 pi@pablo98pi.local     then  http://localhost:8091
Past visits are loaded from visits.jsonl when it starts.
"""
import json
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .summary import BROKER, TOPIC

VISITS_LOG = Path(__file__).resolve().parent.parent / "visits.jsonl"
PORT = 8091

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Porchlight visits</title>
<style>
:root { --bg:#f6f4ef; --card:#fff; --ink:#1f2328; --muted:#6b6f76; --line:#e4e0d6; --accent:#c27a1a; }
@media (prefers-color-scheme: dark) { :root { --bg:#15171a; --card:#1f2226; --ink:#eceae4; --muted:#9a9ea6; --line:#2e3238; --accent:#f0a740; } }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:16px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; }
header { padding:20px 24px 8px; display:flex; align-items:baseline; gap:12px; flex-wrap:wrap; }
h1 { margin:0; font-size:26px; letter-spacing:.2px; }
#status { color:var(--muted); font-size:14px; }
.wrap { display:grid; grid-template-columns:minmax(0,3fr) minmax(0,2fr); gap:16px; padding:8px 24px 32px; align-items:start; }
@media (max-width:800px) { .wrap { grid-template-columns:1fr; } }
#cam { width:100%; border-radius:12px; background:#000; aspect-ratio:4/3; object-fit:contain; display:block; }
.camlabel { color:var(--muted); font-size:13px; margin:6px 2px 0; }
main { display:grid; gap:12px; align-content:start; }
.card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:14px 16px; }
.card.new { animation:flash 2s ease-out; }
@keyframes flash { from { box-shadow:0 0 0 3px var(--accent); } to { box-shadow:0 0 0 0 transparent; } }
.top { display:flex; gap:10px; align-items:center; flex-wrap:wrap; }
.time { font-weight:600; font-variant-numeric:tabular-nums; }
.badge { font-size:13px; padding:2px 8px; border-radius:999px; background:var(--line); }
.summary { margin:6px 0 0; }
.msg { margin:8px 0 0; padding:8px 10px; border-left:3px solid var(--accent); background:var(--bg); border-radius:4px; }
.empty { color:var(--muted); }
</style></head><body>
<header><h1>Porchlight visits</h1><span id="status">connecting...</span></header>
<div class="wrap">
<div><img id="cam" alt="Doorbell camera"><p class="camlabel">Doorbell camera (live)</p></div>
<main id="list"><p class="empty" id="empty">No visits yet.</p></main>
</div>
<script>
// live camera from the doorbell's camera view (port 8090, same tunnel). It fetches
// the latest frame about 8 times a second instead of holding an MJPEG stream open,
// which froze in Edge (2026-12-07); it keeps retrying while the doorbell restarts.
const cam = document.getElementById("cam");
function camNext() {
  const next = new Image();
  next.onload = () => { cam.src = next.src; setTimeout(camNext, 120); };
  next.onerror = () => setTimeout(camNext, 1000);
  next.src = "http://" + location.hostname + ":8090/frame.jpg?t=" + Date.now();
}
function camStart() {}   // kept for the reconnect hook below; polling never stops
camNext();
const LABEL = {delivery:"Delivery", message:"Message", guest:"Guest", ask_for_person:"Asked for you", sales:"Sales"};
const list = document.getElementById("list");
function card(v, fresh) {
  document.getElementById("empty")?.remove();
  const c = document.createElement("section"); c.className = "card" + (fresh ? " new" : "");
  const top = document.createElement("div"); top.className = "top";
  const t = document.createElement("span"); t.className = "time";
  t.textContent = v.time ? new Date(v.time).toLocaleString([], {weekday:"short", hour:"numeric", minute:"2-digit"}) : "";
  const b = document.createElement("span"); b.className = "badge"; b.textContent = LABEL[v.intent] || "Visitor";
  top.append(t, b);
  const s = document.createElement("p"); s.className = "summary"; s.textContent = v.summary || "";
  c.append(top, s);
  if (v.message) { const m = document.createElement("p"); m.className = "msg"; m.textContent = "\\u201c" + v.message + "\\u201d"; c.append(m); }
  list.prepend(c);
}
fetch("/visits").then(r => r.json()).then(vs => vs.forEach(v => card(v, false)));
const es = new EventSource("/events");
// the page reconnects when the doorbell restarts; a stopped MJPEG stream just
// freezes on its last frame (no error), so restart the camera too
let opened = false;
es.onopen = () => { document.getElementById("status").textContent = "live"; if (opened) camStart(); opened = true; };
es.onerror = () => document.getElementById("status").textContent = "reconnecting...";
es.onmessage = e => card(JSON.parse(e.data), true);
</script></body></html>"""


class Viewer:
    def __init__(self, log=print):
        self.log = log
        self.visits = []
        self.clients = []          # one queue per open page
        self.lock = threading.Lock()
        try:
            for line in VISITS_LOG.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self.visits.append(json.loads(line))
        except (FileNotFoundError, ValueError):
            pass

    def add(self, visit):
        with self.lock:
            self.visits.append(visit)
            for q in self.clients:
                q.put(visit)

    def _subscribe(self):
        import paho.mqtt.client as mqtt

        def on_connect(client, userdata, flags, reason_code, properties):
            client.subscribe(TOPIC, qos=1)
            self.log(f"[viewer] subscribed to {TOPIC}")

        def on_message(client, userdata, msg):
            try:
                self.add(json.loads(msg.payload.decode("utf-8")))
            except ValueError:
                pass

        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="porchlight-viewer")
        client.on_connect, client.on_message = on_connect, on_message
        client.connect_async(*BROKER)
        client.loop_start()   # reconnects by itself if the broker restarts
        return client

    def start(self):
        self.mqtt = self._subscribe()
        view = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, body, kind):
                data = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/visits":
                    with view.lock:
                        return self._send(json.dumps(view.visits), "application/json")
                if self.path != "/events":
                    return self._send(PAGE, "text/html; charset=utf-8")
                q = queue.Queue()
                with view.lock:
                    view.clients.append(q)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                try:
                    while True:
                        try:
                            v = q.get(timeout=15)
                            self.wfile.write(f"data: {json.dumps(v)}\n\n".encode("utf-8"))
                        except queue.Empty:
                            self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass
                finally:
                    with view.lock:
                        view.clients.remove(q)

        self.server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.log(f"[viewer] http://localhost:{PORT} (from the laptop: ssh -L {PORT}:localhost:{PORT} pi@pablo98pi.local)")
        return self


def main():
    import time
    Viewer().start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
