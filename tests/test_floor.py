import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.floor import Floor, clean, join, unfinished


@pytest.mark.parametrize("t", ["I'd like to", "Could you", "My name is", "Can I get my p-", "I need my, um", "the appointment on", "I w", "I'll take", "Hello, I want to reschedule my"])
def test_unfinished(t):
    assert unfinished(t)


@pytest.mark.parametrize("t", ["I need to move my appointment to Friday", "Who is this for?", "I'll take the first one", "who am I speaking to", "Yes", "Thank you", "It's 4 1 5", "My name is Sam"])
def test_finished(t):
    assert not unfinished(t)


@pytest.mark.parametrize("raw,want", [
    ("I w-w-want to to to move my um appointment", "I want to move my appointment"),
    ("I want I want to pick up my pre- prescription", "I want to pick up my prescription"),
    ("my number is 5 5 5 0 1", "My number is 5 5 5 0 1"),
    ("It's very very important", "It's very very important"),
    ("a follow-up on Friday", "A follow-up on Friday"),
])
def test_clean(raw, want):
    assert clean(raw) == want


def test_clean_never_adds_a_word():
    raw = "C-c-can I I I um speak to to the n-nurse about about my my blood test"
    letters = set(re.findall(r"[a-z']+", raw.lower()))
    assert set(re.findall(r"[a-z']+", clean(raw).lower())) <= letters


def test_a_nine_second_block_is_not_the_end():
    f = Floor()
    f.heard("I'd like to move my", 0, 2)
    assert not f.done(11)
    f.heard("appointment to Friday", 11, 13)
    assert not f.done(14) and f.done(21) and f.take() == "I'd like to move my appointment to Friday"


def test_a_fluent_caller_does_not_wait_long():
    f = Floor()
    f.heard("I'd like to move my appointment to Friday", 0, 2)
    assert f.done(4.0)


def test_the_hash_key_hands_over_at_once():
    f = Floor()
    f.heard("I'd like to", 0, 1)
    f.key()
    assert f.done(1.1)


def test_a_caller_cut_off_too_early_just_goes_on():
    f = Floor()
    f.heard("I'd like to move my appointment", 0, 2)
    assert f.done(4.1) and f.take() == "I'd like to move my appointment"
    f.heard("to Friday", 6, 7)                       # they had not finished: same sentence, and now we know their rhythm
    assert f.take() == "I'd like to move my appointment to Friday" and f.patience() == 6.0
    f.settle()
    assert f.raw == "" and f.longest == 4


@pytest.mark.parametrize("pieces,want", [
    (["I'd like to", "Move my", "Appointment."], "I'd like to move my appointment."),
    (["2", "Friday."], "To Friday."),
    (["The", "1st 1."], "The first one."),
    (["I need a table for 2"], "I need a table for 2"),
    (["My number is 4 1 5"], "My number is 4 1 5"),
    (["At 1 on the 2nd"], "At 1 on the second"),
])
def test_what_speech_to_text_does_to_pieces_is_undone(pieces, want):
    assert clean(join(pieces)) == want
