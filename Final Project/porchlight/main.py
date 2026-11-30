"""Porchlight Concierge controller.

Day 1 has the keyboard mode only: Enter stands in for the wave, typed text for
what the visitor says, and "p" for a package landing on the package spot.

    python -m porchlight.main --keyboard

Hardware modes (camera, microphone, light, package spot) are added from Day 2.
"""
import argparse
from datetime import datetime

from .dialogue import Dialogue
from .policy import load_rules
from .summary import summary_line


class KeyboardIO:
    def say(self, text):
        print(f"  DOORBELL: {text}")

    def listen(self):
        try:
            return input("  VISITOR > ")
        except EOFError:
            return ""

    def ack(self):
        pass  # the spoken "Got it." is added with the voice layer


def keyboard_loop(rules):
    print('Porchlight keyboard mode. Enter = visitor waves, "q" = quit.')
    while True:
        cmd = input("\n[IDLE: Wave to talk] ").strip().lower()
        if cmd == "q":
            return
        visit = Dialogue(rules, KeyboardIO()).run()
        if visit.wait_package:
            seen = input('  [WAIT_PACKAGE] "p" = package placed, Enter = courier left > ')
            if seen.strip().lower() == "p":
                visit.package_placed_at = datetime.now()
                print("  DOORBELL: Thanks, I see it. Have a good day.")
        print(f"\n  SUMMARY -> {summary_line(visit)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--keyboard", action="store_true", help="text-only pilot mode")
    parser.add_argument("--rules", help="path to a house_rules.yaml")
    args = parser.parse_args()
    rules = load_rules(args.rules) if args.rules else load_rules()
    if args.keyboard:
        keyboard_loop(rules)
    else:
        parser.error("only --keyboard is available so far")


if __name__ == "__main__":
    main()
