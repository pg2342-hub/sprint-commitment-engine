"""Risk rules: score an open plan item using only what is known at now().

Every signal is plain code and readable. The weights and the flag threshold
live in a rules file (rules/v1.json, rules/v2.json) so a tuned version can be
replayed against the old one.
"""
import json
import re
from pathlib import Path

from .clock import now, ts

ROOT = Path(__file__).resolve().parents[1]

VAGUE = re.compile(r"\b(explore|exploration|investigate|investigation|research|figure out|look into|think about|"
                   r"potentially|maybe|try|experiment|spike|discovery|rfc|consider|evaluate|plan for|scope)\b|\?", re.I)
BIG = re.compile(r"\b(migrat\w*|rewrite|overhaul|v2|v1 ga|major|all|everything|every|across|rollout|roll out|"
                 r"refactor|platform|end to end|end-to-end|ga)\b", re.I)
SMALL = re.compile(r"\b(fix|bug|typo|bump|small|minor|papercut|tweak|update docs|docs)\b", re.I)


def load_rules(version):
    return json.loads((ROOT / f"rules/{version}.json").read_text())


def signals(item, ctx):
    """Signals for one item at now(). ctx holds links, history and earlier outcomes."""
    t = now()
    s = {}
    s["carried_over"] = bool(item["carried_over"])
    prev = ctx.by_id.get(item.get("carried_from_id") or "")
    s["carried_after_miss"] = bool(prev and prev.get("status") in ("slipped", "partial", "dropped"))
    streak, p = 0, prev
    while p and p.get("status") in ("slipped", "partial", "dropped"):
        streak += 1
        p = ctx.by_id.get(p.get("carried_from_id") or "")
    s["miss_streak"] = streak
    s["owner_load"] = item.get("owner_load", 0)
    s["no_owner"] = item.get("owner_count", 0) == 0
    s["low_priority"] = item["priority"] in ("low", "stretch")
    s["vague"] = bool(VAGUE.search(item["text"]))
    s["big"] = bool(BIG.search(item["text"]))
    s["small"] = bool(SMALL.search(item["text"]))
    s["team_miss_rate"] = ctx.team_rate(item["team"], item["sprint"])
    links = [ctx.links.get(f"{lk['repo']}#{lk['number']}") for lk in item["links"]]
    links = [x for x in links if x and x.get("found")]
    s["has_link"] = bool(links)
    s["link_done"] = any((x.get("merged_at") and ts(x["merged_at"]) <= t)
                         or (x["kind"] == "issue" and x.get("closed_at") and ts(x["closed_at"]) <= t) for x in links)
    s["link_open_pr"] = any(x["kind"] == "pr" and ts(x["created_at"]) <= t and not (x.get("merged_at") and ts(x["merged_at"]) <= t)
                            for x in links)
    return s


def risk(sig, rules):
    """Weighted sum of signals; returns (score, reasons in plain words)."""
    w = rules["weights"]
    parts = []
    if sig["carried_after_miss"]:
        parts.append((w["carried_after_miss"], "carried over after it missed last sprint"))
    elif sig["carried_over"]:
        parts.append((w["carried_over"], "carried over from last sprint"))
    if sig["miss_streak"] >= 2:
        parts.append((w["miss_streak_2"], f"slipped {sig['miss_streak']} sprints in a row"))
    if sig["owner_load"] >= rules["owner_load_high"]:
        parts.append((w["owner_load_high"], f"owner has {sig['owner_load']} items this sprint"))
    if sig["no_owner"]:
        parts.append((w["no_owner"], "no owner named"))
    if sig["low_priority"]:
        parts.append((w["low_priority"], "low priority or stretch"))
    if sig["vague"]:
        parts.append((w["vague"], "open-ended wording (explore, investigate, RFC)"))
    if sig["big"]:
        parts.append((w["big"], "large scope wording (such as migrate, rewrite, GA, platform)"))
    if sig["small"]:
        parts.append((w["small"], "small, concrete fix"))
    if sig["team_miss_rate"] is not None:
        bump = w["team_rate"] * (sig["team_miss_rate"] - 0.5)
        if abs(bump) >= 0.05:
            parts.append((round(bump, 2), f"team missed {round(100 * sig['team_miss_rate'])}% of earlier items"))
    if sig["link_done"]:
        parts.append((w["link_done"], "linked work already merged or closed"))
    elif sig["link_open_pr"]:
        parts.append((w["link_open_pr"], "linked pull request open, not merged"))
    score = round(sum(p for p, _ in parts), 3)
    reasons = [r for p, r in sorted(parts, key=lambda x: -x[0]) if p > 0]
    return score, reasons
