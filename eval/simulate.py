"""How often would each rule cut the caller off, and how long does it keep them waiting afterwards?

SIMULATED: 40 everyday phone requests, broken up by random blocks and repetitions. Pause lengths are drawn from a
log-normal distribution (assumed, not measured on people). It compares rules with each other; it does not predict rates for real callers.
"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.floor import Floor

A = ["I'd like to move my appointment to Friday", "Can I pick up my prescription this afternoon", "I need to speak to the nurse about my blood test",
     "My name is Jordan Ellis and I have a booking tonight", "Do you have a table for four at seven", "I want to cancel my order and get a refund",
     "Could you tell me when the doctor is free", "The heating in my flat has stopped working", "Is my car ready to be collected", "I lost my card and I need a new one"]
B = ["", " if that is possible", " because I have to work", " and I would like a receipt"]
S = [a + b for a in A for b in B]


def caller(rng, sev, sentence):
    """[(text, start, end)]: sev = chance of a block before a word; median block 1.5 s, long tail."""
    t, out, cur, st = 0.0, [], [], 0.0
    for i, w in enumerate(sentence.split()):
        if i and rng.random() < sev:
            gap = min(15, rng.lognormvariate(0.4, 0.8))
            out.append((" ".join(cur), st, t)); t += gap; cur, st = [], t
        if rng.random() < sev:
            cur.append(f"{w[0]}-{w[0]}-{w}"); t += 0.8
        else:
            cur.append(w)
        t += 0.35
    return out + [(" ".join(cur), st, t)]


def fixed(limit):
    def rule(f, pieces, i):
        end, nxt = pieces[i][2], pieces[i + 1][1] if i + 1 < len(pieces) else None
        return limit if nxt is None or nxt - end >= limit else None
    return rule


def ours(f, pieces, i):
    f.heard(*pieces[i])
    p, nxt = f.patience(), pieces[i + 1][1] if i + 1 < len(pieces) else None
    return p if nxt is None or nxt - pieces[i][2] >= p else None


def run(rule, sev, seed=1, calls=500):
    rng, cut, wait, n = random.Random(seed), 0, [], 0
    for _ in range(calls):
        f = Floor()
        for s in rng.sample(S, 4):              # four sentences a call: the rhythm is learnt from the first ones
            pieces = caller(rng, sev, s); n += 1
            for i in range(len(pieces)):
                p = rule(f, pieces, i)
                if p is not None:
                    if i + 1 < len(pieces): cut += 1
                    else: wait.append(p)
                    break
            if rule is ours: f.settle()
    wait.sort()
    return cut / n, wait[len(wait) // 2], wait[int(len(wait) * .95)]


if __name__ == "__main__":
    print("chance of a block before a word | rule | sentences cut off | wait after finishing: median, 95th percentile")
    for sev in (0.0, 0.05, 0.15, 0.3):
        for name, r in (("1.5 s", fixed(1.5)), ("2 s", fixed(2.0)), ("5 s (platform maximum)", fixed(5.0)), ("Take Your Time", ours)):
            c, m, p = run(r, sev); print(f"{sev:.2f} | {name:22} | {c:6.1%} | {m:.1f} s, {p:.1f} s")
