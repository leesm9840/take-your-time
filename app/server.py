"""Phone server: two Twilio ConversationRelay sessions, one relay between them.

  POST /voice                 a person calls the relay (or our own relay calls the demo clinic: same number, told apart by From)
  POST /voice/other/{sid}     TwiML for the call that the relay places
  POST /voice/status/{sid}    that call was not answered, or has ended
  WS   /ws/caller | /ws/other/{sid} | /ws/clinic
  GET  /  and  /healthz       a page about the number; health check
  POST /rehearse              only while REHEARSALS=1: a robot caller, with written blocks and repeats, plays one whole call

Environment, typed by the owner in the host's dashboard, never in the repo:
  TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, PUBLIC_HOST (Render sets its own), RELAY_NUMBER (people call it; it also hosts the demo clinic),
  DIAL_FROM (a second number of ours: the relay calls out from it), VALIDATE_SIGNATURE=0 only in local tests
The relay dials exactly one number, RELAY_NUMBER, where our demo clinic answers. Nothing that anybody says is stored or logged.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from xml.sax.saxutils import quoteattr

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, PlainTextResponse, Response

from app.clinic import HELLO, Receptionist
from app import robot
from app.relay import WELCOME, Relay

app = FastAPI()
HOST = os.environ.get("PUBLIC_HOST") or os.environ.get("RENDER_EXTERNAL_HOSTNAME", "localhost:8000")
MAX_SECONDS = int(os.environ.get("MAX_SECONDS", "420"))
MAX_PER_HOUR, MAX_PER_DAY = int(os.environ.get("MAX_PER_HOUR", "6")), int(os.environ.get("MAX_PER_DAY", "12"))
VOICES = {"caller": "en-US-Chirp3-HD-Aoede", "other": "en-US-Chirp3-HD-Aoede", "clinic": "en-US-Chirp3-HD-Kore"}
SPEECH_WORD = float(os.environ.get("SPEECH_WORD", "0.42"))      # seconds to say one word
SESSIONS: dict[str, "Session"] = {}
CALLS: list[tuple[float, str]] = []
REHEARSED: list[dict] = []              # {"robot": call sid, "other": call sid}; never a person's call


class Session:
    def __init__(self):
        self.relay, self.caller, self.other, self.call_sid = Relay(), None, None, None
        self.robot, self.began = False, time.time()
        self.talking = {"caller": 0.0, "other": 0.0}        # until when the voice on each line is probably busy

    async def hang_up(self):
        """Let both sides hear the last words first."""
        await asyncio.sleep(max(0.0, *self.talking.values()) - time.time() + 0.5 if any(self.talking.values()) else 0)
        for ws in (self.other, self.caller):
            try:
                if ws:
                    await ws.send_text(json.dumps({"type": "end"}))
            except (WebSocketDisconnect, RuntimeError):
                pass

    def trace(self, who: str, text: str):
        """Timing of rehearsals. A person's call is never written to the log."""
        if self.robot:
            line = f"{time.time() - self.began:6.1f}  {who}: {text}"
            print("rehearsal", line, flush=True)
            if REHEARSED:
                REHEARSED[-1].setdefault("log", []).append(line)

    async def flush(self):
        out, self.relay.out = self.relay.out, []
        for to, text in out:
            self.trace(f"to {to}", text)
            try:
                if to == "dial":
                    asyncio.create_task(self.dial())
                elif to == "end":
                    asyncio.create_task(self.hang_up())
                elif (ws := self.caller if to == "caller" else self.other):
                    # The caller may always talk over the relay. The other side may not cut off the caller's words.
                    await ws.send_text(json.dumps({"type": "text", "token": text, "last": True, "interruptible": to == "caller"}))
                    self.talking[to] = max(time.time(), self.talking[to]) + len(text.split()) * SPEECH_WORD
            except (WebSocketDisconnect, RuntimeError):
                pass                    # that side has just hung up; its own handler deals with it

    async def dial(self):
        sid = next(k for k, v in SESSIONS.items() if v is self)
        try:
            self.call_sid = await asyncio.to_thread(place_call, sid, self.robot)
            if self.robot and REHEARSED:
                REHEARSED[-1]["other"] = self.call_sid
        except Exception as e:
            print("dial failed:", type(e).__name__, flush=True)
            self.relay.other_left()
            await self.flush()


def _client():
    from twilio.rest import Client
    return Client(os.environ["TWILIO_ACCOUNT_SID"], os.environ["TWILIO_AUTH_TOKEN"])


def place_call(sid: str, record: bool = False) -> str:
    return _client().calls.create(to=os.environ["RELAY_NUMBER"], from_=os.environ["DIAL_FROM"], url=f"https://{HOST}/voice/other/{sid}",
                                  status_callback=f"https://{HOST}/voice/status/{sid}", timeout=25, time_limit=MAX_SECONDS, record=record).sid


def _valid(url: str, form: dict, signature: str) -> bool:
    if os.environ.get("VALIDATE_SIGNATURE", "1") == "0":
        return True
    from twilio.request_validator import RequestValidator
    return RequestValidator(os.environ["TWILIO_AUTH_TOKEN"]).validate(url, form, signature)


