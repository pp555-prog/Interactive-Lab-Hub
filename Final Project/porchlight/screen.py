"""Mini PiTFT state screen (240x135, landscape).

render(state) draws one frame with PIL, so it can be previewed on the laptop:
    py -m porchlight.screen --preview out_dir
On the Pi, with no arguments, it shows the idle screen plus a small status line
(IP and temperature) until the controller takes over the screen.
"""
import argparse
import math
import socket
import subprocess
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from porchlight.feedback import read_state
from porchlight.voice import set_speaker_volume

W, H = 240, 135

# state: (background, accent, title, subtitle)
STATES = {
    "STARTING": ((10, 12, 20), (120, 130, 150), "Porchlight", "starting..."),
    "IDLE": ((8, 10, 16), (255, 190, 90), "Porchlight", ""),
    "INVITE": ((30, 20, 6), (255, 190, 90), "Wave to talk", "or press the button"),
    "LISTENING": ((4, 30, 22), (70, 230, 150), "Listening", "go ahead"),
    "THINKING": ((10, 18, 36), (120, 170, 255), "One moment", ""),
    "SPEAKING": ((26, 14, 34), (220, 150, 255), "Speaking", ""),
    "PACKAGE": ((30, 20, 6), (255, 190, 90), "Package spot", "leave it below"),
    "THANKS": ((4, 30, 22), (70, 230, 150), "Thanks!", ""),
}


def font(size, bold=True):
    names = ["DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", "arialbd.ttf" if bold else "arial.ttf"]
    dirs = ["/usr/share/fonts/truetype/dejavu", "C:/Windows/Fonts", ""]
    for d in dirs:
        for n in names:
            try:
                return ImageFont.truetype(str(Path(d) / n) if d else n, size)
            except OSError:
                pass
    return ImageFont.load_default()


def draw_hand(d, cx, cy, s, color, tilt=0.0):
    """A simple open palm: four fingers and a thumb, tilted for the wave."""
    def rot(x, y):
        c, sn = math.cos(tilt), math.sin(tilt)
        return cx + x * c - y * sn, cy + x * sn + y * c
    palm = [rot(x * s, y * s) for x, y in [(-0.5, -0.1), (0.5, -0.1), (0.45, 0.6), (-0.45, 0.6)]]
    d.polygon(palm, fill=color)
    for i, (fx, length) in enumerate([(-0.38, 0.75), (-0.13, 0.9), (0.12, 0.85), (0.36, 0.65)]):
        x0, y0 = rot(fx * s, -0.05 * s)
        x1, y1 = rot(fx * s, -(0.05 + length) * s)
        d.line([(x0, y0), (x1, y1)], fill=color, width=max(3, int(0.2 * s)))
        d.ellipse([x1 - 0.1 * s, y1 - 0.1 * s, x1 + 0.1 * s, y1 + 0.1 * s], fill=color)
    tx0, ty0 = rot(-0.5 * s, 0.25 * s)
    tx1, ty1 = rot(-0.95 * s, -0.15 * s)
    d.line([(tx0, ty0), (tx1, ty1)], fill=color, width=max(3, int(0.2 * s)))


def render(state, status="", t=0.0):
    bg, accent, title, sub = STATES[state]
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W - 1, 5], fill=accent)  # light bar echoing the light ring
    if state == "INVITE":
        draw_hand(d, 52, 78, 34, accent, tilt=0.35 * math.sin(t * 6))
        d.text((100, 52), title.split()[0], font=font(26), fill=(255, 255, 255))
        d.text((100, 80), " ".join(title.split()[1:]), font=font(26), fill=(255, 255, 255))
        d.text((100, 112), sub, font=font(12, bold=False), fill=accent)
    else:
        d.text((W // 2, 58), title, font=font(30), fill=(255, 255, 255), anchor="mm")
        if sub:
            d.text((W // 2, 92), sub, font=font(15, bold=False), fill=accent, anchor="mm")
        if state in ("THINKING", "LISTENING", "SPEAKING"):
            for i in range(3):
                on = int(t * 3) % 3 == i
                d.ellipse([W // 2 - 22 + i * 18, 108, W // 2 - 14 + i * 18, 116],
                          fill=accent if on else (60, 60, 70))
    if status and state in ("IDLE", "STARTING"):  # never shown to visitors mid-visit
        d.text((4, H - 4), status, font=font(11, bold=False), fill=(130, 130, 140), anchor="ld")
    return img


class Display:
    """Adafruit Mini PiTFT 135x240 over SPI (pins as in Lab 2 and Lab 5)."""

    def __init__(self):
        import board
        import digitalio
        import adafruit_rgb_display.st7789 as st7789
        self.cs = digitalio.DigitalInOut(board.D5)
        self.dc = digitalio.DigitalInOut(board.D25)
        self.spi = board.SPI()
        self.disp = st7789.ST7789(self.spi, cs=self.cs, dc=self.dc, rst=None, baudrate=64000000,
                                  width=135, height=240, x_offset=53, y_offset=40)
        self.backlight = digitalio.DigitalInOut(board.D22)
        self.backlight.switch_to_output(value=True)

    def show(self, img):
        self.disp.image(img, 90)

    def close(self):
        self.show(Image.new("RGB", (W, H)))
        self.backlight.value = False


def status_line():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
    except OSError:
        ip = "no network"
    try:
        temp = subprocess.run(["vcgencmd", "measure_temp"], capture_output=True, text=True,
                              timeout=2).stdout.strip().replace("temp=", "").replace("'C", " C")
    except (OSError, subprocess.SubprocessError):
        temp = ""
    return f"{ip}  {temp}".strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", help="write one PNG per state to this folder and exit")
    parser.add_argument("--state", default="IDLE", choices=STATES)
    args = parser.parse_args()
    if args.preview:
        out = Path(args.preview)
        out.mkdir(parents=True, exist_ok=True)
        for state in STATES:
            render(state, status="10.0.0.12  48.3 C", t=0.1).resize((W * 2, H * 2)).save(out / f"{state}.png")
        print(f"wrote {len(STATES)} previews to {out}")
        return
    display = Display()
    try:
        status, last = status_line(), 0.0
        while True:
            now = time.monotonic()
            if now - last > 10:
                status, last = status_line(), now
                # the screen service starts at boot, so it also keeps the USB speaker
                # at full volume (ALSA resets it to 40% on every power-up, and the
                # speaker may enumerate after this service starts)
                set_speaker_volume()
            # the controller (porchlight.main) writes its state; otherwise show --state
            display.show(render(read_state(args.state), status=status, t=now))
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        display.close()


if __name__ == "__main__":
    main()
