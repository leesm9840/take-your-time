import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.relay import CHECK, HELLO_AGAIN, HOLDS, NO_HURRY, LATER, THINKING, OPENING, Relay


def said(r, to):
    return [t for x, t in r.out if x == to]


def opened():
    r = Relay()
    r.caller_said("I'd like to move my appointment", 0); r.tick(3); r.caller_said("yes", 5); r.other_joined(6); r.tick(9); r.out = []
    return r


def test_nobody_is_called_before_the_caller_says_yes():
    r = Relay()
    r.caller_said("I'd like to move my appointment", 0); r.tick(3)
    assert r.line == "idle" and "I'd like to move my appointment." in said(r, "caller")[0]
    r.caller_said("yes", 5)
    assert ("dial", "") in r.out
    r.other_joined(8); r.tick(9)
    assert not said(r, "other")                     # they speak first, as people do
    r.other_said("Cedar Street Clinic, how can I help?", 10)
    assert said(r, "other") == [OPENING, "They say: I'd like to move my appointment"]


def test_no_deletes_it_and_the_other_side_never_hears_it():
    r = opened(); r.caller_said("Cancel everything", 20); r.tick(24); r.caller_said("n-no", 26); r.tick(60)
    assert not any("ancel" in t for t in said(r, "other"))


def test_going_on_after_the_read_back_continues_the_sentence():
    r = Relay(); r.caller_said("I'd like to move my appointment", 0); r.tick(3)
    r.caller_said("to Friday", 9); r.tick(9.5); assert r.state == "compose"
    r.tick(18); assert "I'd like to move my appointment to Friday." in said(r, "caller")[-1]


def test_a_block_on_the_word_yes_is_not_a_no():
    r = Relay(); r.caller_said("Move my appointment", 0); r.tick(3); r.caller_said("y-", 5)
    assert r.state == "confirm" and r.line == "idle"
    r.caller_said("y-y-yes", 9); assert r.line == "dialing"


def test_the_other_side_is_never_left_in_silence_while_the_caller_blocks():
    r = opened(); r.other_said("Which day?", 20); r.out = []
    r.caller_said("On", 23)
    for t in range(24, 60): r.tick(t)
    assert len(said(r, "other")) >= 3 and set(said(r, "other")) <= set(HOLDS)


def test_nobody_talks_over_the_caller():
    r = opened(); r.caller_said("On", 20); r.other_said("We also have Monday.", 22)
    assert said(r, "caller") == [] and said(r, "other") == [LATER]
    r.caller_said("Friday", 25); r.tick(40)
    assert said(r, "caller")[0].endswith("We also have Monday.")


def test_pressure_never_reaches_the_caller():
    r = opened()
    for t in ("Hello?", "Hello? Are you there?", "Oh, okay. I'll wait."): r.other_said(t, 20)
    assert said(r, "caller") == []


def test_a_real_answer_does_reach_the_caller():
    r = opened()
    for t in ("Yes.", "Okay, Friday works.", "Sure."): r.other_said(t, 20)
    assert len(said(r, "caller")) == 3


def test_everything_the_other_side_hears_is_fixed_or_approved():
    r = opened(); r.caller_said("F- f- Friday please", 20); r.tick(24); r.caller_key("1", 25); r.caller_key("*", 30)
    assert "They say: Friday please" in said(r, "other") and r.line == "closed"


def test_unanswered_call_is_told_plainly():
    r = Relay(); r.caller_said("Hello there clinic", 0); r.tick(3); r.caller_key("1", 4); r.out = []; r.other_left()
    assert said(r, "caller") == ["Nobody picked up."]


def test_reminder_is_rare():
    r = Relay(); r.caller_said("Move my appointment", 0)
    for t in range(1, 45): r.tick(t)
    assert said(r, "caller").count(CHECK) == 2


def test_quiet_room_noise_does_not_start_a_sentence():
    r = Relay(); r.caller_said("um", 0)
    for t in range(1, 60): r.tick(t)
    assert not said(r, "caller") and not r.floor.pieces


def test_the_relay_does_not_claim_that_a_silent_caller_is_speaking():
    r = opened(); r.other_said("Which day?", 20); r.out = []; r.tick(24)
    assert said(r, "other") == [THINKING]


def test_no_waiting_lines_when_it_is_their_turn():
    r = opened()
    for t in range(20, 60): r.tick(t)
    assert said(r, "other") == []


def test_hello_after_a_message_repeats_the_message():
    r = opened(); r.other_said("Hello?", 40)
    assert said(r, "other") == ["They say: I'd like to move my appointment"]


def test_the_relay_waits_while_they_speak():
    r = opened(); r.other_said("Which day?", 40); r.out = []
    for t in range(41, 50): r.other_voice(t); r.tick(t + 0.5)
    assert said(r, "other") == []


def test_nobody_is_asked_to_wait_after_goodbye():
    r = opened(); r.other_said("You're welcome. Goodbye.", 40); r.out = []
    for t in range(41, 70): r.tick(t)
    assert said(r, "other") == []


def test_hello_is_answered_and_does_not_become_the_sentence():
    r = Relay(); r.tick(0); r.caller_voice(0.8); r.caller_said("Hello?", 1); r.tick(1.2)
    assert said(r, "caller") == [HELLO_AGAIN] and not r.floor.pieces
    r.caller_said("Hello.", 3); r.tick(30); assert len(said(r, "caller")) == 1       # once is enough
    r.caller_said("Hello, I'd like to move my appointment", 31); r.tick(35)
    assert "Hello, I'd like to move my appointment" in said(r, "caller")[-1]


def test_what_a_noise_cut_off_is_said_again():
    r = Relay(); r.tick(0); r.caller_cut_in(0.6); r.tick(5); assert not r.out
    r.tick(7); r.tick(20); assert said(r, "caller") == [HELLO_AGAIN]
    r = opened(); r.other_said("Which day do you want?", 20); r.caller_cut_in(21); r.tick(28)
    assert said(r, "caller")[-2:] == ["They say: Which day do you want?"] * 2


def test_words_that_cut_in_are_not_talked_over():
    r = opened(); r.other_said("Which day do you want?", 20); r.caller_cut_in(21); r.caller_voice(21.3); r.caller_said("to", 22); r.tick(30)
    assert said(r, "caller").count("They say: Which day do you want?") == 1


def test_a_silent_start_gets_one_line_and_no_pressure():
    r = Relay(); r.tick(0); r.tick(39); assert not r.out
    r.tick(41); r.tick(200); assert said(r, "caller") == [NO_HURRY]


def test_a_sound_that_never_becomes_words_does_not_block_the_line():
    r = Relay(); r.tick(0); r.caller_cut_in(0.6); r.caller_voice(1); r.caller_voice(4); r.tick(8); assert not r.out
    r.tick(11); assert said(r, "caller") == [HELLO_AGAIN] and not r.floor.mid_word
    r = opened(); r.caller_voice(20); r.tick(30); r.caller_said("Thank you", 31); r.tick(40)
    assert "You said: Thank you. Send it?" in said(r, "caller")
