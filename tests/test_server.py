"""Both phone legs and the demo clinic over real WebSockets, with Twilio played by the test."""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.update(VALIDATE_SIGNATURE="0", RELAY_NUMBER="+15550001", DIAL_FROM="+15550002", SPEECH_WORD="0.02")
from fastapi.testclient import TestClient

from app import server


def until(ws, start, tries=12):
    seen = []
    for _ in range(tries):
        m = ws.receive_json(); seen.append(m.get("token", m["type"]))
        if seen[-1].startswith(start):
            return seen
    raise AssertionError(seen)


def test_same_number_two_roles():
    with TestClient(server.app) as c:
        assert "/ws/caller" in c.post("/voice", data={"From": "+15551234"}).text
        assert "/ws/caller" in c.post("/voice", data={"From": "+15550002"}).text       # the robot caller
        s = server.Session(); s.relay.line = "dialing"; server.SESSIONS["x"] = s
        assert "/ws/clinic" in c.post("/voice", data={"From": "+15550002"}).text       # the relay itself
        assert "/ws/caller" in c.post("/voice", data={"From": "+15551234"}).text       # a person, at the same moment
        del server.SESSIONS["x"]
        assert c.post("/voice/other/nope").status_code == 403


def test_signature_is_checked(monkeypatch):
    monkeypatch.setenv("VALIDATE_SIGNATURE", "1"); monkeypatch.setenv("TWILIO_AUTH_TOKEN", "x")
    with TestClient(server.app) as c:
        assert c.post("/voice", data={"From": "+15551234"}).status_code == 403


def test_whole_call(monkeypatch):
    dialled = []
    monkeypatch.setattr(server, "place_call", lambda sid, record=False: dialled.append(sid) or "CA1")
    p = lambda t: {"type": "prompt", "voicePrompt": t, "last": True}
    with TestClient(server.app) as c, c.websocket_connect("/ws/caller") as me:
        me.send_json(p("I'd l-like to move my appointment"))
        until(me, "You said: I'd like to move my appointment.")
        assert not dialled
        me.send_json({"type": "dtmf", "digit": "1"}); until(me, "Calling")
        while not dialled: time.sleep(0.05)
        assert "welcomeGreeting" not in c.post(f"/voice/other/{dialled[0]}").text
        with c.websocket_connect(f"/ws/other/{dialled[0]}") as them, c.websocket_connect("/ws/clinic") as desk:
            them.send_json({"type": "setup"}); them.send_json(p("Cedar Street Clinic, how can I help?"))
            heard = until(them, "They say: I'd like to move"); desk.send_json(p(heard[-1]))
            them.send_json(p(until(desk, "Sure.")[-1])); until(me, "They say: Sure. Which day")
            me.send_json({"type": "dtmf", "digit": "*"}); until(them, "The caller is ending"); until(them, "end"); until(me, "end")


def test_the_call_is_dropped_when_dialling_fails(monkeypatch):
    def boom(sid, record=False): raise RuntimeError
    monkeypatch.setattr(server, "place_call", boom)
    with TestClient(server.app) as c, c.websocket_connect("/ws/caller") as me:
        me.send_json({"type": "prompt", "voicePrompt": "Hello clinic", "last": True}); until(me, "You said")
        me.send_json({"type": "dtmf", "digit": "1"}); until(me, "Nobody picked up"); until(me, "end")


def test_rehearsals_are_off_by_default():
    with TestClient(server.app) as c:
        assert c.post("/rehearse").status_code == 403 and c.get("/rehearse/1/robot.wav").status_code == 404 and c.get("/recording/1.wav").status_code == 404


def test_a_persons_words_are_never_logged(capsys, monkeypatch):
    monkeypatch.setattr(server, "place_call", lambda sid, record=False: "CA1")
    with TestClient(server.app) as c, c.websocket_connect("/ws/caller") as me:
        me.send_json({"type": "setup", "from": "+15551234"})
        me.send_json({"type": "prompt", "voicePrompt": "My knee hurts", "last": True}); until(me, "You said")
    assert "knee" not in capsys.readouterr().out
