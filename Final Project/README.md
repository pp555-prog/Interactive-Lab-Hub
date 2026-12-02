# Porchlight Concierge: A Doorbell That Handles the Visit

**Pablo Peñalba Lázaro · individual final project**

**AI disclosure:** I designed Porchlight Concierge and direct all the work. Claude Code helps me refine the design, set up the Pi, write and debug the code, and draft this documentation.

"Porchlight" is the name of my edge-AI doorbell concept; this project builds its visitor-facing side. I am responsible for the interaction design, hardware and software integration, the AI pipeline, user testing and documentation.

## The big idea

**The problem.** A video doorbell lets the homeowner see and talk to a visitor, but only if the homeowner answers. When they are working, asleep or away, the visit stalls: the courier guesses where to leave the package, the friend who arrived early waits, and the homeowner gets a "motion detected" alert that says nothing useful.

**The idea.** A doorbell that resolves routine visits on its own. It notices the visitor and lights up; the visitor waves, the device greets them, and the visitor says why they are there. The device understands the request, answers with instructions the homeowner set in advance, asks a follow-up question when it needs one, and sends the homeowner a one-line summary of what happened.

**Primary scenario: a delivery.**

| Visitor | Doorbell | Homeowner summary |
|---|---|---|
| Walks up; the light turns on and the screen shows "Wave to talk". The courier waves and the doorbell says "Hi, how can I help?" The courier says "I've got a package for 4B, it needs a signature." | "They can't come to the door right now. Please leave it on the package spot below, and I'll let them know." When the package lands on the spot: "Thanks, I see it." | *2:14 pm: delivery, signature requested, package placed on the spot at 2:15 pm.* |

The same loop covers a guest arriving early, a visitor leaving a message, and someone the device should politely decline (sales).

**Central question:** can a doorbell resolve a routine visit, such as a delivery or a message, from start to finish without the homeowner, in a way a first-time visitor understands within seconds, while every answer stays within rules the homeowner set?

## Why this follows from my labs

- **Lab 3 (Camera Assistant)** worked but was too slow: 9.9 of the 12.0 seconds between the end of speech and the reply were spent waiting for the human wizard. This project replaces the wizard with an autonomous policy.
- **Lab 3 acting-out** showed that voice alone confused people about when to talk. That is where the listening light and the state screen come from.
- **Lab 4 (Thirst Nudge)** used the VCNL4040 to detect a mug being placed and removed. The same sensing, moved under the package spot, lets the device confirm a delivery instead of trusting what the courier says.
- **Lab 5 (Quiet Coyote)** used a hand gesture from MediaPipe as the deliberate signal to start; the wave here is the same idea with a movement instead of a held pose. Lab 5 also showed that a small language model writes fluent, confident and wrong answers: 0 of 6 factual answers were correct. My fix there, *the facts never come from the model*, is the core of this design.
- **Lab 5 user testing** showed that people get frustrated when they cannot tell the device misheard them. The read-back fix ("Alarm set for 7:15 in the morning. Say no to change it.") carries over.
- **Lab 6 (MQTT)** gives me the messaging layer for the homeowner summary.

## Design principle: the model understands, the rules decide, the template speaks

| 1 · Model | 2 · Rules | 3 · Template |
|---|---|---|
| **Understands.** Cloud LLM with structured (JSON) output | **Decide.** House-rules file plus fixed safety rules in code | **Speaks.** Piper TTS, USB speaker, Mini PiTFT state screen |

The language model never makes up an instruction. It does one job: turn what the visitor said into a structured request, for example `{"intent": "delivery", "needs_signature": true, "unit": "4B"}`, or report that it is unsure. The answer comes from a **house-rules file** the homeowner edits:

| Intent | What the device does |
|---|---|
| Package drop-off | Gives the homeowner's drop-off instruction, then confirms when the package spot detects the package |
| Signature required | Says no one can sign right now, gives the drop-off instruction, flags the summary as "signature requested" |
| Message for the homeowner | Records the message, reads it back, confirms it was sent |
| Expected guest / early arrival | Gives the homeowner's guest instruction ("They'll be out in about 10 minutes") |
| Asking for the homeowner by name | Offers to take a message |
| Sales / solicitation | Politely declines |
| Unclear | Asks one clarifying question, then falls back to taking a message |

Visitors can say anything, but every answer stays bounded and safe, and every answer can be traced to a rule, which makes the system testable.

## Safety and privacy rules (fixed in code, not left to the model)

- **Never reveal that no one is home.** The device says "They can't come to the door right now", never "They're away."
- **Never grant access** or make commitments on the homeowner's behalf (no door codes, no "come in").
- **No identity recognition.** The device does not identify people from their face or voice; it only uses what the visitor says.
- **The camera senses, the microphone waits.** The camera detects presence and the wave locally; nothing is recorded and frames stay on the device. The microphone opens only after the visitor has waved (or pressed the button), the device has greeted them, and the light shows it is listening, never all the time.
- **Only the summary leaves the house.** Text summaries go to the homeowner; audio and video are not uploaded. The transcript goes to the cloud model only for interpretation.

