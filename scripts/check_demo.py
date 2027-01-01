#!/usr/bin/env python3
"""Final check of the demo script: timing, captions, and that every screen exists."""
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from goblin.agent import MOODS, mood_for  # noqa: E402

DEADLINE = datetime(2027, 1, 2, 7, 59, tzinfo=timezone.utc)  # 11:59 PM Pacific on January 1
SGT = timezone(timedelta(hours=8))
bad = 0


def check(name, good, detail=""):
    global bad
    bad += not good
    print(f"{'PASS' if good else 'FAIL'}  {name}  {detail}")


def secs(t):
    h, m, s = t.replace(",", ".").split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


demo = (ROOT / "DEMO.md").read_text()
shots = []
for row in re.findall(r"^\| \d .*$", demo, re.M):
    n, time_, screen, say = [c.strip() for c in re.split(r"(?<!\\)\|", row)[1:5]]
    a, b = [int(x.split(":")[0]) * 60 + int(x.split(":")[1]) for x in time_.split("-")]
    shots.append((int(n), a, b, screen, say))
caps = []
for block in (ROOT / "demo-captions.srt").read_text().strip().split("\n\n"):
    _, t, *lines = block.split("\n")
    a, b = map(secs, t.split(" --> "))
    caps.append((a, b, lines))

check("six shots, no gaps, 60 seconds", len(shots) == 6 and shots[0][1] == 0 and shots[-1][2] == 60
      and all(x[2] == y[1] for x, y in zip(shots, shots[1:])))
for n, a, b, _, say in shots:
    pace = len(say.split()) / (b - a)
    inside = " ".join(" ".join(l) for s, e, l in caps if s >= a and e <= b)
    check(f"shot {n}: captions match the voice, pace is speakable", inside == say and pace <= 2.6, f"{pace:.1f} words/s")
check("captions: two short lines at most, readable speed", all(
    len(l) <= 2 and max(map(len, l)) <= 42 and len(" ".join(l)) / (e - s) <= 20 for s, e, l in caps))
check("captions never overlap", all(x[1] <= y[0] for x, y in zip(caps, caps[1:])))

page = (ROOT / "goblin/sweater.html").read_text()
for text in ("Where I read it", "Plan for ", "Simulated clock"):
    check(f'the page really shows "{text.strip()}"', text in page and text.strip().lower() in demo.lower())
fake = datetime.fromisoformat(re.search(r"GOBLIN_NOW=(\S+)Z", demo)[1] + "+00:00")
check("shot 6 clock makes it scream, under six hours left", mood_for(DEADLINE, DEADLINE, fake) == "screaming"
      and DEADLINE - fake <= timedelta(hours=6), str(DEADLINE - fake))
opens = DEADLINE - timedelta(hours=dict((n, h) for h, n in MOODS)["grumbling"])
check("recording window in the text is right", opens.astimezone(SGT).strftime("%H:%M") == "15:59"
      and "after 30 December 15:59" in demo, opens.astimezone(SGT).strftime("%d %b %H:%M SGT"))
check("schedule is paused before filming and resumed after", demo.index("automations pause") < demo.index("automations resume"))
check("connector output is cut down to the match", "jq .match" in demo.replace("\\", ""))
sys.exit(bool(bad))
