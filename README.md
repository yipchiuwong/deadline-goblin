# Deadline Goblin

A personal agent in an ugly holiday sweater. It reads the pages of hackathons
and bounties you care about, works out when they *really* close, and nags you
in GitHub issues until you submit.

Built during Fly.io Hack-mas 2026. It is meant to live on a Fly Sprite.

## Why

"Before midnight PST on Friday" has two readings, 24 hours apart. "5pm CST" is
Chicago or Shanghai. The goblin keeps every reading, plans for the earliest,
and looks for a second source that settles it.

The Hack-mas page is a good example. The site says "midnight PST" and the entry
form gives an exact minute. The goblin reads both and reports one time.

## What one patrol does

1. **Look.** Fetch each page in `watchlist.json`.
2. **Understand.** Collect sentences about closing dates, and fine print such as
   "card required" or "must post in public".
3. **Decide.** Intersect every reading, then pick a mood: snoring, grumbling
   (72 hours), hissing (24 hours), screaming (6 hours).
4. **Act.** Open one GitHub issue per event through the Sprites connector, and
   comment when the mood worsens or the deadline moves. Closing the issue
   tells the goblin to stop.
5. **Check.** Read a new ticket back. Never file the same thing twice, even if
   local memory is wiped.

## Connectors

| Connector | Needed | Used for |
| - | - | - |
| GitHub | yes | opening and escalating tickets |
| OpenRouter | optional | finding deadlines in odd wording, and heckling |

No key is stored on the Sprite and the code never sends an `Authorization`
header.

With a model switched on, the model only *points at* sentences. Code checks
that each sentence is really on the page and does all the clock maths, so an
invented deadline is thrown away. Without a model, rules do the reading.

## Run it

Python 3.9 or newer, nothing to install.

```sh
python3 -m goblin patrol            # read the real pages, write nothing outside
python3 -m goblin serve             # http://127.0.0.1:8080
python3 -m unittest discover -s tests
python3 scripts/deploy.py   # deployment dry run, prints only
./scripts/rehearse.sh      # the whole deployment against fakes, needs Docker
./scripts/demo_local.sh             # fictional events, fake gateway, fake clock
```

| Variable | Meaning |
| - | - |
| `GOBLIN_TZ` | your time zone, such as `Europe/Paris` (default `UTC`) |
| `GOBLIN_REPO` | `owner/name` of the ticket repo |
| `GOBLIN_MODEL` | OpenRouter model id; leave unset for rules only |
| `GOBLIN_LLM_PATH` | path after the OpenRouter gateway URL (default `/chat/completions`) |
| `GOBLIN_NOW` | pretend time for demos; the page shows a banner |

Deploying: see [DEPLOY.md](DEPLOY.md).

## Safety

- Page text is untrusted. It is escaped in tickets, cannot ping anyone, and
  never decides which addresses are fetched.
- The public page can be poked once every two minutes, and a poke never files
  tickets. Ticket links are left out of the public page.
- If a page goes down or its deadline disappears, the last known one is kept
  and marked as old.

## Limits

It reads English dates in static HTML. It does not run page JavaScript, log in
anywhere, or submit anything for you. Always check the official page yourself.
