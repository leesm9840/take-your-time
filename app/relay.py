"""The relay between two people, as a plain state machine: no network, no model, no clock of its own.

caller  - the person whose speech takes time          other - whoever picked up the phone
Two promises, both kept in code:
  1. The other side hears only words that the caller said and then approved (plus the relay's own fixed lines below).
  2. While the caller is putting a sentence together, the other side is never left in silence.
"""
from __future__ import annotations

import re

from app.floor import Floor, clean, plain

WELCOME = ("This is Take Your Time, an automated phone relay. Say what you want to tell them. Pause as long as you need. "
           "I will read it back before anyone hears it. Press pound when you are done, or just stop.")
OPENING = ("Hello. This is an automated relay calling for a person who speaks at their own pace. You will hear their exact words. "
           "Some pauses are long. Please stay on the line.")
HOLDS = ["They are still speaking. Please stay on the line.", "Still here. They are partway through a sentence.",
         "They are taking the time they need. Thank you for waiting.", "The line is still open. Please stay with us."]
THINKING = "They heard you. Their answer is coming. Please stay on the line."      # they have not started yet: say only what is true
HELLO_AGAIN = ("Hello. This is Take Your Time. Tell me what you want to say to them, in as many pieces as you like. "
               "I will read it back before anyone hears it.")
NO_HURRY = "I am here. There is no hurry. Start whenever you are ready."
LATER = "They are in the middle of a sentence. I will pass that on."
CHECK = "Press 1 or say yes to send it. Press 2 to start again. Or just go on."
CHECK_AGAIN = "Send it?"                # from the second sentence on
FIRST_HOLD, NEXT_HOLD, REMIND, GREET_ANYWAY = 2.0, 9.0, 20.0, 2.5
SAY_AGAIN, FIRST_WORDS = 6.0, 40.0        # after a noise cut us off and nothing followed; when nothing at all has been said
YES = {"yes", "yeah", "yep", "yes please", "send it", "send", "correct", "that's right", "ok", "okay"}
NO = {"no", "nope", "start again", "start over", "delete", "wrong"}
BYE = {"goodbye", "bye", "bye bye", "hang up", "end the call"}
# "Hello? Are you there?" is pressure, not information: the relay answers it and the caller never hears it.
HURRY = re.compile(r"^(?:(?:oh|sorry|hey|hello|hi|are you (?:still )?there|is (?:anyone|anybody|someone) there|can you hear me|"
                   r"i have people waiting)[\s,.!?]*)+$", re.I)
PATIENT = re.compile(r"^(?:(?:oh|sure|yes|okay|ok|alright|i'?ll wait|i can wait|no problem|no worries|take your time|i'?m (?:still )?here)[\s,.!?]*)*"
                     r"(?:i'?ll wait|i can wait|no problem|no worries|take your time|i'?m (?:still )?here)[\s,.!?]*$", re.I)


def norm(text: str) -> str:
    return re.sub(r"[^\w' ]", "", clean(text)).lower().strip()


