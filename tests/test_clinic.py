import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.clinic import Receptionist


def test_the_whole_booking_as_speech_to_text_delivers_it():
    d = Receptionist(0)
    assert d.heard("hello this is an automated relay calling for a person who speaks at their own pace", 1) == ""
    assert d.heard("please stay on the line they say i'd like to move my appointment", 9).startswith("Sure.")
    assert d.heard("they heard you their answer is coming please stay on the line", 15) == "Oh, okay. I'll wait."
    assert "Friday" in d.heard("they say to friday", 40)
    assert d.heard("they say the first one", 60) == "Done. Friday at ten fifteen. Anything else?"
    assert d.heard("they heard you", 70) == "" and d.heard("they are taking the time they need", 72) == ""
    assert d.heard("they say thank you", 80).endswith("Goodbye.")
    assert d.tick(81) is None and not d.gone
    d.tick(83); assert d.gone


def test_she_hangs_up_on_silence():
    d = Receptionist(0); said = [d.tick(t / 2) for t in range(60)]
    assert [s for s in said if s] == ["Hello?", "Is anyone there? I have people waiting."] and d.gone
