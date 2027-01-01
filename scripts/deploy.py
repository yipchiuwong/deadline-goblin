#!/usr/bin/env python3
"""Deployment dry run. It prints the plan and checks this folder.

It never runs the real `fly`: copy the commands yourself when you are ready.
`--simulate` runs the same plan, but only against scripts/sim/fly.

    python3 scripts/deploy.py --org ORG --owner OWNER --tickets TICKETS
"""
import argparse
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME, HOME = "goblin", "/home/sprite"
IN_APP = f". {HOME}/goblin.env; cd {HOME}/goblin; "
SPRITE_ONLY = {  # flags documented for each command, read 28 December 2026
    "create": {"-o", "--skip-console"}, "spend-limit set": {"-o"}, "spend-limit": {"-o"},
    "connectors find": {"-o", "-s", "--json"}, "exec": {"-o", "-s", "--timeout"},
    "services register": {"-o", "-s", "--port", "--protocol"},
    "automations create": {"-o", "--cron", "--timezone", "--exec", "--after", "--timeout"},
    "automations run": {"-o"}, "automations get": {"-o", "--json"}, "automations pause": {"-o"},
    "config update": {"-o", "--url-auth"}, "url": {"-o"},
}


def plan(org, owner, tickets, cap="0.40", tz="UTC"):
    fly = lambda *a: ["fly", "sprites", *a]
    inside = lambda *a: fly("exec", "-o", org, "-s", NAME, "--timeout", "5m", "--", *a)
    shell = lambda cmd: inside("/bin/sh", "-c", cmd)
    env = f"export GOBLIN_TZ={tz}\\nexport GOBLIN_REPO={owner}/{tickets}\\n"
    return [
        ("you", "Sign up without a card, `fly auth login`, create both GitHub repos, push the code", None, "Dashboard shows $1 credit and no card"),
        ("run", "Create the Sprite", fly("create", "-o", org, NAME, "--skip-console"), "Command succeeds"),
        ("run", "Cap the spend before anything else", fly("spend-limit", "set", "-o", org, NAME, cap), "Command succeeds"),
        ("run", "Read the cap back", fly("spend-limit", "-o", org, NAME), f"Shows ${cap}. If not, STOP"),
        ("you", f"Add the GitHub connector, turn off 'Allow all sprites', set prefix '{NAME}', limit endpoints (DEPLOY.md, step 3)", None, f"Allowed endpoint is /repos/{owner}/{tickets}/issues*"),
        ("run", "Is the connector allowed here?", fly("connectors", "find", "-o", org, "-s", NAME, "--json", "github"), '"match" is "connected"'),
        ("run", "Fetch the code", inside("git", "clone", f"https://github.com/{owner}/deadline-goblin", f"{HOME}/goblin"), "Folder exists"),
        ("run", "Run the tests on the Sprite", shell(f"cd {HOME}/goblin && python3 -m unittest discover -s tests"), "OK"),
        ("run", "Write settings, no secrets", shell(f"printf '{env}' > {HOME}/goblin.env"), "Command succeeds"),
        ("run", "First patrol", shell(IN_APP + "python3 -m goblin patrol --act"), "Exit code 0. No ticket before 30 Dec 15:59 SGT"),
        ("run", "Start the web page", fly("services", "register", "-o", org, "-s", NAME, "http", "--port", "8080", "--protocol", "http", "--", "/bin/sh", "-c", IN_APP + "exec python3 -m goblin serve --host 0.0.0.0"), "Command succeeds"),
        ("run", "Schedule it", fly("automations", "create", "-o", org, NAME, "patrol", "--cron", "0 */6 * * *", "--timezone", "UTC", "--exec", "--after", "sleep_if_woken", "--timeout", "5m", "--", "/bin/sh", "-c", IN_APP + "python3 -m goblin patrol --act"), "next_run_at is set"),
        ("run", "Run the schedule once", fly("automations", "run", "-o", org, NAME, "patrol"), "Accepted, not finished yet"),
        ("run", "Did it work?", fly("automations", "get", "-o", org, "--json", NAME, "patrol"), "last_exit_code is 0. A 3 means the ticket step failed"),
        ("you", "Decide to make the page public", None, "You are happy with what the page shows"),
        ("run", "Make the page public", fly("config", "update", "-o", org, NAME, "--url-auth", "public"), "Command succeeds"),
        ("run", "Get the short URL", fly("url", "-o", org, NAME), "Opens in a private window, no org name in it"),
    ]


