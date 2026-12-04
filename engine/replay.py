"""Replay past sprints on a simulated clock and score the engine against the retros.

Events, in time order per sprint: a team posts its plan, a linked pull request
opens or merges, a linked issue closes, the day-7 checkpoint, sprint end.
At plan_posted (that team's items) and at day_7 (every open item) the rules
score each item; items at or over the threshold are flagged and a nudge is
queued. Every action goes to an append-only log with its simulated time and
the policy decision (in shadow mode: held, nothing posted).
"""
import json
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import yaml

from .clock import now, replaying, ts
from .rules import load_rules, risk, signals

ROOT = Path(__file__).resolve().parents[1]
MISS = ("slipped", "partial", "dropped")


def load_items():
    rows = [json.loads(x) for x in (ROOT / "data/commitments.jsonl").read_text().splitlines()]
    mm = ROOT / "data/model_matches.json"
    model = json.loads(mm.read_text())["items"] if mm.exists() else {}
    for r in rows:
        if not r["code_status"] and r["id"] in model:
            r["status"] = model[r["id"]]["status"]
            r["status_source"] = "model"
            r["reason"] = model[r["id"]]["reason"]
        if r["status"] is None:
            r["status"] = "no retro" if not r["has_retro"] else "unknown"
    return rows


def outcome(r):
    if r["status"] == "kept":
        return "kept"
    if r["status"] in MISS:
        return "miss"
    return None


class Context:
    def __init__(self, items, links):
        self.by_id = {r["id"]: r for r in items}
        self.links = links
        self._items = items

    def team_rate(self, team, sprint):
        """Share of the team's items that missed, over sprints whose retro is out before this plan."""
        past = [outcome(r) for r in self._items if r["team"] == team and r["sprint"] < sprint and outcome(r)]
        return (sum(o == "miss" for o in past) / len(past)) if len(past) >= 5 else None


def sprint_times(sp):
    start = ts(sp["start"]) + timedelta(hours=9)
    return {"start": start, "day_7": start + timedelta(days=7), "end": ts(sp["end"]) + timedelta(hours=23, minutes=59)}


def replay(items, links, sprints, rules_version, sprint_ids=None, log_path=None):
    """Returns {item_id: first flag record} and the action list."""
    rules = load_rules(rules_version)
    policy = yaml.safe_load((ROOT / "policy.yml").read_text())
    ctx = Context(items, links)
    flags, actions = {}, []

    def log(kind, **kw):
        if "sprint" in kw:
            kw["sprint"] += 1  # 1-based in the log, as on the page
        actions.append({"sim_time": now().isoformat(timespec="minutes"), "action": kind, **kw})

    by_sprint = defaultdict(list)
    for r in items:
        by_sprint[r["sprint"]].append(r)
    # one global queue: a team's next plan is often posted before the last sprint ends
    events, teams_by, times = [], {}, {}
    for si, sp in enumerate(sprints):
        if sprint_ids is not None and si not in sprint_ids:
            continue
        T = times[si] = sprint_times(sp)
        teams = teams_by[si] = defaultdict(list)
        for r in by_sprint[si]:
            teams[r["team"]].append(r)
        for team, rs in teams.items():
            events.append((max(ts(rs[0]["plan_posted_at"]), T["start"] - timedelta(days=7)), 1, "plan_posted", si, team))
        for r in by_sprint[si]:
            for lk in r["links"]:
                x = links.get(f"{lk['repo']}#{lk['number']}")
                if not x or not x.get("found"):
                    continue
                for field, kind in (("created_at", "pr_opened" if x["kind"] == "pr" else None),
                                    ("merged_at", "pr_merged"), ("closed_at", "issue_closed" if x["kind"] == "issue" else None)):
                    if kind and x.get(field) and T["start"] - timedelta(days=7) <= ts(x[field]) <= T["end"]:
                        events.append((ts(x[field]), 0, kind, si, r["id"]))
        events.append((T["day_7"], 2, "day_7", si, None))
        events.append((T["end"], 3, "sprint_end", si, None))
    events.sort(key=lambda e: (e[0], e[1], e[3]))
    with replaying() as set_time:
        for t, _, kind, si, ref in events:
            set_time(t)
            T = times[si]
            if kind == "plan_posted":
                log("plan_posted", sprint=si, team=ref, items=len(teams_by[si][ref]))
                check(teams_by[si][ref], "plan_posted", si, T, rules, ctx, flags, log, policy)
            elif kind == "day_7":
                log("checkpoint", sprint=si, name="day_7")
                # only items whose plan is already posted: a team can post after day 7
                posted = [r for r in by_sprint[si] if ts(r["plan_posted_at"]) <= now()]
                check(posted, "day_7", si, T, rules, ctx, flags, log, policy)
            elif kind == "sprint_end":
                log("sprint_end", sprint=si)
            else:
                log(kind, sprint=si, item=ref)
    if log_path:
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a") as f:  # append-only
            for a in actions:
                f.write(json.dumps({"rules": rules_version, **a}) + "\n")
    return flags, actions


def check(rs, checkpoint, si, T, rules, ctx, flags, log, policy):
    for r in rs:
        if r["id"] in flags:
            continue
        sig = signals(r, ctx)
        if sig["link_done"]:
            continue
        score, reasons = risk(sig, rules)
        if score >= rules["threshold"]:
            lead = (T["end"] - now()).total_seconds() / 86400
            flags[r["id"]] = {"checkpoint": checkpoint, "sim_time": now().isoformat(timespec="minutes"),
                              "score": score, "reasons": reasons, "lead_days": round(lead, 1)}
            log("flag_item", sprint=si, item=r["id"], team=r["team"], score=score, reasons=reasons,
                checkpoint=checkpoint, decision="allowed")
            held = policy["mode"] == "shadow"
            log("draft_nudge", sprint=si, item=r["id"], decision="queued for drafting; shadow mode, not sent" if held else "queued")


def score(items, flags, sprint_ids, early_days=7):
    """Plain counts against the retro outcome. Unknown outcomes are left out."""
    rs = [r for r in items if r["sprint"] in sprint_ids and outcome(r)]
    misses = [r for r in rs if outcome(r) == "miss"]
    kept = [r for r in rs if outcome(r) == "kept"]
    caught = [r for r in misses if r["id"] in flags]
    early = [r for r in caught if flags[r["id"]]["lead_days"] >= early_days]
    false_alarms = [r for r in kept if r["id"] in flags]
    leads = sorted(flags[r["id"]]["lead_days"] for r in caught)
    return {
        "items_with_outcome": len(rs), "misses": len(misses), "kept": len(kept),
        "flagged": len(caught) + len(false_alarms),
        "misses_flagged": len(caught), f"misses_flagged_{early_days}d_early": len(early),
        "false_alarms": len(false_alarms),
        "median_lead_days": leads[len(leads) // 2] if leads else None,
        "dropped_flagged": sum(1 for r in caught if r["status"] == "dropped"),
        "dropped_misses": sum(1 for r in misses if r["status"] == "dropped"),
    }
