"""Who has the floor: decides, in plain code, when a caller who pauses, repeats or blocks has really finished.

A platform timeout ends the turn after a fixed silence (Twilio allows at most five seconds). Here a "final" transcript
is only a piece. The pieces are kept together until the sentence can stand on its own AND the caller has been quiet for
longer than their own pauses usually last. Pressing # always hands over the floor at once.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

BASE, STRETCH, CAP = 2.0, 1.5, 8.0      # seconds: shortest wait, times the caller's longest pause, longest wait after a whole sentence
OPEN_CAP = 20.0                         # longest wait when the sentence is plainly unfinished
FILLERS = {"um", "uh", "uhm", "er", "erm", "ah", "hmm", "mm"}
# Words that cannot end a request. "is" and "for" can end a question, so a question is allowed to.
OPEN_WORDS = set("""a an the my your his her our their this these to of for from with at in on by about into and or but because so if when that
which who i we he she they is are was were am be i'm it's i'd i'll i've can could would will should do does did have has had want need
like mr mrs ms dr doctor number name birth called on's than as""".split())
ASKING = {"who", "what", "where", "when", "which", "how", "what's", "who's", "where's"}
ENDS_A_QUESTION = {"for", "with", "from", "to", "about", "at", "on", "in", "is", "are", "am", "do", "have", "need"}   # "who am I speaking to"
OPEN_PHRASE = re.compile(r"\b(?:my (?:name|number|date of birth|birthday|address|phone number) is|would like|want to|need to|have to|going to|the name of|i'll (?:take|have|need|go with)|i will (?:take|have|need|go with)|(?:can|could|would|will|do|did|if|when) you)$")


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+-?|\S", text.lower().replace("’", "'"))


def unfinished(text: str) -> bool:
    w = [x for x in words(text) if re.match(r"[a-z0-9']", x)]
    if not w:
        return True
    if w[-1].endswith("-") or text.rstrip().endswith((",", "...", "…", "-")) or w[-1] in FILLERS:
        return True
    if text.rstrip().endswith("?") or (len(w) >= 4 and w[0] in ASKING and w[-1] in ENDS_A_QUESTION):
        return False
    if OPEN_PHRASE.search(" ".join(w)) or w[-1] in OPEN_WORDS:
        return True
    return len(w[-1]) == 1 and not w[-1].isdigit() and w[-1] not in 'ai'       # a lone "p" is a word on its way


DAYS = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
KEEP_CAPITAL = re.compile(rf"(?:i\b|i'|{DAYS}|january|february|march|april|may\b|june|july|august|september|october|november|december)", re.I)
ORDINALS = dict(zip("1st 2nd 3rd 4th 5th 6th 7th 8th 9th 10th".split(), "first second third fourth fifth sixth seventh eighth ninth tenth".split()))


def join(pieces: list[str]) -> str:
    """One sentence again: speech-to-text ends every piece with a full stop and starts the next with a capital."""
    out = []
    for i, p in enumerate(pieces):
        if i + 1 < len(pieces):
            p = re.sub(r"(?<!\.)\.$", "", p)
        if i and not KEEP_CAPITAL.match(p):
            p = p[:1].lower() + p[1:]
        out.append(p)
    return " ".join(out)


def plain(text: str) -> str:
    """Speech-to-text writes "to Friday" as "2 Friday" when "to" stands alone, and "the first one" as "the 1st 1". Undo that."""
    text = re.sub(r"\b(?:[1-9]|10)(?:st|nd|rd|th)\b", lambda m: ORDINALS.get(m[0].lower(), m[0]), text)
    text = re.sub(r"\b(first|second|third|last|next|other|which|this|that) 1\b(?![:.]?\d)", r"\1 one", text, flags=re.I)
    text = re.sub(rf"\b2 (?=(?:{DAYS}|the|my|your|a|an|see|speak|talk|move|get|ask|change|cancel|book)\b)", "to ", text, flags=re.I)
    return re.sub(rf"\b4 (?=(?:{DAYS}|the|my|your|a|an)\b)", "for ", text, flags=re.I)


def clean(text: str) -> str:
    """The caller's own words without repeats, stretched sounds and fillers. Never adds or swaps a word."""
    out: list[str] = []
    for tok in plain(text).replace("’", "'").split():
        bare = re.sub(r"[^\w'-]", "", tok).lower()
        if bare.strip("-") in FILLERS or not bare:
            continue
        parts = bare.split("-")
        if len(parts) > 1 and all(parts[-1].startswith(p) for p in parts[:-1]) and parts[-1]:       # p-p-prescription
            tok = tok[len(tok) - len(tok.split("-")[-1]):]
            bare = parts[-1]
        if bare.endswith("-"):                                                                       # pre-
            continue
        tok = re.sub(r"([a-zA-Z])\1{2,}", r"\1", tok)                                                # sssspeak
        out.append(tok)
    norm = [re.sub(r"[^\w']", "", x).lower() for x in out]
    keep: list[int] = []
    i = 0
    while i < len(out):
        for n in (4, 3, 2, 1):          # "I want I want to", "to to to"; digits may truly repeat
            if norm[i:i + n] and len(norm[i:i + n]) == n and norm[i:i + n] == norm[i + n:i + 2 * n] and not (n == 1 and re.fullmatch(r"\d+|oh|zero|one|two|three|four|five|six|seven|eight|nine|very|no|yes|that|had|bye", norm[i])):
                i += n
                break
        else:
            keep.append(i)
            i += 1
    s = " ".join(out[k] for k in keep)
    return s[:1].upper() + s[1:]


@dataclass
class Floor:
    """Feed it what Twilio sends; ask it whether the caller has finished. Times are seconds on any clock."""
    pieces: list[str] = field(default_factory=list)
    last_voice: float | None = None
    longest: float = 0.0            # the caller's longest pause inside a sentence, over the whole call
    released: bool = False
    mid_word: bool = False          # speech has started and its final transcript is not here yet

    def voice(self, now: float) -> None:
        """A partial transcript: they are speaking right now."""
        if self.last_voice is not None and self.pieces:
            self.longest = max(self.longest, now - self.last_voice)
        self.last_voice, self.mid_word = now, True

    def heard(self, text: str, start: float, end: float) -> None:
        if self.last_voice is not None and self.pieces:
            self.longest = max(self.longest, start - self.last_voice)
        if text.strip():
            self.pieces.append(text.strip())
        self.last_voice, self.mid_word = end, False

    def key(self) -> None:
        self.released = True

    @property
    def raw(self) -> str:
        return join(self.pieces)

    def patience(self) -> float:
        if self.mid_word or unfinished(self.raw):
            return OPEN_CAP
        return min(CAP, max(BASE, STRETCH * self.longest))

    def done(self, now: float) -> bool:
        if not self.pieces:
            return False
        return self.released or now - self.last_voice >= self.patience()

    def take(self) -> str:
        """The sentence, to be read back. It stays open: if the caller goes on, heard() simply continues it."""
        self.released = False
        return clean(self.raw)

    def settle(self) -> None:
        """The caller said yes to the sentence. Forget it, but remember their rhythm for the next one."""
        self.pieces, self.last_voice, self.released, self.mid_word = [], None, False, False
