"""The demo counterparty: a busy receptionist at a fictional clinic, all lines written, no model.

She hangs up on silence, as busy people do: "Hello?" after 4 seconds, a warning after 4 more, then she is gone.
Once somebody has told her that a person is still speaking, she gives them three times as long.
"""
from __future__ import annotations

import re

HELLO = "Cedar Street Clinic, how can I help?"
DAYS = r"\b(monday|tuesday|wednesday|thursday|friday)\b"
SILENCE = [(4.0, "Hello?"), (4.0, "Is anyone there? I have people waiting."), (4.0, None)]


class Receptionist:
    def __init__(self, now: float):
        self.since, self.step, self.gone, self.day, self.promised = now, 0, False, None, False

    def heard(self, text: str, now: float) -> str:
        t = text.lower()
        self.since, self.step = now, 0
        if "they say:" not in t and re.search(r"stay|waiting|line|relay|partway|middle of a sentence|answer is coming", t):
            if self.promised:
                return ""
            self.promised = True
            return "Oh, okay. I'll wait."
        t = t.split("they say:")[-1]
        day = re.search(DAYS, t)
        if re.search(r"\b(bye|goodbye|that's all|thank)", t) and not day:
            return "You're welcome. Goodbye."
        if day:
            self.day = day[1].capitalize()
            return f"On {self.day} I have ten fifteen or three thirty. Which one?"
        if self.day and re.search(r"ten|10|morning|first|earl", t):
            return f"Done. {self.day} at ten fifteen. Anything else?"
        if self.day and re.search(r"three|3|afternoon|second|late", t):
            return f"Done. {self.day} at three thirty. Anything else?"
        if re.search(r"appointment|move|change|reschedule|book", t):
            return "Sure. Which day do you want?"
        if re.search(r"prescription|refill", t):
            return "It is ready. You can pick it up until six. Anything else?"
        return "I can book or move an appointment, or check a prescription. Which is it?"

    def tick(self, now: float) -> str | None:
        """A line, or None. Sets gone when she hangs up."""
        if self.gone or now - self.since < SILENCE[self.step][0] * (3 if self.promised else 1):
            return None
        line = SILENCE[self.step][1]
        self.since, self.step = now + (len(line.split()) * 0.38 if line else 0), min(self.step + 1, 2)
        self.gone = line is None
        return line
