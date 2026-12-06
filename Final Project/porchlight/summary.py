"""The one-line summary the homeowner receives, built from the Visit record.

MQTT publishing is added on Day 4; this module only builds the text and the
JSON payload, so it can be tested without a broker.
"""
import json

LABELS = {
    "delivery": "Delivery",
    "message": "Message",
    "guest": "Guest",
    "ask_for_person": "Visitor asking for you",
    "sales": "Sales",
    "unclear": "Visitor",
    None: "Visitor",
}

FLAG_TEXT = {
    "access": "asked to be let in or for a code",
    "occupancy": "asked whether anyone was home",
}


def clock_time(t):
    return f"{t.hour % 12 or 12}:{t.minute:02d} {'am' if t.hour < 12 else 'pm'}"


def summary_line(visit):
    parts = [LABELS.get(visit.intent, "Visitor")]
    if visit.intent == "delivery":
        if visit.unit:
            parts[0] += f" for {visit.unit}"
        if visit.signature:
            parts.append("signature requested")
    if visit.name:
        parts.append(f"says they are {visit.name.title()}")
    detail = ", ".join(parts)
    lines = [f"{clock_time(visit.started)}: {detail}. Outcome: {visit.outcome or 'unfinished'}."]
    if visit.wait_package:
        if visit.package_placed_at:
            lines.append(f"Package placed on the spot at {clock_time(visit.package_placed_at)}.")
        else:
            lines.append("Package spot did not detect a package.")
    if visit.message:
        note = "" if visit.message_confirmed else " (not confirmed by the visitor)"
        lines.append(f'Message: "{visit.message}"{note}.')
    for flag in dict.fromkeys(visit.flags):   # each note once, even if the visitor asked twice
        lines.append(f"Note: visitor {FLAG_TEXT[flag]}." if flag in FLAG_TEXT else f"Note: {flag}.")
    return " ".join(lines)


def payload(visit):
    return json.dumps({
        "time": visit.started.isoformat(timespec="seconds"),
        "intent": visit.intent,
        "summary": summary_line(visit),
        "outcome": visit.outcome,
        "message": visit.message,
        "package_placed_at": visit.package_placed_at.isoformat(timespec="seconds")
        if visit.package_placed_at else None,
        "flags": visit.flags,
    })