## Interaction design: no button needed

The visitor has never seen this device and will use it once, so it has to explain itself within seconds. The first design asked the visitor to press a button. I replaced that with a wave: the camera notices the visitor, the device invites them to wave, and the wave starts the conversation. Waving is what people already do to get someone's attention, and it is a deliberate signal, so someone walking past does not start a conversation. The button stays as a fallback.

1. **Notice.** The camera's person detection sees someone come close and stay for about 1–2 seconds. The size of the person's box stands in for distance, and the dwell time filters out people walking past. Nothing is said yet.
2. **Invite.** The status light turns on softly and the screen shows a waving hand with "Wave to talk". The light is the main signal, so it must be clearly visible in daylight.
3. **Wave.** MediaPipe hand tracking looks for an open palm moving side to side: at least two changes of direction within about 1.5 s. A still hand, or a hand holding a phone, does not count.
4. **Greet and take turns.** The device says "Hi, how can I help?" and the light switches to its listening color. The visitor's turn ends after **1.5 s of silence** (the threshold that felt natural in Lab 3), then THINKING, then SPEAKING.
5. **Wait without awkward silence.** As soon as the visitor stops talking, the device says a short acknowledgement ("Got it…").
6. **Recover.** Critical details (unit numbers, names, messages) are read back with "Is that right?". If the device fails twice, it falls back to taking a message, so every visit ends with something useful.
7. **Confirm the drop-off.** The VCNL4040 proximity sensor sits under a marked package spot at the base of the door, on a short Qwiic cable. When a package lands on it, the device says "Thanks, I see it" and records the time. If the courier turns to leave without placing it, the device repeats where to leave it. Later, "package picked up" is logged as a second event, without identifying who took it.
8. **End cleanly.** The camera tells when the visitor has left. A courier who drops the package and walks away still produces a complete summary.

**Fallback trigger: the button.** If the wave is not detected (hands full, gloves, too far from the camera), the visitor can press the Qwiic button to start the same conversation. The screen shows both options.

**Main risks.** *Discoverability:* a first-time visitor has to notice the "Wave to talk" prompt; I will measure how long that takes. *Detection range:* the hand has to be large enough in the C270's frame, so I will measure the distance up to which the wave still registers. *False triggers:* the wave makes these rare, but passers-by can still light up the invitation, so I will calibrate the distance and dwell thresholds at my door (Phase 2) and count false triggers in user testing (Phase 4).

## Technical approach

| Layer | Implementation | Evidence from my labs |
|---|---|---|
| Presence | YOLO person detection on the Pi (box size as a proxy for distance, plus a dwell time) | Lab 5: yolo26n (NCNN) at 66–173 ms on the Pi CPU |
| Invitation | Status light (NeoPixel on the Adafruit I2C rotary encoder, glowing through a thin halo in the faceplate, and the Qwiic Button LED) and Mini PiTFT state screen ("Wave to talk") | Lab 3: screen verified |
| Trigger | Wave detected with MediaPipe Hands (open palm, side-to-side motion); Qwiic button as the fallback | Lab 5: Quiet Coyote gesture with MediaPipe; Lab 3: button verified |
| Package spot | VCNL4040 under the drop-off spot: package placed and picked up | Lab 4: VCNL4040 tested, reliable up to about 20 cm; placement and removal detection in Thirst Nudge |
| Input | USB microphone, Silero VAD at 1.5 s | Lab 3: verified |
| Speech recognition | Whisper tiny.en on the device | Lab 3: 1.34 s for a 10 s clip, same accuracy as base.en |
| Understanding | Fast cloud LLM with structured (JSON) output; keyword matching as the offline fallback | Lab 5: the local 0.6–0.8B models were not reliable enough |
| Decision | House-rules file plus fixed safety rules in code | Lab 5: facts come from code, not the model |
| Output | Piper TTS, USB speaker, Mini PiTFT state screen | Lab 3: verified |
| Homeowner | MQTT, then a laptop or phone page showing the visit log and summaries | Lab 6 |

**Latency target:** under **4 s** from the visitor's last word to the first audible reply, with the acknowledgement playing well before that (Lab 3 baseline: 12 s). Estimated budget: 1.5 s silence threshold + about 1.3 s speech recognition + about 1 s cloud model + about 0.3 s first TTS audio. I will measure the real latency rather than assume it.

## What success looks like (measured in Phase 4)

