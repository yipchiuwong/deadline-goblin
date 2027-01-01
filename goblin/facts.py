"""Read untrusted pages and pull out facts, each tied to a verbatim quote."""
import re
from datetime import datetime
from html.parser import HTMLParser
from typing import Dict, List

from .clock import DATE_RES, parse_deadline

BLOCK = set("p div li ul ol h1 h2 h3 h4 h5 h6 tr td th section article br dt dd header footer main nav button".split())
SKIP = {"script", "style", "svg", "noscript", "template"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: List[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip += 1
        elif tag in BLOCK:
            self.out.append("\0")

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in BLOCK:
            self.out.append("\0")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(html: str) -> str:
    p = _Text()
    p.feed(html)
    p.close()
    lines = (re.sub(r"\s+", " ", part).strip() for part in "".join(p.out).split("\0"))
    return "\n".join(x for x in lines if x)


def sentences(text: str) -> List[str]:
    text = re.sub(r"\b([ap])\.m\.", r"\1m", text, flags=re.I)
    out: List[str] = []
    for line in text.split("\n"):
        out += [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", line) if s.strip()]
    return out


TOPIC = re.compile(r"\b(?:submi\w*|entr(?:y|ies)|send us|deadline|due|appl(?:y|ications?)|regist\w*|proposals?)\b", re.I)
CLOSER = re.compile(r"\b(?:before|by|until|due|deadline|closes?|closing|ends?|no later than)\b", re.I)
NOT_OURS = re.compile(r"\b(?:announce\w*|winners?|judging|reviewed|notified)\b", re.I)
REGISTER = re.compile(r"\b(?:regist\w*|sign[- ]?ups?|appl(?:y|ications?))\b", re.I)

FINE_PRINT = [
    ("money", "Wants a card or money", r"\b(?:credit card|card required|entry fee|billing)\b"),
    ("region", "Some places are excluded", r"\b(?:not open to|not eligible|excluded jurisdictions?|only open to|residents of)\b"),
    ("public", "You must post in public", r"\bpost (?:your|it|about)\b.*\b(?:on|to)\b.*\b(?:X|Twitter|LinkedIn|Bluesky|Reddit)\b"),
    ("account", "Needs an account", r"\byou need an? [\w.]+ account\b"),
    ("code", "Must share code", r"\b(?:link to your code|public (?:github )?repo\w*|open[- ]source)\b"),
    ("fresh", "Must be built during the event", r"\bbuilt during\b"),
]


def deadline_facts(text: str, now: datetime, source: str) -> List[Dict]:
    facts, seen = [], set()
    for s in sentences(text):
        if len(s) > 600 or s in seen or NOT_OURS.search(s):
            continue
        if not (TOPIC.search(s) and CLOSER.search(s) and any(rx.search(s) for rx in DATE_RES)):
            continue
        fact = fact_from_quote(s, now, source, "rules")
        if fact:
            seen.add(s)
            facts.append(fact)
    return facts


def fact_from_quote(quote: str, now: datetime, source: str, found_by: str):
    d = parse_deadline(quote, now)
    if not d:
        return None
    return {"kind": "register" if REGISTER.search(quote) and not re.search(r"submi", quote, re.I) else "submit",
            "quote": quote, "source": source, "found_by": found_by, "deadline": d}


def quote_is_real(quote: str, text: str) -> bool:
    """A model may only point at words that are actually on the page."""
    squash = lambda s: re.sub(r"\s+", " ", s).strip()
    q = squash(quote)
    return 12 <= len(q) <= 600 and q in squash(text)


def fine_print(text: str, source: str) -> List[Dict]:
    found = []
    for key, label, pattern in FINE_PRINT:
        for s in sentences(text):
            if re.search(pattern, s, re.I):
                found.append({"key": key, "label": label, "quote": s[:200], "source": source})
                break
    return found
