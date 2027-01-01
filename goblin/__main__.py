import argparse
import json
import sys

from .agent import Agent


def main():
    p = argparse.ArgumentParser(prog="goblin", description="An ugly-sweater agent that reads the fine print.")
    sub = p.add_subparsers(dest="cmd", required=True)
    one = sub.add_parser("patrol", help="read every page once")
    one.add_argument("--act", action="store_true", help="file and escalate tickets through the GitHub connector")
    one.add_argument("--json", action="store_true")
    web = sub.add_parser("serve", help="the sweater")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8080)
    a = p.parse_args()
    agent = Agent()
    if a.cmd == "serve":
        from .web import serve
        return serve(agent, a.host, a.port)
    s = agent.patrol(act=a.act)
    fresh = [x["line"] for x in s["log"][:s["fresh"]]]
    if a.json:
        print(json.dumps(s, indent=2))
    else:
        show(agent, s, fresh)
    # The schedule only shows an exit code, so a ticket problem must not look like success.
    if a.act and any("ticket step failed" in x or x.startswith("no GitHub connector") for x in fresh):
        sys.exit(3)


def show(agent, s, fresh):
    for e in s["events"].values():
        print(f"\n{e['name']}  [{e['mood']}]  {e['line']}")
        if e["earliest"]:
            print("  plan for:", agent.local(e["earliest"]))
            if e["latest"] != e["earliest"]:
                print("  latest reading:", agent.local(e["latest"]))
        for n in e["notes"]:
            print("  -", n)
        for f in e["fine_print"]:
            print("  !", f["label"])
        if e["ticket"]:
            print("  ticket:", e["ticket"])
    print()
    for line in fresh:
        print("log:", line)


if __name__ == "__main__":
    main()
