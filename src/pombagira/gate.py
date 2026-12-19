"""Decides which actions must wait for the user's OK.

Every action passes through review(), whatever way it was described. Rules look at
the control or keys themselves, never at what the model says about them.
"""

import re

from . import words
from .apps import normalize

RISKY = words.pattern("risky")      # data/languages/*.json
RISKY_KEYS = {"ctrl+enter": "send", "shift+delete": "delete for good", "delete": "delete", "ctrl+w": "close a tab",
              "ctrl+q": "quit the app", "alt+f4": "close the window", "ctrl+shift+w": "close the window",
              "ctrl+shift+delete": "clear data", "ctrl+d": None, "ctrl+alt+delete": "log out"}
EDITORS = {"TextEditor", "IDE", "WordProcessor", "Office"}


class Gate:
    def __init__(self):
        self.where = None
        self.reset()

    def reset(self):
        """Forgets the keyboard focus, which any click or change of app can move."""
        self.address_bar = False   # True right after Ctrl+L, until Enter
        self.typed = False         # something was typed, so Enter may send it
        self.tabbed = False        # Tab may have focused any button

    @staticmethod
    def risky(label):
        """For what is really under the mouse, whatever the planner called it."""
        return bool(RISKY.search(normalize(label)))

    def review(self, name, arg, app):
        """Returns a question for the user, or None when the action is safe."""
        if name == "file":
            verb, _, path = arg.strip().partition(" ")
            return f"Move {path.strip()} to the trash?" if verb.lower() == "trash" else None
        kinds = set((app or {}).get("categories", []))
        where = (app or {}).get("name", "this window")
        terminal = "TerminalEmulator" in kinds
        if where != self.where or name in ("click", "mouse", "draw", "close"):
            self.where = where
            self.reset()
        if name == "close":
            return f"Close {arg}?"
        if name in ("click", "mouse"):
            if RISKY.search(normalize(arg)):
                return f"{'Click' if name == 'click' else 'Mouse:'} {arg} in {where}?"
            return None
        if name == "type":
            self.typed = True
            if terminal and "\n" in arg:
                return f"Run in the terminal: {arg.strip()[:80]}?"
            return None
        if name == "key":
            combo = "+".join(sorted(arg.lower().replace(" ", "").replace("return", "enter").split("+"),
                                    key=lambda k: (k not in ("ctrl", "shift", "alt", "super"), k)))
            combo = combo.replace("shift+ctrl", "ctrl+shift").replace("alt+ctrl", "ctrl+alt")
            if combo == "ctrl+l" and kinds & {"WebBrowser", "FileManager"}:
                self.address_bar = True
                return None
            if combo == "enter":
                if terminal:
                    return f"Press Enter in {where}?"
                free = self.address_bar or kinds & EDITORS
                # Elsewhere Enter sends messages, submits forms and presses buttons.
                online = kinds & {"Network", "WebBrowser", "Email", "InstantMessaging", "Chat"}
                risky = not free and (self.typed or self.tabbed or online)
                self.reset()
                return f"Press Enter in {where}?" if risky else None
            if combo == "space" and self.tabbed and not kinds & EDITORS:
                return f"Press Space in {where}?"
            if combo == "delete" and kinds & EDITORS:
                return None
            if RISKY_KEYS.get(combo):
                return f"Press {arg} in {where} ({RISKY_KEYS[combo]})?"
            if combo in ("tab", "shift+tab"):
                self.address_bar, self.tabbed = False, True
            elif combo == "esc":
                self.address_bar = False
        return None
