"""What the visitor sees: the status light and the screen state.

The status light is the NeoPixel on the Adafruit I2C rotary encoder board
(product 4991, seesaw firmware, address 0x36; the NeoPixel ring was dropped: no
soldering). The SparkFun Qwiic Button's LED lights while the button is the way
to start. Both are optional: a missing board is logged once and skipped.

The Mini PiTFT belongs to the porchlight-screen service (it also keeps the
speaker volume up). The controller does not open the display; it writes the
state name to STATE_FILE and the service draws it.
"""
import os
import time
from pathlib import Path

STATE_FILE = Path("/dev/shm/porchlight_state")
STATE_FRESH_S = 30   # the screen falls back to IDLE if the controller stops writing

ENCODER_ADDR, ENCODER_PIXEL_PIN = 0x36, 6   # Adafruit 4991 (Lab 4 parts inventory)

# state -> light colour (r, g, b) and button LED brightness (0-255)
LOOK = {
    "STARTING": ((0, 0, 0), 0),
    "IDLE": ((0, 0, 0), 0),
    "INVITE": ((255, 150, 40), 120),   # warm, matches the screen's amber
    "LISTENING": ((40, 230, 120), 0),  # green: the microphone is open
    "THINKING": ((60, 110, 255), 0),
    "SPEAKING": ((200, 120, 255), 0),
    "PACKAGE": ((255, 150, 40), 0),
    "THANKS": ((40, 230, 120), 0),
}


def write_state(state):
    try:
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(state)
        os.replace(tmp, STATE_FILE)
    except OSError:
        pass


def read_state(default="IDLE"):
    """For the screen service: the controller's state, if it is running."""
    try:
        if time.time() - STATE_FILE.stat().st_mtime > STATE_FRESH_S:
            return default
        return STATE_FILE.read_text().strip() or default
    except OSError:
        return default


class Feedback:
    def __init__(self, log=print):
        self.log = log
        self.pixel = self._open_pixel()
        self.button = self._open_button()
        self.state = None

    def _open_pixel(self):
        try:
            import board
            from adafruit_seesaw import neopixel, seesaw
            ss = seesaw.Seesaw(board.I2C(), addr=ENCODER_ADDR)
            product = (ss.get_version() >> 16) & 0xFFFF
            if product != 4991:
                self.log(f"[feedback] device at 0x36 is product {product}, not the 4991 encoder")
                return None
            return neopixel.NeoPixel(ss, ENCODER_PIXEL_PIN, 1)
        except Exception as e:  # missing library or bus error: never stop the doorbell
            self.log(f"[feedback] status light (encoder NeoPixel) unavailable ({e}); continuing without it")
            return None

    def _open_button(self):
        try:
            import qwiic_button
            dev = qwiic_button.QwiicButton()
            if not dev.is_connected():
                self.log("[feedback] Qwiic Button not connected; continuing without it")
                return None
            for _ in range(3):  # Qwiic begin() occasionally NACKs (Lab 4)
                try:
                    if dev.begin() is not False:
                        return dev
                except OSError:
                    pass
                time.sleep(0.1)
        except Exception as e:
            self.log(f"[feedback] Qwiic Button unavailable ({e}); continuing without it")
        return None

    def set(self, state):
        if state == self.state:
            write_state(state)  # refresh the timestamp
            return
        self.state = state
        write_state(state)
        (r, g, b), led = LOOK.get(state, ((0, 0, 0), 0))
        if self.pixel:
            try:
                self.pixel.fill((r, g, b))
            except Exception as e:
                self.log(f"[feedback] status light failed: {e}")
        if self.button:
            try:
                self.button.LED_on(led) if led else self.button.LED_off()
            except Exception as e:
                self.log(f"[feedback] button LED failed: {e}")

    def button_pressed(self):
        if not self.button:
            return False
        try:
            return bool(self.button.is_button_pressed())
        except Exception:
            return False

    def close(self):
        self.set("IDLE")
