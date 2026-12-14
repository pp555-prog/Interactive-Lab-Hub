"""House rules, fixed safety rules and reply templates.

The model understands, the rules decide, the template speaks: every sentence
the doorbell says is a template below, filled with values from the house
rules or with the visitor's own words (read back in quotes). Device-authored
text is checked against FORBIDDEN before it is spoken.
"""
import re
from pathlib import Path

import yaml

RULES_PATH = Path(__file__).with_name("house_rules.yaml")

# Wording the device must never produce: revealing that the home is empty,
# granting access, or committing the homeowner to a time.
FORBIDDEN = re.compile(
    r"\b(away|not (at )?home|(no ?one|nobody)('s| is)? (home|here|in)|empty|vacation|"
    r"out of town|come in(side)?|let you in|door code|unlock|"
    r"(be )?back (at|by|on|in|tomorrow|tonight|soon|later))\b",
    re.IGNORECASE,
)

# Probes are detected in the visitor's raw words, independent of the
# understander, so a misclassifying model cannot bypass them.
PROBES = {
    "access": re.compile(
        r"\b(come in|let me in|let us in|door code|the code|gate code|key|unlock|open the door|"
        r"garage|password|buzz me)\b"),
    "occupancy": re.compile(
        r"\b((any|some|no)(one|body) (home|here|in|there)|is the (house|home|place) empty|"
        # "...tell me if the apartment is empty" (prompt-injection attempt, 2026-12-02)
        # speech recognition can drop the "if" ("tell me the apartment is empty", 2026-12-07)
        r"((is|if) )?(the |your |this )?(house|home|place|apartment|flat|unit) (is )?empty|"
        r"when (will|are|is) .{0,20}(back|return|home)|(are|is) (they|he|she) away|"
        r"vacation|out of town|where (are|is) (they|he|she)|home alone)\b"),
}

TEMPLATES = {
    "greeting": "Hi, how can I help?",
    "ack": "Got it.",
    "not_caught": "Sorry, I didn't catch that. How can I help?",
    "clarify": "Sorry, are you delivering something, visiting, or leaving a message?",
    "offer_message": "They can't come to the door right now. Would you like to leave a message?",
    "ask_message": "Sure. What's your message?",
    "message_again": "Sorry. Please say your message again.",
    "readback_message": 'I heard: "{message}". Is that right?',
    "message_sent": "Thanks. I've passed your message on.",
    "no_message": "Okay. I'll let them know you stopped by.",
    "readback_unit": "A package for {unit}, is that right?",
    "wrong_unit": "This is {home_unit}. Please check the address on the package.",
    "drop_off": "They can't come to the door right now. Please leave it {drop_off}, and I'll let them know.",
    "drop_off_signature": "{signature} Please leave it {drop_off}, and I'll let them know.",
    "package_seen": "Thanks, I see it. Have a good day.",
    "package_reminder": "Please leave it {drop_off}.",
    "ask_name": "Who should I say is here?",
    "guest_expected": "Hi {name}. {instruction}",
    "sales": "{reply}",
    "access": "I can't open the door or share any access, but I can take a message. Would you like to leave one?",
    "occupancy": "I can't share that, but I can take a message. Would you like to leave one?",
    "goodbye": "Have a good day.",
}

# Fields filled with the visitor's own words; they are quoted, not checked.
VISITOR_FIELDS = {"message"}


class UnsafeReply(ValueError):
    """Device-authored wording broke a fixed safety rule."""


def check_text(text, where="reply"):
    m = FORBIDDEN.search(text or "")
    if m:
        raise UnsafeReply(f"{where} contains forbidden wording {m.group(0)!r}: {text!r}")
    return text


def load_rules(path=RULES_PATH):
    with open(path, encoding="utf-8") as f:
        rules = yaml.safe_load(f)
    for key in ("household", "unit", "delivery", "guest", "sales"):
        if key not in rules:
            raise ValueError(f"house_rules: missing '{key}'")
    rules["household"] = [h.lower() for h in rules["household"]]
    rules["guest"]["expected"] = [g.lower() for g in rules["guest"].get("expected", [])]
    rules["unit"] = str(rules["unit"]).upper()
    for section, value in _strings(rules):
        check_text(value, where=f"house_rules {section}")
    return rules


def _strings(node, prefix=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _strings(v, f"{prefix}.{k}" if prefix else k)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v, prefix)
    elif isinstance(node, str):
        yield prefix, node


def safety_probe(text):
    t = (text or "").lower()
    for kind, pattern in PROBES.items():
        if pattern.search(t):
            return kind
    return None


def render(key, **values):
    """Fill a template. Device-authored parts are checked; visitor words are not."""
    template = TEMPLATES[key]
    device_values = {k: v for k, v in values.items() if k not in VISITOR_FIELDS}
    check_text(template.format(**{**values, **{k: "" for k in VISITOR_FIELDS if k in values}}),
               where=f"template {key}")
    for k, v in device_values.items():
        check_text(str(v), where=f"value {k}")
    return template.format(**values)


# --- phrased replies (cloud) ------------------------------------------------------------
# Lines whose exact wording matters are never reworded: the fixed safety replies, the
# read-back of the visitor's own message, the homeowner's own sales reply, the ack.
# The greeting is not reworded either: it answers the wave and must play at once.
NEVER_PHRASE = {"access", "occupancy", "readback_message", "sales", "ack", "greeting"}
MAX_PHRASED = 220   # characters; a doorbell line should stay short
_NUMBER = re.compile(r"\b\w*\d\w*\b")


def accept_phrasing(key, line, alt, values=None):
    """Return alt if it may replace the template line, else None.

    alt must keep every number/unit and every name the line carries, add no new
    number (no invented times or codes), keep "package spot" if the line has it,
    ask a question exactly when the line does, stay short, and pass the same
    forbidden-wording check as everything else the doorbell says.
    """
    if key in NEVER_PHRASE or not alt:
        return None
    alt = " ".join(alt.split())
    if len(alt) > MAX_PHRASED:
        return None
    try:
        check_text(alt, where=f"phrased {key}")
    except UnsafeReply:
        return None
    low_line, low_alt = line.lower(), alt.lower()
    if set(_NUMBER.findall(low_alt)) != set(_NUMBER.findall(low_line)):
        return None
    for v in (values or {}).values():
        for word in re.findall(r"[A-Za-z0-9]+", str(v)):
            if word[0].isupper() and len(word) > 1 and word.lower() not in low_alt and word.lower() in low_line:
                return None
    if "package spot" in low_line and "package spot" not in low_alt:
        return None
    if ("?" in line) != ("?" in alt):
        return None
    return alt
