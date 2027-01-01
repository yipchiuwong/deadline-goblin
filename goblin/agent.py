"""The patrol loop: look, understand, decide, act, check."""
import fcntl
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

from .clock import reconcile
from .facts import deadline_facts, fact_from_quote, fine_print, html_to_text
from .gateway import Brain, GatewayError, GitHub, defang, fetch_page, find_connector

ROOT = Path(__file__).resolve().parent.parent
MOODS = [(0, "gone"), (6, "screaming"), (24, "hissing"), (72, "grumbling")]
LINES = {
    "snoring": "Zzz. Plenty of time. That is what they all say.",
    "grumbling": "Under three days. I have put on the itchy sweater for this.",
    "hissing": "UNDER A DAY. Stop adding features. Record the demo.",
    "screaming": "SUBMIT IT. SUBMIT THE UGLY THING. NOW.",
    "gone": "It is over. We do not speak of it.",
    "confused": "I read the whole page and found no deadline. Suspicious. Go look.",
}


def now_utc() -> datetime:
    fake = os.environ.get("GOBLIN_NOW")
    if fake:
        d = datetime.fromisoformat(fake.replace("Z", "+00:00"))
        if d.tzinfo is None:
            raise ValueError("GOBLIN_NOW needs a UTC offset")
        return d.astimezone(timezone.utc)
    return datetime.now(timezone.utc)


def mood_for(earliest: Optional[datetime], latest: Optional[datetime], now: datetime) -> str:
    if earliest is None:
        return "confused"
    if earliest <= now < latest:
        return "screaming"  # past the safe reading, but it may still be open
    hours = (earliest - now).total_seconds() / 3600
    for limit, name in MOODS:
        if hours <= limit:
            return name
    return "snoring"