class Relay:
    def __init__(self):
        self.floor = Floor()
        self.state = "compose"              # compose -> confirm -> compose ...
        self.line = "idle"                  # idle -> dialing -> open -> closed
        self.out: list[tuple[str, str]] = []  # (to, text): to is caller, other, dial or end
        self.waiting: list[str] = []        # approved, but nobody has picked up yet
        self.missed: list[str] = []         # said by the other side while the caller held the floor
        self.quiet_since: float | None = None  # when the other side last heard anything
        self.holds = 0
        self.asked: float | None = None
        self.joined: float | None = None    # when they picked up
        self.greeted = False                # have we said who is calling?
        self.they_talk = False              # the other side is in the middle of saying something
        self.our_turn = False               # they have spoken last: now it is the caller who takes time
        self.last_sent = ""
        self.checked = False                # have we explained the keys?
        self.told = HELLO_AGAIN             # the last thing the caller was told
        self.cut: float | None = None       # when a sound from the caller's side stopped our voice
        self.repeats = 0
        self.hello_said = False
        self.began: float | None = None
        self.started = False                # the caller has said or pressed something

    # ---- what happened ----

    def caller_cut_in(self, now: float) -> None:
        """Our voice was stopped. By words, which are on their way, or by a cough or a noise in the room."""
        self.cut = now

    def caller_voice(self, now: float) -> None:
        self.cut = now if self.cut is not None else None    # wait and see whether words come of it
        if self.state == "compose":
            self.floor.voice(now)

    def caller_said(self, text: str, now: float) -> None:
        if self.line == "closed" or not text.strip():
            return
        self.started, self.cut = True, None
        if self.line == "idle" and not self.floor.pieces and self.state == "compose" and HURRY.match(text.strip()):
            self.floor.settle()             # people say hello to a phone that has just been picked up: that is for us
            if not self.hello_said:
                self.hello_said = True
                self._tell(HELLO_AGAIN)
            return
        said = norm(text)
        if self.state == "confirm":
            if said in YES:
                return self._send(now)
            if said in NO or re.match(r"no\b", said):
                return self._again()
            if not said:                    # "y-": the answer is on its way
                self.asked = now
                return
            # Not an answer: they had not finished. Go on with the same sentence, and be more patient from now on.
            self.floor.last_voice = now - self.floor.patience() - 1
            self.state = "compose"
        elif not self.floor.pieces and said in BYE:
            return self._end()
        elif not self.floor.pieces and self.line == "open" and said in ("yes", "no"):
            return self._pass_on(clean(text), now)      # nothing to misread: a plain yes or no goes straight through
        self.floor.heard(text, now, now)

    def caller_key(self, key: str, now: float) -> None:
        if self.line == "closed":
            return
        self.started, self.cut = True, None
        if key == "*":
            self._end()
        elif self.state == "confirm" and key == "1":
            self._send(now)
        elif self.state == "confirm" and key == "2":
            self._again()
        elif key == "#" and self.floor.pieces:
            self.floor.key()

    def other_joined(self, now: float) -> None:
        self.line, self.quiet_since, self.joined = "open", now, now
        self._tell("Someone picked up.")

    def other_voice(self, now: float) -> None:
        """A partial transcript: they are speaking right now, so we do not."""
        self.they_talk, self.quiet_since = True, max(now, self.quiet_since or now)

    def other_said(self, text: str, now: float) -> None:
        text, self.they_talk = plain(text.strip()), False
        if self.line != "open" or not text:
            return
        self.quiet_since = max(now, self.quiet_since)
        if not self.greeted:                # "Cedar Street Clinic, how can I help?"
            if not HURRY.match(text):
                self._tell(f"They say: {text}")
            return self._greet(now)
        busy = bool(self.floor.pieces) or self.floor.mid_word
        if PATIENT.match(text):
            return
        if HURRY.match(text):
            if not busy and not self.our_turn and self.last_sent:       # they missed it: say it again
                return self._to_other(f"They say: {self.last_sent}", now)
            return self._to_other(HOLDS[0] if busy else THINKING, now)
        # A real answer: they have heard us out. After their goodbye nobody owes anybody an answer.
        self.our_turn, self.quiet_since = not re.search(r"\b(?:good)?bye\W*$", text, re.I), now
        if busy:                            # never talk over the caller
            self.missed.append(text)
            return self._to_other(LATER, now)
        self._tell(f"They say: {text}")
        self.holds = 0

    def other_left(self) -> None:
        if self.line in ("open", "dialing"):
            self.line = "closed"
            self.out += [("caller", "The other side has hung up." if self.quiet_since else "Nobody picked up."), ("end", "")]

    def tick(self, now: float) -> None:
        if self.line == "closed":
            return
        self.began = now if self.began is None else self.began
        if self.floor.mid_word and now - self.floor.last_voice >= SAY_AGAIN:
            self.floor.mid_word = False     # a sound that never became words: nobody is speaking now
        if self.cut is not None and now - self.cut >= SAY_AGAIN:
            self.cut = None
            if self.repeats < 3 and self.told != "Sent." and not (self.state == "compose" and self.floor.pieces):
                self.repeats += 1
                self._tell(self.told)
        elif not self.started and now - self.began >= FIRST_WORDS:
            self.started = True             # once, and never again
            self._tell(NO_HURRY)
        if self.state == "compose" and self.floor.done(now):
            said = self.floor.take()
            if said:
                self.state, self.asked = "confirm", now
                self._catch_up()
                self._tell(f"You said: {said}{'' if said[-1] in '.?!' else '.'} {CHECK_AGAIN if self.checked else CHECK}")
                self.checked = True
            else:
                self.floor.settle()
        elif self.state == "confirm" and now - self.asked > REMIND:
            self.asked = now
            self._tell(CHECK)
        if self.line != "open" or (self.they_talk and now - self.quiet_since < 6):
            return
        speaking = bool(self.floor.pieces) or self.floor.mid_word
        if not self.greeted:
            if now - self.joined >= GREET_ANYWAY:
                self._greet(now)
        elif (self.our_turn or speaking) and now - self.quiet_since >= (NEXT_HOLD if self.holds else FIRST_HOLD):
            self._to_other(HOLDS[self.holds % len(HOLDS)] if speaking else THINKING, now)
            self.holds += 1

    # ---- what follows ----

    def _tell(self, text: str) -> None:
        self.told = text
        self.out.append(("caller", text))

    def _to_other(self, text: str, now: float) -> None:
        self.out.append(("other", text))
        self.quiet_since = max(now, self.quiet_since or now) + len(text.split()) * 0.38      # until it has been said

    def _greet(self, now: float) -> None:
        self.greeted = True
        self._to_other(OPENING, now)
        for text in self.waiting:
            self._say(text, now)
        self.waiting = []
        self._tell("I told them who I am and passed on your words.")

    def _say(self, said: str, now: float) -> None:
        self.last_sent, self.our_turn, self.holds = said, False, 0
        self._to_other(f"They say: {said}", now)

    def _catch_up(self) -> None:
        if self.missed:
            self._tell("While you were speaking, they said: " + " ".join(self.missed))
            self.missed = []

    def _send(self, now: float) -> None:
        said = self.floor.take()
        self.floor.settle()
        self.state = "compose"
        self._pass_on(said, now)

    def _pass_on(self, said: str, now: float) -> None:
        if self.line == "open" and self.greeted:
            self._say(said, now)
            self._tell("Sent.")
        else:
            self.waiting.append(said)
            if self.line == "idle":
                self.line = "dialing"
                self.out += [("caller", "Calling them now."), ("dial", "")]
        self._catch_up()

    def _again(self) -> None:
        self.floor.settle()
        self.state = "compose"
        self._tell("Deleted. Nobody heard it. Start again when you like.")

    def _end(self) -> None:
        if self.line == "open":
            self.out.append(("other", "The caller is ending the call now. Thank you for your patience. Goodbye."))
        self.line = "closed"
        self.out += [("caller", "Goodbye."), ("end", "")]
