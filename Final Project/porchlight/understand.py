"""Turn what the visitor said into a structured request.

The understander only labels the request; it never writes a reply. Any
backend (keywords now, a cloud model later) must return the same shape:

    {"intent": one of INTENTS,
     "needs_signature": bool,
     "unit": "4B" or None,
     "name": "daniel" or None,      # the visitor's own name
     "asked_for": "pablo" or None,  # who the visitor wants to talk to
     "message": "text" or None}     # message content, if they gave one
"""
import re

INTENTS = ("delivery", "message", "guest", "ask_for_person", "sales", "unclear")

WORD_NUMBERS = {
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
}

DELIVERY = r"\b(package|parcel|deliver(y|ing)?|box|envelope|amazon|ups|fedex|usps|dhl|courier|mail)\b"
SIGNATURE = r"\b(sign|signs|signature|signed)\b"
SALES = (r"\b(selling|sale|solar|subscription|survey|donat(e|ion)|fundrais\w*|pest control|"
         r"internet (service|provider)|special (offer|deal)|free (estimate|quote|inspection)|"
         r"would (you|they) be interested|representing)\b")
MESSAGE = r"\b(message|tell (him|her|them)|let (him|her|them) know|pass (it|that|this) (on|along))\b|\btell \w+ (that|i)\b"
GUEST = (r"\b(expecting me|i'?m early|i am early|a bit early|arrived early|here early|"
         r"we have plans|invited|here to (visit|pick)|here for (dinner|lunch|the)|meet(ing)? (him|her|them|up))\b")
ASK = (r"\b(is \w+ (home|there|in|around|available)|looking for|here to see|"
       r"(talk|speak) (to|with)|can i see)\b")

NAME = r"\b(?:i'?m|i am|my name is|this is|it'?s)\s+([a-z]+)\b"
NOT_NAMES = {"here", "early", "just", "a", "the", "from", "with", "back", "sorry",
             "dropping", "delivering", "looking", "your", "not", "so", "really"}


def _clean(text):
    text = (text or "").lower().replace("’", "'")
    return re.sub(r"[^a-z0-9' ]+", " ", text).strip()


def find_unit(text):
    """Unit like '4B' from 'for 4B', 'apartment four b', 'unit 4 b'."""
    words = _clean(text).split()
    for i, w in enumerate(words[:-1]):
        if w not in ("apartment", "apt", "unit", "number", "suite", "for"):
            continue
        nxt = words[i + 1]
        unit = WORD_NUMBERS.get(nxt, nxt)
        if not re.fullmatch(r"\d+[a-h]?", unit):
            continue
        if unit.isdigit() and i + 2 < len(words) and re.fullmatch(r"[a-h]", words[i + 2]):
            unit += words[i + 2]
        # After "for", only accept a number with a letter ("for 4B"),
        # so "for 2 minutes" or "for four" is not read as a unit.
        if w == "for" and unit.isdigit():
            continue
        return unit.upper()
    return None


def find_name(text):
    m = re.search(NAME, _clean(text))
    if m and m.group(1) not in NOT_NAMES:
        return m.group(1)
    return None


def find_asked_for(text, household=()):
    t = _clean(text)
    for name in household:
        if re.search(rf"\b{re.escape(name)}\b", t):
            return name
    m = re.search(r"\b(?:is|see|for|to|with)\s+([a-z]+)\s+(?:home|there|in|around|available)?", t)
    if m and m.group(1) in household:
        return m.group(1)
    return None


def find_message(text):
    """Message content after 'tell him (that) ...' or 'the message is ...'."""
    t = _clean(text)
    patterns = [
        r"\b(?:tell|let) (?:him|her|them|\w+)(?: know)?(?: that)? (.+)",
        r"\bmessage (?:is|for \w+ is)[: ]+(.+)",
        r"\bmessage[: ]+(?:that )?(.+)",
    ]
    for p in patterns:
        m = re.search(p, t)
        if m:
            content = m.group(1).strip()
            if len(content.split()) >= 2:
                return content
    return None


class KeywordUnderstander:
    """Offline backend: keyword and pattern matching, no model."""

    def __init__(self, household=()):
        self.household = [h.lower() for h in household]

    def __call__(self, text):
        t = _clean(text)
        out = {"intent": "unclear", "needs_signature": False, "unit": find_unit(text),
               "name": find_name(text), "asked_for": find_asked_for(text, self.household),
               "message": None}
        if not t:
            return out
        if re.search(SALES, t):
            out["intent"] = "sales"
        elif re.search(DELIVERY, t):
            out["intent"] = "delivery"
            out["needs_signature"] = bool(re.search(SIGNATURE, t))
        elif re.search(MESSAGE, t):
            out["intent"] = "message"
            out["message"] = find_message(text)
        elif re.search(GUEST, t):
            out["intent"] = "guest"
        elif re.search(ASK, t) or out["asked_for"]:
            out["intent"] = "ask_for_person"
        return out


YES = r"\b(yes|yeah|yep|yup|correct|right|sure|ok|okay|exactly|that's it|it is|affirmative)\b"
NO = r"\b(no|nope|nah|not|wrong|incorrect|negative)\b"


# Seen on 2026-12-02: a visitor said "Have a good day" after the offer to take a
# message, and it was passed on as the message.
FAREWELL = (r"\b(have a (good|nice|great) (day|one|night|evening|weekend)|bye|goodbye|"
            r"never ?mind|that's all|that is all|no thanks|no thank you|all good|i'm good|nothing)\b")
_LEAD = re.compile(r"^\s*(yes|yeah|yep|no|nope|nah|okay|ok|so|um|uh|well)\b[\s,.!-]*", re.I)


def is_farewell(text):
    return bool(re.search(FAREWELL, _clean(text)))


def clean_message(text):
    """Drop leading yes/no/so fillers: "Yes, the plumber came by" -> "the plumber came by"."""
    text = (text or "").strip()
    while True:
        stripped = _LEAD.sub("", text, count=1)
        if stripped == text or not stripped:
            return text.strip(" ,.")
        text = stripped


def correction(text):
    """A read-back answered with "No, <the right message>" (3+ words): the corrected message."""
    t = (text or "").strip()
    if not re.match(r"^\s*(no|nope|nah)\b", t, re.I):
        return None
    rest = clean_message(t)
    return rest if len(rest.split()) >= 3 else None


def is_yes(text):
    t = _clean(text)
    return bool(re.search(YES, t)) and not re.search(r"\b(no|nope|not right|wrong)\b", t)


def is_no(text):
    return bool(re.search(NO, _clean(text))) and not is_yes(text)
