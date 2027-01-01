import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import fake_gateway  # noqa: E402
from goblin import agent as A  # noqa: E402
from goblin import facts as F  # noqa: E402
from goblin import gateway as G  # noqa: E402
from goblin.clock import parse_deadline, reconcile  # noqa: E402
from goblin.web import make_server  # noqa: E402

NOW = datetime(2026, 12, 28, 7, tzinfo=timezone.utc)


def P(s, now=NOW):
    return parse_deadline(s, now)


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M")


class Clock(unittest.TestCase):
    def check(self, text, lo, hi=None):
        d = P(text)
        self.assertEqual((iso(d.earliest), iso(d.latest)), (lo, hi or lo), text)
        return d

    def test_midnight_has_two_readings(self):
        d = self.check("Submit before midnight PST on Friday, January 1.", "2027-01-01T08:00", "2027-01-02T08:00")
        self.assertIn("midnight", d.notes[0])

    def test_common_forms(self):
        self.check("Due by 11:59 PM Pacific on January 1", "2027-01-02T07:59")
        self.check("closes 2027-02-10 16:00 UTC", "2027-02-10T16:00")
        self.check("due 5 March 2027 at noon ET", "2027-03-05T17:00")
        self.check("due July 4, 2027 5pm PT", "2027-07-05T00:00")
        self.check("due January 9, 12 am SGT", "2027-01-08T16:00")
        self.check("due January 9, 23:59 AoE", "2027-01-10T11:59")

    def test_contested_zone_and_missing_zone(self):
        d = self.check("closes 5pm CST on 30 December 2026", "2026-12-30T09:00", "2026-12-30T23:00")
        self.assertIn("CST", d.notes[0])
        self.assertEqual(len(P("due January 9").notes), 2)

    def test_range_and_open_close_pick_the_closing_date(self):
        self.check("Entries open December 26 and close January 5 at 10:00 UTC", "2027-01-05T10:00")
        self.check("Starting Dec 26th, send it before 10:00 UTC on Friday, January 1", "2027-01-01T10:00")

    def test_weekday_picks_year_and_mismatch_is_flagged(self):
        self.assertEqual(P("due Friday, January 1, 10:00 UTC").earliest.year, 2027)
        self.assertIn("weekday", P("due Monday, January 4, 2028, 10:00 UTC").notes[0])

    def test_nonsense_is_refused(self):
        for s in ("due soon", "due February 31, 2027", "due January 3, 77 pm UTC"):
            self.assertIsNone(P(s), s)

    def test_reconcile(self):
        vague, exact = P("before midnight PST on January 1"), P("by 11:59 PM Pacific on January 1")
        self.assertEqual(iso(reconcile([vague, exact]).earliest), "2027-01-02T07:59")
        clash = reconcile([exact, P("by 11:59 PM Pacific on January 5")])
        self.assertIn("SOURCES DISAGREE", clash.notes)
        self.assertEqual(clash.earliest, exact.earliest)


class Facts(unittest.TestCase):
    def test_scripts_ignored_and_winner_dates_ignored(self):
        t = F.html_to_text((ROOT / "fixtures/snowglobe.html").read_text())
        self.assertNotIn("March", t)
        got = F.deadline_facts(t, NOW, "x")
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["deadline"].latest.day, 4)

    def test_quote_must_exist(self):
        self.assertTrue(F.quote_is_real("due by  January 3", "It is due by January 3."))
        self.assertFalse(F.quote_is_real("due by January 30", "It is due by January 3."))

    def test_defang(self):
        s = G.defang("@everyone <img> [x](https://evil.test) #1 `rm`")
        for bad in ("@everyone", "<img", "https://", "#1", "[x]("):
            self.assertNotIn(bad, s)

    def test_fetch_limits(self):
        for u in ("http://sprite.internal/v1", "file:///etc/passwd", "fixture:../README.md"):
            with self.assertRaises(G.GatewayError):
                G.fetch_page(u, ROOT)