def undocumented(cmd):
    """Flags in our own plan that the docs do not list."""
    words = cmd[2:cmd.index("--")] if "--" in cmd else cmd[2:]
    key = " ".join(words[:2]) if " ".join(words[:2]) in SPRITE_ONLY else words[0]
    return [w for w in words if w.startswith("-") and w not in SPRITE_ONLY.get(key, set())]


def local_checks():
    def ok(name, good, detail=""):
        print(f"  {'PASS' if good else 'FAIL'}  {name}{'  ' + detail if detail else ''}")
        return bool(good)
    files = [p for p in ROOT.rglob("*") if p.is_file() and "__pycache__" not in p.parts
             and ".git" not in p.parts and p.relative_to(ROOT).parts[0] != "data"]
    secret = re.compile(r"gh[pousr]_\w{20,}|github_pat_\w{20,}|sk-[\w-]{20,}|AKIA[A-Z0-9]{16}|-----BEGIN [A-Z ]*PRIVATE KEY|/Users/\w+|FlyV1 \w")
    hits = [str(p.relative_to(ROOT)) for p in files
            if p != Path(__file__).resolve() and secret.search(p.read_text(errors="replace"))]
    env = {k: v for k, v in os.environ.items() if not k.startswith("GOBLIN_")}
    tests = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=ROOT, env=env, capture_output=True, text=True)
    results = [
        ok("Python 3.9 or later", sys.version_info >= (3, 9)),
        ok("files a public repo needs", all((ROOT / f).exists() for f in ("README.md", "LICENSE", ".gitignore", "watchlist.json"))),
        ok("no keys or home folder paths in the code", not hits, ", ".join(hits)),
        ok("no Authorization header is ever sent", '"Authorization"' not in (ROOT / "goblin/gateway.py").read_text()),
        ok("unit tests", tests.returncode == 0, (tests.stderr.strip().splitlines() or ["?"])[-3 if tests.returncode == 0 else -1]),
    ]
    return all(results)


def main():
    p = argparse.ArgumentParser(description="Dry run of the Sprite deployment. Runs nothing remote.")
    p.add_argument("--org", default="ORG")
    p.add_argument("--owner", default="OWNER")
    p.add_argument("--tickets", default="TICKETS")
    p.add_argument("--cap", default="0.40", help="use 0.20 if Regift Radar is deployed too")
    p.add_argument("--tz", default="UTC", help="shown on the PUBLIC page")
    p.add_argument("--simulate", action="store_true", help="run the plan against the fake fly in scripts/sim")
    a = p.parse_args()
    for v in (a.org, a.owner, a.tickets, a.tz):
        if not re.fullmatch(r"[\w.+/-]+", v):
            p.error(f"unexpected characters in {v!r}")
    if not re.fullmatch(r"0\.\d\d", a.cap) or not 0 < float(a.cap) <= 0.40:
        p.error("--cap must be between 0.01 and 0.40")
    steps = plan(a.org, a.owner, a.tickets, a.cap, a.tz)
    bad = [(t, undocumented(c)) for _, t, c, _ in steps if c and undocumented(c)]
    if a.simulate:
        fake = ROOT / "scripts/sim/fly"
        for n, (who, title, cmd, check) in enumerate(steps, 1):
            print(f"[{n:02}] {title}", flush=True)
            if cmd:
                r = subprocess.run([str(fake), *cmd[1:]])
                if r.returncode:
                    sys.exit(f"step {n} failed in the simulation (exit {r.returncode})")
        return
    print("DRY RUN: nothing below is executed.\n\nThis folder:")
    good = local_checks()
    print(f"  {'FAIL' if bad else 'PASS'}  every flag is in the Fly docs  {bad or ''}\n")
    for n, (who, title, cmd, check) in enumerate(steps, 1):
        print(f"[{n:02}] {'[YOU] ' if who == 'you' else ''}{title}")
        if cmd:
            print("     " + shlex.join(cmd))
        print(f"     check: {check}\n")
    if "ORG" in (a.org,) or a.owner == "OWNER":
        print("Placeholders are still in the commands. Pass --org, --owner and --tickets.")
    sys.exit(0 if good and not bad else 1)


if __name__ == "__main__":
    main()
