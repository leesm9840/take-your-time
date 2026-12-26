# Take Your Time

A phone relay for people whose speech takes time.

You call it and say what you want at your own pace. It waits, reads the sentence back in your own words, and says it to the other side only after you say yes.
While you are speaking, it asks the other side to stay on the line. "Hello? Are you there?" is answered by the relay and never reaches you.

![Two Twilio ConversationRelay sessions with a small relay in plain code between them](docs/architecture.png)

A whole call, line by line: [docs/rehearsal_2026-12-26.txt](docs/rehearsal_2026-12-26.txt)

## Two promises, both in code
1. The other side hears only words you said and then approved, plus the relay's own fixed lines. Repeats and fillers are removed; no word is added. No language model is used.
2. The other side is never left in silence while you put a sentence together.

## How it knows you have finished (`app/floor.py`)
Twilio's `speechTimeout` ends a turn after at most five seconds of silence. Here a final transcript is only a piece. A sentence stays open while it is plainly unfinished ("I'd like to"), and otherwise for longer than your own pauses usually last. Going on after the read-back continues the same sentence. Pound hands over at once.

## Run it
    pip install -r requirements.txt
    python -m pytest -q tests       # 58 tests, no phone needed
    python eval/rehearse.py         # a whole call on a virtual clock
    python eval/simulate.py         # compares rules for ending a turn

To take real calls: two Twilio numbers. Set the variables at the top of `app/server.py`, point the Voice webhook of `RELAY_NUMBER` at `https://<host>/voice`, start `uvicorn app.server:app`. The relay dials one number only, its own, where a fictional clinic answers.

## Limits
- No person who stutters has tried it yet. The pauses in `eval/` are assumed, not measured.
- It cannot fix a misheard word, which is why it reads everything back.
- English only. It does not get through phone menus.
- A demo, not an accredited relay service, and not for emergencies.
