"""Turn a sentence like "before midnight PST on Friday, January 1" into an
interval of possible instants.

Deadlines are ambiguous more often than people admit, so we never return one
instant and hope. We return [earliest, latest] plus the reasons they differ.
Plan for `earliest`; treat the rest as luck.
"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional
from zoneinfo import ZoneInfo

MONTHS = {m: i + 1 for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split())}
DAYS = {d: i for i, d in enumerate("mon tue wed thu fri sat sun".split())}
_MON = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
        r"aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_DOW = r"(?:(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+)?"
DATE_RES = [
    re.compile(_DOW + r"\b(" + _MON + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4})\b)?", re.I),
    re.compile(_DOW + r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + _MON + r")\b\.?(?:,?\s+(\d{4})\b)?", re.I),
    re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"),
]
TIME_RE = re.compile(
    r"\b(midnight|noon)\b|\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\b\.?|\b([01]?\d|2[0-3]):([0-5]\d)\b", re.I)

FIXED = {"PST": -8, "PDT": -7, "MST": -7, "MDT": -6, "CDT": -5, "EST": -5,
         "EDT": -4, "UTC": 0, "GMT": 0, "CET": 1, "CEST": 2, "SGT": 8,
         "JST": 9, "AOE": -12}
NAMED = {"PT": "America/Los_Angeles", "ET": "America/New_York",
         "PACIFIC": "America/Los_Angeles", "EASTERN": "America/New_York"}
# Abbreviations that mean different places to different people.
CONTESTED = {"CST": [-6, 8], "IST": [5.5, 2, 1], "BST": [1, 6]}
ZONE_RE = re.compile(
    r"\b(" + "|".join(sorted(list(FIXED) + list(CONTESTED) + ["PT", "ET"], key=len, reverse=True)) + r")\b"
    r"|\b((?i:pacific|eastern))\b|((?i:anywhere on earth))|\b(AoE)\b")


@dataclass
class Deadline:
    earliest: datetime
    latest: datetime
    notes: List[str] = field(default_factory=list)

    @property
    def exact(self) -> bool:
        return self.earliest == self.latest


def _guess_year(month: int, day: int, dow: Optional[int], now: datetime) -> int:
    """No year printed: closest plausible year, letting the weekday decide."""
    options = []
    for year in (now.year - 1, now.year, now.year + 1):
        try:
            d = date(year, month, day)
        except ValueError:
            continue
        delta = (d - now.date()).days
        wrong_day = dow is not None and d.weekday() != dow
        # Recently passed is likelier than eleven months out.
        options.append((wrong_day, 0 if -60 <= delta <= 305 else 1, abs(delta), year))
    if not options:
        raise ValueError("impossible date")
    return min(options)[3]


def _find_date(text: str, now: datetime):
    """Pick the date a closing word points at, else the last date present."""
    found = []
    for idx, rx in enumerate(DATE_RES):
        for m in rx.finditer(text):
            g = m.groups()
            try:
                if idx == 2:
                    dow, y, mo, d = None, int(g[0]), int(g[1]), int(g[2])
                else:
                    dow = DAYS[g[0].lower()] if g[0] else None
                    mon, day = (g[1], g[2]) if idx == 0 else (g[2], g[1])
                    mo, d = MONTHS[mon[:3].lower()], int(day)
                    y = int(g[3]) if g[3] else _guess_year(mo, d, dow, now)
                found.append((m.start(), date(y, mo, d), dow))
            except ValueError:
                continue
    if not found:
        return None
    found.sort(key=lambda f: f[0])
    closers = [m.start() for m in re.finditer(
        r"\b(?:before|by|until|due|deadlines?|closes?|closing|ends?|no later than)\b", text, re.I)]
    if closers:
        after = [f for f in found if f[0] > closers[-1]]
        if after:
            return after[0]
    return found[-1]


def _find_zone(text: str):
    """Return (list of tzinfo candidates, note or None)."""
    m = ZONE_RE.search(text)
    if not m:
        return ([timezone(timedelta(hours=14)), timezone(timedelta(hours=-12))],
                "no time zone given, so it could be anyone's clock on Earth")
    if m.group(3) or m.group(4):
        return [timezone(timedelta(hours=-12))], None
    name = (m.group(1) or m.group(2)).upper()
    if name in CONTESTED:
        return ([timezone(timedelta(hours=h)) for h in CONTESTED[name]],
                f"{name} is claimed by more than one country")
    if name in NAMED:
        return [ZoneInfo(NAMED[name])], None
    return [timezone(timedelta(hours=FIXED[name]))], None


def parse_deadline(text: str, now: datetime) -> Optional[Deadline]:
    hit = _find_date(text, now)
    if not hit:
        return None
    _, day, dow = hit
    notes: List[str] = []
    if dow is not None and day.weekday() != dow:
        notes.append("the weekday does not match the date")
    zones, zone_note = _find_zone(text)
    if zone_note:
        notes.append(zone_note)

    start = datetime(day.year, day.month, day.day)
    t = TIME_RE.search(text)
    if t and t.group(1) and t.group(1).lower() == "midnight":
        walls = [start, start + timedelta(days=1)]
        notes.append('"midnight" can mean the start or the end of that day')
    elif t and t.group(1):
        walls = [start + timedelta(hours=12)]
    elif t and t.group(2):
        hour = int(t.group(2))
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if t.group(4).lower() == "p" else 0)
        walls = [start + timedelta(hours=hour, minutes=int(t.group(3) or 0))]
    elif t:
        walls = [start + timedelta(hours=int(t.group(5)), minutes=int(t.group(6)))]
    else:
        walls = [start, start + timedelta(hours=23, minutes=59)]
        notes.append("no time of day given")

    instants = [w.replace(tzinfo=z).astimezone(timezone.utc) for w in walls for z in zones]
    return Deadline(min(instants), max(instants), notes)


def reconcile(deadlines: List[Deadline]) -> Optional[Deadline]:
    """Several sentences about one deadline: intersect what they allow.

    A vague page plus a precise form gives the precise answer. If nothing
    satisfies every source, say so and keep the most pessimistic start.
    """
    if not deadlines:
        return None
    lo = max(d.earliest for d in deadlines)
    hi = min(d.latest for d in deadlines)
    notes = list(dict.fromkeys(n for d in deadlines for n in d.notes))
    if lo <= hi:
        if lo == hi and any(not d.exact for d in deadlines):
            return Deadline(lo, hi, ["another source settles the ambiguity"])
        return Deadline(lo, hi, [] if lo == hi else notes)
    return Deadline(min(d.earliest for d in deadlines), max(d.latest for d in deadlines),
                    ["SOURCES DISAGREE"] + notes)
