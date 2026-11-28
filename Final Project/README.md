# Porchlight Concierge: A Doorbell That Handles the Visit

**Pablo Peñalba Lázaro · individual final project**

**AI disclosure:** I designed Porchlight Concierge and direct all the work. Claude Code helps me refine the proposal, set up the Pi, write and debug the code, and draft this documentation.

A video doorbell only helps when the homeowner answers. Porchlight Concierge resolves routine visits on its own: the visitor presses the button and says why they are there, the device understands the request, answers with instructions the homeowner set in advance, asks a follow-up question when it needs one, and sends the homeowner a one-line summary.

**Central question:** can a doorbell resolve a routine visit, such as a delivery or a message, from start to finish without the homeowner, in a way a first-time visitor understands within seconds, while every answer stays within rules the homeowner set?

**Design principle:** the model understands, the rules decide, the template speaks. The language model only turns what the visitor said into a structured request; every answer comes from a house-rules file and fixed safety rules in code.

Full proposal: [proposal.pdf](proposal.pdf)

## Parts

Reviewed against my parts inventory from Labs 2 to 5.

### What I already have

| Role in the doorbell | Part | Status |
|---|---|---|
| Computer | Raspberry Pi 5 (8 GB), 27 W power supply | Working |
| Storage | New 64 GB microSD card | Flashed 2026-11-28 (Raspberry Pi OS 64-bit); boots, no card errors |
| Presence (approach) | Logitech C270 webcam | Used in Labs 3 and 5 (YOLO person detection) |
| Presence (at the button) | VCNL4040 proximity sensor | Tested in Lab 4; reliable up to about 20 cm, so it suits "someone is standing at the button", not detecting an approach |
| Button and listening light | SparkFun Qwiic Button, green LED (0x6f) | Used in Lab 3 |
| Second button (optional) | SparkFun Qwiic Button, red LED | Owned, untested; needs a different I2C address |
| Microphone | Separate USB microphone; webcam microphone as backup | Used in Labs 3 and 5 |
| Speaker | Mini USB speaker | Used in Labs 3 and 5 |
| State screen | Adafruit Mini PiTFT 135x240 | Used in Labs 2 to 5 |
| Status light options | NeoPixel built into the rotary encoder; Qwiic OLED 128x32 | Owned, untested |
| Wiring | Qwiic SHIM, Qwiic cable kit, breadboard | Owned; the SHIM gives a Qwiic port while the Mini PiTFT covers the header |
| Monitor fallback | Micro HDMI cable | In the kit |

### What I still need

| Need | Plan |
|---|---|
| Active cooler | It was in the "on hold" part of the kit; confirm whether I have it |
| A status light bright enough for daylight | Test the button LED and the encoder's NeoPixel first; buy a small NeoPixel ring only if both are too dim |
| Enclosure / faceplate | Adapt the Lab 5 parametric CAD (`Lab 5/cad/enclosure.py`); 3D print at the MakerLAB |
| Mock door frame | Foam board or cardboard |
| Cloud language model access | API key, kept out of the repository |
| Image backup of the new card | Once the base setup works |

## Plan

| Phase | Work | Status |
|---|---|---|
| 0 | Rebuild the platform: new card, setup script, image backup, laptop fallback | Card flashed and checked; setup script and backup to do |
| 1 | Scenario cards, house-rules file, dialogue per intent, Wizard-of-Oz pilot, storyboard and Verplank diagram | Next |
| 2 | Hardware and perception: button, LED, screen, microphone, speaker, camera; approach-and-dwell trigger; mock door frame | |
| 3 | Autonomous dialogue: speech recognition, intent extraction, house rules, read-back, safety rules, MQTT summaries, unit tests | |
| 4 | User testing with 5 to 8 first-time visitors; "device speaks first" vs "visitor presses the button" | |
| 5 | Live demo and documentation | |

The proposal's week dates assumed earlier progress; the dates will be adjusted to the actual demo deadline.