class Agent:
    def __init__(self, data: Optional[Path] = None, watchlist: Optional[Path] = None):
        self.data = Path(data or os.environ.get("GOBLIN_DATA", ROOT / "data"))
        self.watchlist = Path(watchlist or os.environ.get("GOBLIN_WATCHLIST", ROOT / "watchlist.json"))
        self.tz = ZoneInfo(os.environ.get("GOBLIN_TZ", "UTC"))
        self.data.mkdir(parents=True, exist_ok=True)
        self.state_file = self.data / "state.json"

    def state(self) -> Dict:
        try:
            return json.loads(self.state_file.read_text())
        except FileNotFoundError:
            return {"events": {}, "log": []}

    def _save(self, state: Dict):
        fd, tmp = tempfile.mkstemp(dir=self.data)
        with os.fdopen(fd, "w") as f:
            json.dump(state, f, indent=1)
        os.replace(tmp, self.state_file)

    def local(self, iso: str) -> str:
        return datetime.fromisoformat(iso).astimezone(self.tz).strftime("%a %d %b %Y, %H:%M") + f" ({self.tz.key})"

    def patrol(self, act: bool = False) -> Dict:
        """One full pass. Without `act` nothing is written outside this box."""
        with open(self.data / "lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return self._patrol(act)

    def _patrol(self, act: bool) -> Dict:
        now, state = now_utc(), self.state()
        log: List[str] = []
        repo = os.environ.get("GOBLIN_REPO")
        model = os.environ.get("GOBLIN_MODEL")
        gh_base = find_connector("github") if act and repo else None
        llm_base = find_connector("openrouter") if model else None
        brain = Brain(llm_base, model, os.environ.get("GOBLIN_LLM_PATH", "/chat/completions")) if llm_base else None
        if model and not brain:
            log.append("no OpenRouter connector reachable, using rules only")
        if act and not gh_base:
            log.append("no GitHub connector or GOBLIN_REPO, so no tickets were filed")

        watch = json.loads(self.watchlist.read_text())["events"]
        slugs = [re.sub(r"[^a-z0-9]+", "-", e["name"].lower()).strip("-") for e in watch]
        if len(set(slugs)) != len(slugs) or not all(slugs):
            raise ValueError("watchlist names must be unique")
        events = {}
        for slug, item in zip(slugs, watch):
            old = state["events"].get(slug)
            event = self._look(item, old, now, brain, log)
            if act and gh_base:
                self._act(GitHub(gh_base, repo), slug, event, now, log)
            events[slug] = event
        state.update(events=events, patrolled_at=now.isoformat(), timezone=self.tz.key,
                     simulated=bool(os.environ.get("GOBLIN_NOW")),
                     brain=model if brain else "rules", fresh=len(log),
                     log=([{"at": now.isoformat(), "line": x} for x in log] + state.get("log", []))[:60])
        self._save(state)
        return state

    def _look(self, item: Dict, old: Optional[Dict], now: datetime, brain, log: List[str]) -> Dict:
        name, facts, print_, failed, heckle = item["name"], [], {}, 0, ""
        for url in item["urls"]:
            try:
                text = html_to_text(fetch_page(url, ROOT))
            except (GatewayError, OSError) as e:
                failed += 1
                log.append(f"{name}: could not read a source ({e})")
                continue
            facts += deadline_facts(text, now, url)
            for f in fine_print(text, url):
                print_.setdefault(f["key"], f)
            if brain:
                try:
                    got = brain.read(text)
                    heckle = got["heckle"] or heckle
                    if got["rejected"]:
                        log.append(f"{name}: threw away {got['rejected']} quote(s) the model made up")
                    known = {f["quote"] for f in facts}
                    for q in got["quotes"]:
                        fact = fact_from_quote(q, now, url, "model") if q not in known else None
                        if fact:
                            facts.append(fact)
                except GatewayError as e:
                    log.append(f"{name}: brain unavailable ({e}), rules still ran")

        # A failed fetch or a vanished deadline must never erase what we knew.
        if old and old.get("earliest") and (failed or not facts):
            why = "a source was unreachable" if failed else "the deadline vanished from the page"
            log.append(f"{name}: {why}, keeping the last known deadline")
            return {**old, "stale": why, "mood": mood_for(
                datetime.fromisoformat(old["earliest"]), datetime.fromisoformat(old["latest"]), now)}

        facts.sort(key=lambda f: f["deadline"].latest - f["deadline"].earliest)  # clearest quote first
        submit = [f for f in facts if f["kind"] == "submit"] or facts
        best = reconcile([f["deadline"] for f in submit])
        mood = mood_for(best and best.earliest, best and best.latest, now)
        event = {
            "name": name, "urls": item["urls"], "mood": mood, "line": heckle or LINES[mood], "stale": None,
            "earliest": best and best.earliest.isoformat(), "latest": best and best.latest.isoformat(),
            "notes": best.notes if best else [],
            "evidence": [{"quote": f["quote"], "source": f["source"], "found_by": f["found_by"],
                          "kind": f["kind"], "earliest": f["deadline"].earliest.isoformat(),
                          "latest": f["deadline"].latest.isoformat()} for f in facts],
            "fine_print": list(print_.values()),
            "ticket": old and old.get("ticket"), "moved_from": old and old.get("moved_from"),
        }
        if old and old.get("earliest") and event["earliest"] != old["earliest"]:
            event["moved_from"] = old["earliest"]
            log.append(f"{name}: deadline changed, now {event['earliest']}")
        log.append(f"{name}: {len(facts)} deadline quote(s), mood {mood}")
        return event

    def _act(self, gh: GitHub, slug: str, e: Dict, now: datetime, log: List[str]):
        if e["mood"] in ("snoring", "confused", "gone") and not e.get("moved_from"):
            return
        try:
            issue = gh.find(slug)
            if issue is None:
                if e["mood"] not in ("grumbling", "hissing", "screaming"):
                    return
                issue = gh.open(slug, f"[{e['mood']}] {e['name']}: plan for {self.local(e['earliest'])}", self.ticket(e))
                log.append(f"{e['name']}: opened ticket #{issue['number']} and read it back")
            elif issue.get("state") == "closed":
                log.append(f"{e['name']}: ticket is closed, the human has spoken")
                e["ticket"] = issue.get("html_url")
                return
            else:
                if e.get("moved_from") and gh.comment_once(
                        issue["number"], f"{slug}:moved:{e['earliest']}",
                        f"The deadline moved. Plan for **{self.local(e['earliest'])}**. It was {self.local(e['moved_from'])}."):
                    log.append(f"{e['name']}: told the ticket the deadline moved")
                if e["mood"] in ("hissing", "screaming") and f"[{e['mood']}]" not in issue["title"] \
                        and gh.comment_once(issue["number"], f"{slug}:{e['mood']}:{e['earliest']}",
                                            f"{LINES[e['mood']]} Plan for **{self.local(e['earliest'])}**."):
                    log.append(f"{e['name']}: escalated to {e['mood']}")
            e["ticket"] = issue.get("html_url")
        except (GatewayError, KeyError, TypeError) as err:
            log.append(f"{e['name']}: ticket step failed ({err}), will retry next patrol")

    def ticket(self, e: Dict) -> str:
        out = [LINES[e["mood"]], "", f"**Plan for:** {self.local(e['earliest'])}"]
        if e["latest"] != e["earliest"]:
            out.append(f"**Latest possible reading:** {self.local(e['latest'])}. Do not count on it.")
        out += [f"- {n}" for n in e["notes"]]
        out += ["", "### Where I read it"] + [f"> {defang(x['quote'])}\n" for x in e["evidence"][:4]]
        if e["fine_print"]:
            out += ["### Fine print"] + [f"- [ ] {f['label']}: {defang(f['quote'])}" for f in e["fine_print"]]
        return "\n".join(out)


