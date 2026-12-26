"""One call on a virtual clock: the same caller, with the same pauses, first alone and then through the relay.
The pauses are written into the script below. This shows the logic; it is not a measurement of people."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.clinic import HELLO, Receptionist
from app.relay import Relay

# (seconds of silence before, words). A list per turn.
TURNS = [[(1, "I'd l-l-like to"), (9, "m- move my"), (7, "my appointment")], [(2, "to to"), (11, "Friday")], [(1, "the"), (13, "f- first one")], [(1, "th- thank you")]]
speak = lambda text: len(text.split()) * 0.4


def alone(say=print):
    now, desk = 0.0, Receptionist(speak(HELLO))
    say(f"{now:5.1f}  clinic: {HELLO}"); now += speak(HELLO)
    for turn in TURNS:
        for gap, text in turn:
            until = now + gap
            while now < until:
                now += 0.25; line = desk.tick(now)
                if line: say(f"{now:5.1f}  clinic: {line}")
                if desk.gone:
                    say(f"{now:5.1f}  [the clinic hangs up]"); return False
            say(f"{now:5.1f}  caller: {text}"); now += speak(text); desk.since, desk.step = now, 0
    return True


def relayed(say=print):
    now, r, desk, turns = 0.0, Relay(), None, [list(t) for t in TURNS]
    to_clinic, to_relay, answers = [], [], 0
    queue, next_at = turns.pop(0), None
    next_at = queue[0][0]
    while now < 400:
        now += 0.25
        if queue and next_at is not None and now >= next_at:
            _, text = queue.pop(0); say(f"{now:5.1f}  caller: {text}"); r.caller_said(text, now + speak(text))
            next_at = now + speak(text) + queue[0][0] if queue else None
        if now >= (r.floor.last_voice or 0): r.tick(now)
        if desk:
            line = desk.tick(now)
            if line: say(f"{now:5.1f}  clinic: {line}"); to_relay.append((now + speak(line), line))
            if desk.gone: say(f"{now:5.1f}  [the clinic hangs up]"); return False
            for at, text in [x for x in to_clinic if x[0] <= now]:
                to_clinic.remove((at, text)); reply = desk.heard(text, now)
                if reply:
                    say(f"{now:5.1f}  clinic: {reply}"); desk.since = now + speak(reply); to_relay.append((now + speak(reply), reply))
            for at, text in [x for x in to_relay if x[0] <= now]:
                to_relay.remove((at, text)); r.other_said(text, now)
        for to, text in r.out:
            if to == "dial": desk = Receptionist(now + speak(HELLO)); r.other_joined(now)
            elif to == "end": return True
            else:
                say(f"{now:5.1f}  relay to {to}: {text}")
                if to == "other": to_clinic.append((now + speak(text), text)); desk.since = now + speak(text)
                elif text.startswith("You said:"): answers += 1; next_at = None; queue = [(0, "y-yes")]; next_at = now + speak(text)
                elif text.startswith("They say:") and turns: queue = turns.pop(0); next_at = now + speak(text) + queue[0][0]
                elif "Goodbye" in text and not turns and text.startswith("They say:"): r.caller_key("*", now)
        r.out = [] if not any(t == "end" for t, _ in r.out) else [x for x in r.out if x[0] == "end"]
    return False


if __name__ == "__main__":
    print("== alone"); alone(); print("\n== through the relay"); print("finished:", relayed())