async def _form(request: Request) -> dict | None:
    form = dict(await request.form())
    query = f"?{request.url.query}" if request.url.query else ""
    return form if _valid(f"https://{HOST}{request.url.path}{query}", form, request.headers.get("X-Twilio-Signature", "")) else None


def _xml(body: str) -> Response:
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>', media_type="text/xml")


# Their exact words: no reformatting, and no asterisks.
def _relay(path: str, voice: str, greeting: str, ears: str) -> Response:
    hello = f" welcomeGreeting={quoteattr(greeting)}" if greeting else ""
    return _xml(f'<Connect><ConversationRelay url={quoteattr(f"wss://{HOST}{path}")}{hello} ttsProvider="Google" '
                f'voice={quoteattr(voice)} transcriptionProvider="Deepgram" speechModel="nova-3-general" dtmfDetection="true" deepgramSmartFormat="false" profanityFilter="false" {ears} /></Connect>')


def _too_many(number: str) -> bool:
    now = time.time()
    CALLS[:] = [c for c in CALLS if now - c[0] < 86400]
    if len(CALLS) >= MAX_PER_DAY or sum(1 for t, n in CALLS if n == number and now - t < 3600) >= MAX_PER_HOUR:
        return True
    CALLS.append((now, number))
    return False


@app.api_route("/healthz", methods=["GET", "HEAD"])
async def healthz():
    return {"ok": True, "calls": len(SESSIONS)}


@app.get("/", response_class=HTMLResponse)
async def home():
    number = os.environ.get("RELAY_NUMBER", "")
    return ("<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Take Your Time</title>"
            "<style>body{font:20px/1.6 system-ui;margin:12vh auto;max-width:34rem;padding:0 24px;color:#1b1b1a;background:#f6f5f1}h1{font-size:2.4rem;line-height:1.15}a{color:inherit;font-weight:600}</style>"
            "<h1>A phone call that waits for you.</h1><p>Say what you want at your own pace. Hear it read back in your own words. "
            f"Then it is passed on, and the other side is asked to wait.</p><p>Call <a href='tel:{number}'>{number}</a>. The demo calls a fictional clinic.</p>"
            "<p>An automated demo, not an emergency service and not an accredited relay service. It stores nothing you say.</p></html>")


@app.post("/voice")
async def voice(request: Request):
    form = await _form(request)
    if form is None:
        return Response(status_code=403)
    ours = form.get("From") and form["From"] == os.environ.get("DIAL_FROM")
    if ours and any(s.relay.line == "dialing" and not s.other for s in SESSIONS.values()):      # our own relay is calling: the clinic picks up
        return _relay("/ws/clinic", VOICES["clinic"], HELLO, 'interruptible="none" partialPrompts="true" speechTimeout="1000"')
    if not ours and _too_many(form.get("From", "")):
        return _xml("<Say>This demo line has had many calls today. Please try again later.</Say>")
    # Short pieces, quickly: who has the floor is decided here and not by a silence timer.
    return _relay("/ws/caller", VOICES["caller"], WELCOME,
                  'interruptible="speech" interruptSensitivity="medium" partialPrompts="true" speechTimeout="700" reportInputDuringAgentSpeech="any"')


def _rehearsing() -> bool:
    return os.environ.get("REHEARSALS") == "1"