class Loop(unittest.TestCase):
    def setUp(self):
        self.gw = fake_gateway.make()
        threading.Thread(target=self.gw.serve_forever, daemon=True).start()
        self.tmp = tempfile.TemporaryDirectory()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GOBLIN_")}
        env.update(GOBLIN_REPO="demo/tickets", GOBLIN_NOW="2026-12-28T07:00:00Z")
        for p in (mock.patch.dict(os.environ, env, clear=True),
                  mock.patch.object(G, "GATEWAY", f"http://127.0.0.1:{self.gw.server_address[1]}/v1/gateway")):
            p.start()
            self.addCleanup(p.stop)
        self.agent = A.Agent(Path(self.tmp.name), ROOT / "fixtures/watchlist.json")

    def tearDown(self):
        self.gw.shutdown()
        self.gw.server_close()
        self.tmp.cleanup()

    def writes(self):
        return [r for r in self.gw.seen if r["method"] == "POST" and "/github/" in r["path"]]

    def test_full_life_of_a_ticket(self):
        s = self.agent.patrol(act=True)
        self.assertEqual(s["events"]["snowglobe-jam"]["mood"], "snoring")
        self.assertEqual(s["events"]["mystery-mitten-prize"]["mood"], "confused")
        self.assertEqual(len(self.gw.issues), 1)  # only the tinsel one is close
        body = self.gw.issues[0]["body"]
        self.assertNotIn("everyone", body)
        self.agent.patrol(act=True)
        self.assertEqual(len(self.writes()), 1)  # idempotent
        self.agent.state_file.unlink()
        self.agent.patrol(act=True)
        self.assertEqual(len(self.writes()), 1)  # even with memory wiped
        for _ in range(2):
            os.environ["GOBLIN_NOW"] = "2026-12-30T05:00:00Z"
            s = self.agent.patrol(act=True)
        self.assertEqual(s["events"]["tinsel-bounty"]["mood"], "screaming")
        self.assertEqual(len(self.gw.issues), 1)
        self.assertEqual(len(self.gw.comments[1]), 1)
        self.gw.issues[0]["state"] = "closed"
        n = len(self.writes())
        os.environ["GOBLIN_NOW"] = "2026-12-30T10:00:00Z"
        self.assertEqual(self.agent.patrol(act=True)["events"]["tinsel-bounty"]["mood"], "screaming")
        self.assertEqual(len(self.writes()), n)
        self.assertTrue(all(r["auth"] is None for r in self.gw.seen))

    def test_without_act_nothing_is_written(self):
        self.agent.patrol(act=False)
        self.assertEqual(self.writes(), [])

    def test_denied_connector_is_reported_not_fatal(self):
        self.gw.control["fail"] = True
        s = self.agent.patrol(act=True)
        self.assertTrue(any("no tickets were filed" in x["line"] for x in s["log"]))

    def test_exit_code_tells_the_schedule_about_ticket_trouble(self):
        from goblin import __main__ as cli
        os.environ.update(GOBLIN_DATA=self.tmp.name, GOBLIN_WATCHLIST=str(ROOT / "fixtures/watchlist.json"))
        for args, broken, want in ((["patrol", "--act"], 1, 3), (["patrol", "--act"], 0, 0),
                                   (["patrol", "--act", "--json"], 1, 3), (["patrol"], 1, 0)):
            self.gw.control["break"] = broken
            code = 0
            with mock.patch.object(sys, "argv", ["goblin", *args]), mock.patch("builtins.print"):
                try:
                    cli.main()
                except SystemExit as e:
                    code = e.code
            self.assertEqual(code, want, args)

    def test_vanished_page_keeps_deadline(self):
        first = self.agent.patrol()["events"]["tinsel-bounty"]["earliest"]
        with mock.patch.object(A, "fetch_page", side_effect=G.GatewayError("down")):
            e = self.agent.patrol()["events"]["tinsel-bounty"]
        self.assertEqual(e["earliest"], first)
        self.assertIn("unreachable", e["stale"])

    def test_moved_deadline_comments_once(self):
        self.agent.patrol(act=True)
        real = A.fetch_page
        moved = lambda u, r: real(u, r).replace("30 December", "29 December")
        with mock.patch.object(A, "fetch_page", side_effect=moved):
            self.agent.patrol(act=True)
            self.agent.patrol(act=True)
        self.assertEqual(sum("moved" in c["body"] for c in self.gw.comments[1]), 1)

    def test_model_cannot_invent_a_deadline(self):
        os.environ["GOBLIN_MODEL"] = "fake/model"
        self.gw.control["quotes"] = ["Submissions close in July, at 5pm UTC on July 9, 2027."]
        s = self.agent.patrol()
        self.assertEqual(s["brain"], "fake/model")
        self.assertNotIn("July", json.dumps(s["events"]))
        self.assertTrue(any("made up" in x["line"] for x in s["log"]))

    def test_web(self):
        srv = make_server(self.agent, "127.0.0.1", 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        post = lambda: urllib.request.urlopen(urllib.request.Request(base + "/poke", data=b"", method="POST"))
        self.assertEqual(post().status, 200)
        with self.assertRaises(urllib.error.HTTPError) as e:
            post()
        self.assertEqual(e.exception.code, 429)
        e.exception.close()
        with urllib.request.urlopen(base + "/api/state") as r:
            state = json.load(r)
        self.assertEqual(len(state["events"]), 3)
        self.assertNotIn("ticket", state["events"]["tinsel-bounty"])
        self.assertEqual(self.writes(), [])


if __name__ == "__main__":
    unittest.main()
