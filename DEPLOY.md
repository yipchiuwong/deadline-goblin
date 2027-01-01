# Deploying to a Sprite

Commands follow the Fly.io docs as read on 28 December 2026. They have not been
run against a real account yet. Replace `ORG`, `OWNER`, and `TICKETS`.
**[you]** marks steps only the account owner can do.

Print the plan with your own names filled in, and check this folder. It never
runs the real `fly`:

```sh
python3 scripts/deploy.py --org ORG --owner OWNER --tickets TICKETS
```

`./scripts/rehearse.sh` runs that same plan in a container with no network,
against a fake `fly`, gateway and GitHub.

## 1. Account

1. **[you]** Sign up at https://fly.io/app/sign-up?s=hackmas. No card.
2. Install flyctl 0.5.34 or later, then **[you]** approve `fly auth login`.
3. **[you]** Create two GitHub repos: this code (public) and `TICKETS`
   (private is fine). Push the code.

## 2. Sprite, with the cap set first

```sh
fly sprites create -o ORG goblin --skip-console
fly sprites spend-limit set -o ORG goblin 0.40
fly sprites spend-limit -o ORG goblin
```

Stop here if the limit does not show. If you also deploy Regift Radar, use 0.20
for each Sprite instead, because both share the same $1 credit.

## 3. GitHub connector

1. **[you]** Dashboard, Connectors, Add connection, GitHub. Approve the consent screen.
2. Sprite access: turn off "Allow all sprites" first, then set name prefix `goblin`.
3. Narrow it to the ticket repo. Endpoint lists are API only. **[you]** create the
   token and keep it on your own machine, never on the Sprite:

```sh
curl -sS -X PUT "https://api.sprites.dev/v1/oauth/connections/CONNECTION_ID" \
  -H "Authorization: Bearer $SPRITES_TOKEN" \
  -H "Sprites-Api-Version: 2026-12-01" -H "Content-Type: application/json" \
  -d '{"access_policy":{"name_prefix":"goblin","allowed_endpoints":["/repos/OWNER/TICKETS/issues*"]}}'
```

## 4. Install and check

```sh
fly sprites console -o ORG -s goblin
```

Inside the Sprite:

```sh
git clone https://github.com/OWNER/deadline-goblin ~/goblin && cd ~/goblin
python3 -m unittest discover -s tests
sprite-env connectors find github      # "match" must be "connected"
cat > ~/goblin.env <<'ENV'
export GOBLIN_TZ=UTC
export GOBLIN_REPO=OWNER/TICKETS
ENV
. ~/goblin.env && python3 -m goblin patrol --act
```

If the log says no GitHub connector was found while `match` is `connected`, set
`GOBLIN_GITHUB_BASE` in `goblin.env` to the printed `gateway_base_url`.

No ticket appears while the deadline is over 72 hours away. That is correct.
To see one early, set `GOBLIN_NOW` for a single run, then delete `data/`.

## 5. Web page and schedule

Inside the Sprite:

```sh
sprite-env service register http --port 8080 --protocol http -- \
  /bin/sh -c '. /home/sprite/goblin.env; cd /home/sprite/goblin; exec python3 -m goblin serve --host 0.0.0.0'
```

From your machine:

```sh
fly sprites automations create -o ORG goblin patrol \
  --cron '0 */6 * * *' --timezone UTC \
  --exec --after sleep_if_woken --timeout 5m \
  -- /bin/sh -c '. /home/sprite/goblin.env; cd /home/sprite/goblin; python3 -m goblin patrol --act'
fly sprites automations run -o ORG goblin patrol
fly sprites automations get -o ORG goblin patrol
```

`last_exit_code` 0 is good. 3 means the patrol ran but the ticket step did not:
run `patrol --act` by hand and read the log. The goblin tries again next time.

**[you]** Make the page public when ready, then open it in a private window:

```sh
fly sprites config update -o ORG goblin --url-auth public
fly sprites url -o ORG goblin
```

## 6. Red lines on money

- Stay on the no-card $1 credit. It lasts 7 days.
- The spend limit is per Sprite per UTC month. $0.40 for December plus $0.40 for
  January stays under $1. It is checked about every 5 minutes, so it can
  overshoot by a few cents.
- It covers CPU, memory, hot storage and storage traffic. Do not count on it for
  connector usage. The managed OpenRouter connector also needs prepaid credit,
  so leave it off.
- With a card you get $5 a month, but going over moves the account to the
  Developer plan and bills the **whole month from the first cent**.
- One Sprite only. No Machines, no Postgres, no always-on mode.

## 7. After judging

Pause the automation, make the page private, delete the connector and revoke
the GitHub grant. Destroying the Sprite deletes its disk for good.
