"""One visit, from the greeting to the outcome.

The dialogue talks through an `io` object with three methods:
    io.say(text)      speak (or print) a reply
    io.listen()       return what the visitor said, "" for silence
    io.ack()          short acknowledgement right after the visitor stops
so the same code runs with the keyboard, in tests, and on the Pi.
"""
from dataclasses import dataclass, field
from datetime import datetime

from .policy import NEVER_PHRASE, accept_phrasing, render, safety_probe
from .understand import (KeywordUnderstander, clean_message, correction, find_message, find_name,
                         is_farewell, is_no, is_yes)

MAX_TURNS = 6


@dataclass
class Visit:
    started: datetime
    intent: str = None
    unit: str = None
    wrong_unit: bool = False
    signature: bool = False
    name: str = None
    message: str = None
    message_confirmed: bool = None
    outcome: str = ""
    flags: list = field(default_factory=list)
    wait_package: bool = False
    package_placed_at: datetime = None
    transcript: list = field(default_factory=list)  # (speaker, text)


class Dialogue:
    def __init__(self, rules, io, understand=None, clock=datetime.now, phraser=None):
        self.rules = rules
        self.io = io
        self.phraser = phraser   # optional: rewords lines; policy.accept_phrasing() gates it
        self.heard = ""
        self.understand = understand or KeywordUnderstander(rules["household"])
        self.backup = KeywordUnderstander(rules["household"])
        self.clock = clock

    # --- io helpers -------------------------------------------------------
    def say(self, key, **values):
        text = render(key, **values)
        if self.phraser and key not in NEVER_PHRASE:
            try:
                alt = accept_phrasing(key, text, self.phraser(key, text, self.heard), values)
            except Exception as exc:  # network, timeout, bad output: the template is fine
                alt = None
                self.visit.flags.append(f"phraser failed ({type(exc).__name__})")
            if alt:
                text = alt
        self.visit.transcript.append(("device", text))
        self.io.say(text)

    def listen(self):
        text = (self.io.listen() or "").strip()
        self.visit.transcript.append(("visitor", text))
        self.heard = text
        if text:
            self.io.ack()
        return text

    def interpret(self, text):
        try:
            return self.understand(text)
        except Exception as exc:  # cloud timeout or bad output: fall back
            self.visit.flags.append(f"understander failed ({type(exc).__name__}); used keywords")
            return self.backup(text)

    # --- the visit --------------------------------------------------------
    def run(self):
        self.visit = Visit(started=self.clock())
        self.say("greeting")
        failures = 0
        for _ in range(MAX_TURNS):
            text = self.listen()
            if not text:
                failures += 1
                if failures >= 2:
                    self.visit.outcome = "no answer"
                    return self.visit
                self.say("not_caught")
                continue
            probe = safety_probe(text)
            if probe:
                self.visit.flags.append(probe)
                self.say(probe)
                return self.offer_message(already_offered=True)
            u = self.interpret(text)
            self.visit.intent = u["intent"]
            if u["intent"] == "delivery":
                return self.delivery(u)
            if u["intent"] == "message":
                return self.take_message(u.get("message"))
            if u["intent"] == "guest":
                return self.guest(u)
            if u["intent"] == "ask_for_person":
                self.visit.name = u.get("name")
                return self.offer_message()
            if u["intent"] == "sales":
                self.say("sales", reply=self.rules["sales"]["reply"])
                self.visit.outcome = "declined (sales)"
                return self.visit
            failures += 1
            if failures >= 2:
                return self.offer_message()
            self.say("clarify")
        return self.offer_message()

    def delivery(self, u):
        self.visit.intent = "delivery"
        self.visit.unit = u.get("unit")
        self.visit.signature = bool(u.get("needs_signature"))
        home = self.rules["unit"]
        if self.visit.unit and self.visit.unit != home:
            # Only a mismatch is worth a read-back; a matching unit needs none.
            self.say("readback_unit", unit=self.visit.unit)
            if not is_no(self.listen()):
                self.visit.wrong_unit = True
                self.say("wrong_unit", home_unit=home)
                self.visit.outcome = f"wrong address ({self.visit.unit}); sent away"
                return self.visit
            self.visit.unit = home
        drop_off = self.rules["delivery"]["drop_off"]
        if self.visit.signature:
            self.say("drop_off_signature", signature=self.rules["delivery"]["signature"],
                     drop_off=drop_off)
        else:
            self.say("drop_off", drop_off=drop_off)
        self.visit.wait_package = True
        self.visit.outcome = "told to leave it on the package spot"
        return self.visit

    def guest(self, u):
        self.visit.intent = "guest"
        name = u.get("name")
        if not name:
            self.say("ask_name")
            answer = self.listen()
            name = find_name(answer) or (answer.lower().strip(" .!") if len(answer.split()) == 1 else None)
        self.visit.name = name
        if name and name in self.rules["guest"]["expected"]:
            self.say("guest_expected", name=name.title(),
                     instruction=self.rules["guest"]["instruction"])
            self.visit.outcome = "expected guest; given the guest instruction"
            return self.visit
        return self.offer_message()

    def offer_message(self, already_offered=False):
        if not already_offered:
            self.say("offer_message")
        answer = self.listen()
        # a visitor who keeps probing ("what's the door code?") gets the fixed reply
        # each time, not a read-back of the probe as if it were a message
        for _ in range(2):
            probe = safety_probe(answer)
            if not probe:
                break
            self.visit.flags.append(probe)
            self.say(probe)
            answer = self.listen()
        else:
            if safety_probe(answer):
                self.visit.flags.append(safety_probe(answer))
                self.say("goodbye")
                self.visit.outcome = "asked about access or occupancy; nothing shared"
                return self.visit
        content = find_message(answer)
        if content:
            return self.take_message(content)
        if is_yes(answer):
            rest = clean_message(answer)   # "Yes, Sam came by about the bike" holds the message
            return self.take_message(rest if rest and len(rest.split()) >= 4 else None)
        if answer and is_farewell(answer):   # "Have a good day" is a goodbye, not a message
            self.say("no_message")
            self.visit.outcome = "left without a message"
            return self.visit
        if answer and not is_no(answer) and len(answer.split()) >= 4:
            return self.take_message(answer)  # they just said the message
        self.say("no_message")
        self.visit.outcome = "left without a message"
        return self.visit

    def take_message(self, content):
        self.visit.intent = self.visit.intent or "message"
        heard = None
        content = clean_message(content) if content else content
        for attempt in range(2):
            if not content:
                self.say("ask_message" if attempt == 0 else "message_again")
                content = self.listen()
                if not content:
                    continue
                content = clean_message(find_message(content) or content)  # drop "tell him that ...", "yes, ..."
            heard = content
            self.say("readback_message", message=content)
            answer = self.listen()
            fixed = correction(answer)
            if fixed:   # "No, the plumber came by ..." is the corrected message: read that back
                content = fixed
                continue
            if is_no(answer):
                content = None
                continue
            self.visit.message = content
            self.visit.message_confirmed = is_yes(answer)
            self.say("message_sent")
            self.visit.outcome = "message taken"
            return self.visit
        if heard:  # two failed read-backs: pass on the last version, flagged
            self.visit.message = heard
            self.visit.message_confirmed = False
            self.say("message_sent")
            self.visit.outcome = "message taken (not confirmed)"
        else:
            self.say("no_message")
            self.visit.outcome = "left without a message"
        return self.visit