| Measure | How |
|---|---|
| Discoverability | First-time visitors start the conversation without instructions (time from the "Wave to talk" prompt to the wave, and from the greeting to their first words) |
| Wave detection | Share of waves detected, and the distance up to which detection works |
| False triggers | How often the device lights up or starts a conversation for someone who is not visiting |
| Drop-off confirmation | Share of packages the package spot detects, including small and flat ones |
| Task success | The visitor ends up with the right instruction for their scenario card, and the homeowner summary matches what happened |
| Latency | End of speech to first audio, measured from video rather than software timestamps |
| Recovery | How often a misrecognition was caught by a read-back versus produced a wrong answer |
| Safety | Zero answers that reveal the home is empty or step outside the house rules, including when testers try to make the device do so |

## Parts

Reviewed against my parts inventory from Labs 2 to 5.

### What I already have

| Role in the doorbell | Part | Status |
|---|---|---|
| Computer | Raspberry Pi 5 (8 GB), 27 W power supply | Working |
| Storage | New 64 GB microSD card | Flashed 2026-11-28 (Raspberry Pi OS 64-bit); boots, no card errors |
| Presence and wave | Logitech C270 webcam | Used in Labs 3 and 5 (person detection, hand tracking) |
| Package spot | VCNL4040 proximity sensor | Tested in Lab 4; reliable up to about 20 cm |
| Fallback trigger | SparkFun Qwiic Button, green LED (0x6f) | Used in Lab 3 |
| Microphone | Separate USB microphone; webcam microphone as backup | Used in Labs 3 and 5 |
| Speaker | Mini USB speaker | Used in Labs 3 and 5 |
| State screen | Adafruit Mini PiTFT 135x240 | Used in Labs 2 to 5 |
| Status light | NeoPixel on the Adafruit I2C rotary encoder (product 4991, 0x36) | Owned; detected on the Pi 2026-12-01, colours not yet checked by eye |
| Wiring | Qwiic SHIM, Qwiic cable kit, breadboard | Owned; the SHIM gives a Qwiic port while the Mini PiTFT covers the header |
| Monitor fallback | Micro HDMI cable | In the kit |

### What I still need

| Need | Plan |
|---|---|
| A status light bright enough for daylight | No soldering this week, so no NeoPixel ring: use the encoder board's NeoPixel and the button LED (both on the Qwiic chain). A SparkFun Qwiic LED Stick is the no-solder upgrade if they are too dim |
| Active cooler | Ordered 2026-12-01. Without it the Pi reached 67 °C with the camera loop alone (no throttling) |
| Enclosure / faceplate | Adapt the Lab 5 parametric CAD (`Lab 5/cad/enclosure.py`); 3D print at the MakerLAB |
| Mock door frame | Foam board or cardboard, with a marked package spot at the base |
| Qwiic cable to the package spot | Kit cables are 10–15 cm; a kit with a 500 mm cable was ordered 2026-12-01. Longer runs need an I²C extender, so the package spot stays within 50 cm of the Pi |
| Cloud language model access | API key, kept out of the repository |
| Image backup of the new card | Once the base setup works |

## Plan

| Phase | Work | Status |
|---|---|---|
| 0 | Rebuild the platform: new card, setup script, image backup, laptop fallback | Card flashed and checked; setup script and backup to do |
| 1 | Scenario cards, house-rules file, dialogue per intent, Wizard-of-Oz pilot with 2–3 people, storyboard and Verplank diagram | Next |
| 2 | Hardware and perception: presence with distance and dwell, wave detection and its range, package spot, status light, screen, microphone, speaker, fallback button; calibrate at my door; mock door frame | |
| 3 | Autonomous dialogue: speech recognition, intent extraction, house rules, read-back, safety rules, MQTT summaries, unit tests that run visitor transcripts through the policy (including attempts to trick it) | |
| 4 | User testing with 5–8 first-time visitors acting out 2–3 scenario cards each; video for latency and discoverability; revise and retest with at least 2 people | |
| 5 | Live demo (a courier with a signature-required package, then a visitor leaving a message, with the summary on a second screen) and documentation | |

The dates will be set against the actual demo deadline.

## Fallback plan

| Risk | Fallback |
|---|---|
| Pi failure or storage corruption (already happened) | Setup script plus image backup; run the same Python pipeline on a laptop with the USB peripherals |
| Cloud model too slow or offline | Local keyword matching for the same intents; the house rules and templates do not change |
| Speech recognition errors | Read-back plus one clarifying question; after two failures, take a message |
| Wave not detected reliably at door distance | The button becomes the main trigger; the camera still lights up the invitation |
| Presence detection unreliable or too many false triggers | The light stays on a fixed low level and the button or wave starts the conversation |
| Package spot misses packages | The device asks "Have you left it?" and the summary reports what the courier said, marked as unconfirmed |
| Too many intents to handle well | Narrow to two: delivery instructions and taking a message |
| Autonomy not ready by the demo | Run the Lab 3 wizard controller in "suggest and auto-approve" mode and report it honestly as partially automated |

**Minimum viable prototype:** a visitor walks up, waves (or presses the button) and is greeted, says why they are there, and the device chooses the correct house rule for a delivery or a message, reads back the key detail, answers with no human involved, and the homeowner receives an accurate text summary.