def _download(recording: str) -> bytes | None:
    import httpx
    sid, token = os.environ["TWILIO_ACCOUNT_SID"], os.environ["TWILIO_AUTH_TOKEN"]
    r = httpx.get(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Recordings/{recording}.wav", auth=(sid, token), follow_redirects=True, timeout=60)
    return r.content if r.status_code == 200 else None


@app.post("/rehearse")
async def rehearse():
    if not _rehearsing() or len(REHEARSED) >= 8 or SESSIONS:
        return Response(status_code=403)
    call = await asyncio.to_thread(lambda: _client().calls.create(
        to=os.environ["RELAY_NUMBER"], from_=os.environ["DIAL_FROM"], twiml=robot.twiml(), record=True, time_limit=300))
    REHEARSED.append({"robot": call.sid})
    return {"started": len(REHEARSED)}


@app.get("/rehearse/{n}", response_class=PlainTextResponse)
async def rehearsal_log(n: int):
    if not _rehearsing() or not 0 < n <= len(REHEARSED):
        return Response(status_code=404)
    return "\n".join(REHEARSED[n - 1].get("log", []))


@app.get("/rehearse/{n}/{side}.wav")
async def rehearsal_audio(n: int, side: str):
    if not _rehearsing() or not 0 < n <= len(REHEARSED) or side not in ("robot", "other") or side not in REHEARSED[n - 1]:
        return Response(status_code=404)

    def fetch():
        found = _client().recordings.list(call_sid=REHEARSED[n - 1][side], limit=1)
        return _download(found[0].sid) if found else None
    audio = await asyncio.to_thread(fetch)
    return Response(audio, media_type="audio/wav") if audio else Response(status_code=404)


@app.get("/recording/{n}.wav")
async def recent_recording(n: int):
    """The n-th newest recording of a robot call: after a restart the list above is empty, the recordings are not. People's calls are never recorded."""
    if not _rehearsing() or not 1 <= n <= 4:
        return Response(status_code=404)

    def fetch():
        found = _client().recordings.list(limit=n)
        return _download(found[n - 1].sid) if len(found) == n else None
    audio = await asyncio.to_thread(fetch)
    return Response(audio, media_type="audio/wav") if audio else Response(status_code=404)


@app.post("/voice/other/{sid}")
async def voice_other(sid: str, request: Request):
    if await _form(request) is None or sid not in SESSIONS:
        return Response(status_code=403)
    return _relay(f"/ws/other/{sid}", VOICES["other"], "", 'interruptible="none" partialPrompts="true" speechTimeout="1000" reportInputDuringAgentSpeech="speech"')


@app.post("/voice/status/{sid}")
async def voice_status(sid: str, request: Request):
    if await _form(request) is None:
        return Response(status_code=403)
    if s := SESSIONS.get(sid):
        s.relay.other_left()
        await s.flush()
    return Response(status_code=204)


async def _messages(ws: WebSocket):
    while True:
        try:
            msg = json.loads(await ws.receive_text())
        except ValueError:
            continue
        except WebSocketDisconnect:
            return
        if msg.get("type") == "error":
            print("relay error:", str(msg.get("description", ""))[:200], flush=True)
        yield msg


def _ws_ok(ws: WebSocket) -> bool:
    return _valid(f"wss://{HOST}{ws.url.path}", {}, ws.headers.get("x-twilio-signature", ""))


@app.websocket("/ws/caller")
async def ws_caller(ws: WebSocket):
    if not _ws_ok(ws):
        return await ws.close(code=1008)
    await ws.accept()
    sid, s, began = uuid.uuid4().hex, Session(), time.time()
    SESSIONS[sid], s.caller = s, ws

    async def clock():
        while True:
            await asyncio.sleep(0.2)
            s.relay.tick(time.time())
            if time.time() - began > MAX_SECONDS and s.relay.line != "closed":
                s.relay._end()
            await s.flush()

    ticking = asyncio.create_task(clock())
    try:
        async for msg in _messages(ws):
            now, kind = time.time(), msg.get("type")
            if kind == "setup":
                s.robot = bool(msg.get("from")) and msg.get("from") == os.environ.get("DIAL_FROM")
            elif msg.get("last", True):
                s.trace("caller", str(msg.get("voicePrompt") or msg.get("digit") or kind))
            if kind == "prompt":
                text = str(msg.get("voicePrompt", ""))[:600]
                if msg.get("last", True):
                    s.relay.caller_said(text, now)
                elif text.strip():
                    s.trace("caller, partial", text)
                    s.relay.caller_voice(now)
            elif kind == "interrupt":
                s.relay.caller_cut_in(now)
            elif kind == "dtmf":
                s.relay.caller_key(str(msg.get("digit", "")), now)
            await s.flush()
    finally:
        ticking.cancel()
        s.caller = None
        s.talking["caller"] = 0.0
        if s.relay.line == "open":
            s.relay._end()
            await s.flush()
        elif s.relay.line == "dialing" and s.call_sid:
            s.relay.line = "closed"
            try:
                await asyncio.to_thread(lambda: _client().calls(s.call_sid).update(status="completed"))
            except Exception as e:
                print("could not cancel the call:", type(e).__name__, flush=True)
        SESSIONS.pop(sid, None)


@app.websocket("/ws/other/{sid}")
async def ws_other(ws: WebSocket, sid: str):
    s = SESSIONS.get(sid)
    if s is None or s.other or not _ws_ok(ws):
        return await ws.close(code=1008)
    await ws.accept()
    s.other = ws
    try:
        async for msg in _messages(ws):
            if msg.get("type") == "setup":
                s.relay.other_joined(time.time())
            elif msg.get("type") == "prompt" and not msg.get("last", True):
                s.relay.other_voice(time.time())
            elif msg.get("type") == "prompt":
                s.trace("clinic", str(msg.get("voicePrompt", "")))
                s.relay.other_said(str(msg.get("voicePrompt", ""))[:600], time.time())
            await s.flush()
    finally:
        s.other = None
        s.relay.other_left()
        await s.flush()


@app.websocket("/ws/clinic")
async def ws_clinic(ws: WebSocket):
    if not _ws_ok(ws):
        return await ws.close(code=1008)
    await ws.accept()
    desk = Receptionist(time.time() + 3)

    async def say(text: str):
        desk.since = time.time() + len(text.split()) * 0.38
        await ws.send_text(json.dumps({"type": "text", "token": text, "last": True}))

    async def clock():
        while not desk.gone:
            await asyncio.sleep(0.25)
            if line := desk.tick(time.time()):
                await say(line)
        await ws.send_text(json.dumps({"type": "end"}))

    waiting = asyncio.create_task(clock())
    try:
        async for msg in _messages(ws):
            if msg.get("type") == "prompt":
                desk.since = time.time()
                if msg.get("last", True) and (reply := desk.heard(str(msg.get("voicePrompt", "")), time.time())):
                    await say(reply)
    finally:
        waiting.cancel()
