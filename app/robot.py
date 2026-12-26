"""A robot caller for rehearsals: written blocks and repeats, spoken by a synthetic voice. It does not stand for a person who stutters;
it lets the whole phone path be tested end to end without asking anybody to stutter for a test."""
from xml.sax.saxutils import escape

VOICE = "Google.en-US-Chirp3-HD-Puck"
# seconds of silence, then words; digits are pressed
SCRIPT = [(17, "I'd like to"), (7, "move my"), (6, "my appointment."), (19, "#1"),       # hears it read back, sends it
          (34, "to"), (8, "Friday."), (14, "Yes."),
          (20, "I'll take"), (9, "the first one."), (14, "Yes."),
          (20, "Thank you."), (13, "Yes."), (20, "")]


def twiml() -> str:
    out = []
    for gap, words in SCRIPT:
        out.append(f'<Pause length="{gap}"/>')
        if words.startswith("#"):
            out.append(f'<Play digits="{words[1:]}"/>')
        elif words:
            out.append(f'<Say voice="{VOICE}">{escape(words)}</Say>')
    return f"<Response>{''.join(out)}</Response>"
