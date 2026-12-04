# Sprint commitment engine

An engine that owns one outcome for an engineering org: more of each team's sprint plan delivered by sprint end. When a team posts its sprint plan, it scores every planned item for risk, drafts a short, kind nudge to the owner when an item looks at risk, and logs every action against an approval policy. It starts in shadow mode: it drafts and logs, and sends nothing.

Demo page: https://pranavgudise.dev/sprint-commitment-engine/

## What it was tested on

PostHog plans in public. Every two weeks there is one GitHub issue per sprint, and each small team posts one comment with its retro for the last sprint and its plan for this one. This repo replays nine finished sprints plus the one now running (July 27 to December 11, 2026): 2,376 planned items across 26 teams. PostHog plans ambitiously, and slips there are normal re-planning, not failures; this tests the engine, not the teams.

The engine is a plan-time risk check, replayed on a simulated clock. When a team posts its plan, it scores each item from what was public at that moment, and its flags are scored against what the team's retro said two weeks later. It also checks again on day 7 of the sprint, but that check only learns about linked pull requests and issues, and it flagged nothing.

A miss is an item the next retro marks slipped, partly done or won't complete. Items with no clear outcome (unknown, or no retro yet) are left out.

## Results

At plan time, simple rules flagged 101 items in four held-out sprints and 70 really missed (69% against a 49% base rate). Recall is about one in five: 70 of the 340 items that missed were flagged. Those hand-set rules (v1) are what the engine runs, in shadow mode.

Sprints 6 to 9 were held out. Of 690 items there with a clear outcome, 340 were misses (49%).

| Held-out sprints 6 to 9 | Flags | Real misses among flags | Precision | Recall | Recall without "won't complete" | False alarms |
|---|---|---|---|---|---|---|
| Random, at the base rate | | | 49% | | | |
| One line: carried over after a miss | 70 | 48 | 69% | 14% | | 22 |
| **v1, set by hand (in production)** | 101 | 70 | 69% | 21% | 20% | 31 |
| v2, tuned on sprints 1 to 5 (not shipped) | 205 | 126 | 61% | 37% | 36% | 79 |

The replay did its job on the tuning step. Tuning on sprints 1 to 5 found weights that held a 75% precision floor there (76%). On the held-out sprints they caught 56 more misses than v1 but were right only 61% of the time, and the 104 flags v1 did not raise were right 54% of the time: barely better than the 49% base rate. So v2 stays out of production and the engine stays in shadow mode on v1. Tuning also flipped the open pull request weight to +0.2. On sprints 1 to 5 that pushed a few borderline items over the line without breaking the floor, but items with an open pull request at plan time missed less often than others, so the flip looks like overfitting.

Every flag fires when the plan is posted, often before the sprint starts, so the median warning (14 days before sprint end) can be longer than the sprint itself. 94 items came back after missing, two or more sprints in a row; the longest ran five sprints.

## How it works

1. **Parse** (`engine/parse.py`, `scripts/build_data.py`). Split each team comment into retro and plan; read status markers (green circle, tick, red circle, checkbox) from the retro. Quarterly goals, legends, support rota lines and time-off notes are not commitments and are dropped.
2. **Match** (`engine/match.py`, `scripts/match_model.py`). Match each plan item to its retro line by text similarity. 534 items whose retro was prose went to Claude in one Message Batches run with a cached system prompt; it returns delivered, partly done, slipped, won't complete or unknown, with a one line reason.
3. **Signals** (`engine/rules.py`, `scripts/fetch_signals.py`). Carried over, missed last sprint, items held by the same owner, vague or very large wording, the team's earlier miss rate, and the state of linked pull requests and issues (read with `gh api`).
4. **Replay** (`engine/clock.py`, `engine/replay.py`). One event queue for plan posted, pull request opened or merged, issue closed, the day 7 check and sprint end. `now()` returns the simulated time. Tests make sure a pull request merged later cannot count as done earlier, and that no item is flagged before its plan is posted.
5. **Act under policy** (`policy.yml`, `scripts/draft_nudges.py`). Flags and drafted nudges go to `runs/actions.jsonl`, the action log of the latest replay (the engine only appends to it during a run; a new replay starts it again). Nudges are drafted for the sprint now running, from the rules named in `policy.yml` (v1), at most one per owner. Sending a message needs a person's approval; posting in public threads is not allowed.
6. **Score and tune** (`scripts/tune.py`, `scripts/run_replay.py`). Coordinate descent over the rule weights on sprints 1 to 5 only, then both rule sets replayed on sprints 6 to 9 against two baselines.
7. **Scout** (`scout/scout.py`). Runs after the replay. One Claude call turns the extracted facts, the public handbook pages on sprints and planning, and past cases from the replay into an onboarding pack for a first customer meeting (`scout/onboarding_pack.md`): systems map, teams, what counts as a commitment, past cases to replay, a draft approval policy and the goal metric. Handbook quotes are checked against the page text, and any not found are removed. Its draft policy is a proposal for the customer and differs from the engine's own `policy.yml`.

## Privacy

Results are by team and item only. No person is scored or ranked. People's first names and initials, and any clause about someone being away, on leave or unwell, are removed from all public text (`engine/privacy.py`). Names are matched as a pattern against a first-name list with a hand-built allowlist of product and tool words (a few more hand-found terms live in `private/`), and a test scans `data/`, `runs/`, `scout/` and the page with the same scrub. Nudges show the owner as `@owner`; GitHub handles and raw comment text stay in `private/`, which is not committed. Only derived data is committed: item text, team, status and the reason.

## Run it yourself

Python 3.12.

```
pip install -r requirements.txt
python scripts/run_replay.py               # replay v1 and v2 on the recorded data, no API key needed
python scripts/draft_nudges.py --log-only  # put the recorded nudge drafts back in the action log (no API key needed)
pytest -q
python scripts/build_demo.py      # rebuild docs/index.html
```

Rebuilding the data from scratch needs the GitHub CLI (`scripts/fetch_signals.py`, `scripts/fetch_handbook.sh`) and an Anthropic API key for the two model steps (`scripts/match_model.py`, `scripts/draft_nudges.py`, `scout/scout.py`). All model calls use the Message Batches API; this build spent $1.82 in total (`runs/usage.jsonl`).
