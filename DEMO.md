# Demo video, ready to record (60 seconds)

## When

All times Singapore. The goblin files its first real ticket for Hack-mas once
the deadline is under 72 hours away, so record **after 30 December 15:59** and
before 1 January 15:59. No simulated clock is needed for the ticket shot.

## Get ready

- 1920x1080, browser zoom 125%, terminal font 20 pt or larger.
- New browser profile: no bookmarks, no avatar, notifications off.
- Crop or blur the GitHub avatar, the org name and any email address.
- Terminal prompt: `PS1='$ '`
- Pause the schedule first, or it may file the ticket before you film it:
  `fly sprites automations pause -o ORG goblin patrol`
- Run one `patrol --act` beforehand to check everything, then **delete that
  ticket** (closing it tells the goblin to stop).
- On the Sprite, before the camera rolls: `. ~/goblin.env; cd ~/goblin; clear`
- The ticket link in shots 4 and 5 contains your GitHub user name. Crop it, or
  accept that it is public anyway, like the code repo.
- After filming: `fly sprites automations resume -o ORG goblin patrol`

For shot 6 only, on your own computer:

```sh
export GOBLIN_DATA=$(mktemp -d) GOBLIN_NOW=2027-01-02T03:00:00Z GOBLIN_TZ=UTC
python3 -m goblin patrol && python3 -m goblin serve --port 8081
```

This makes the goblin scream. The page shows a "Simulated clock" banner. Keep it
in frame. Close that terminal afterwards.

## Shots

| # | Time | Screen | Say |
| - | - | - | - |
| 1 | 0:00-0:08 | LIVE goblin page from the top, lights to countdown | This is the Deadline Goblin. It lives on a Fly Sprite, and yes, it chose that sweater. |
| 2 | 0:08-0:18 | Hack-mas page, cursor on "midnight PST" | Hack-mas closes at midnight on January first. But which midnight? The two readings are a whole day apart. |
| 3 | 0:18-0:29 | LIVE card, scrolled down about 400 px so the "Plan for" time and all "Where I read it" quotes fit in one frame | The goblin reads the website and the entry form. The form gives an exact minute, so now I have one deadline, not two. |
| 4 | 0:29-0:40 | LIVE Sprite terminal: `sprite-env connectors find github \| jq .match`, then `python3 -m goblin patrol --act` | Then it acts. It opens a GitHub ticket through a Sprites connector, so there is no GitHub token on this machine. |
| 5 | 0:40-0:50 | LIVE ticket: title, quote, checkboxes | The fine print becomes a checklist. If the date moves, or time gets short, it comes back and comments. |
| 6 | 0:50-0:60 | Shaking goblin with the simulated clock banner | And in the last six hours, it screams. Close the ticket, and it finally lets you sleep. |

Captions with these exact words: `demo-captions.srt`. No voice? Use the captions
alone with music you have the right to use.

## If something fails on the day

- No ticket appears: check the log line. "No GitHub connector" means the access
  policy or `GOBLIN_GITHUB_BASE` (see DEPLOY.md, step 4).
- "Ticket is closed" in the log: you closed it instead of deleting it.
- Do not swap in the fake gateway for a LIVE shot.

## Check before you publish

- [ ] No name, email, avatar or org name in any frame
- [ ] Shots 1, 3, 4 and 5 are the real Sprite
- [ ] Banner visible in shot 6
- [ ] The time on screen matches the entry form
- [ ] Only `"connected"` is shown from the connector, not its links
- [ ] The schedule is running again

`python3 scripts/check_demo.py` checks timing, captions and on-screen text.
