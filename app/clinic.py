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
        self.since, self.step, self.gone, self.day, self.promised, self.quoting, self.leaving = now, 0, False, None, False, False, False

    def heard(self, text: str, now: float) -> str:
        t = re.sub(r"[^a-z0-9' ]", " ", text.lower())
        self.since, self.step = now, 0
        if "they say" in t:
            t, self.quoting = t.split("they say")[-1], True
        elif re.search(r"stay|waiting|on the line|still here|partway|middle of a sentence|answer is|they heard|still speaking|taking the time|time they need|pass that on|still open", t):
            self.quoting = False
            if self.promised or "automated" in t:
                return ""
            self.promised = True
            return "Oh, okay. I'll wait."
        if not self.quoting or not t.strip():       # the relay introducing itself, or "They say" with the rest still to come
            return ""
        day = re.search(DAYS, t)
        if re.search(r"\b(bye|goodbye|that's all|thank)", t) and not day:
            self.leaving = True
            return "You're welcome. Goodbye."
        if day:
            self.day = day[1].capitalize()
            return f"On {self.day} I have ten fifteen or three thirty. Which one?"
        if self.day and re.search(r"\bten|10|morning|first|1st|earl", t):
            return f"Done. {self.day} at ten fifteen. Anything else?"
        if self.day and re.search(r"three|3|afternoon|second|2nd|late", t):
            return f"Done. {self.day} at three thirty. Anything else?"
        if re.search(r"appointment|move|change|reschedule|book", t):
            return "Sure. Which day do you want?"
        if re.search(r"prescription|refill", t):
            return "It is ready. You can pick it up until six. Anything else?"
        return "I can book or move an appointment, or check a prescription. Which is it?"

    def tick(self, now: float) -> str | None:
        """A line, or None. Sets gone when she hangs up."""
        if self.leaving and not self.gone and now - self.since > 2:
            self.gone = True
            return None
        if self.gone or now - self.since < SILENCE[self.step][0] * (3 if self.promised else 1):
            return None
        line = SILENCE[self.step][1]
        self.since, self.step = now + (len(line.split()) * 0.38 if line else 0), min(self.step + 1, 2)
        self.gone = line is None
        return line
