"""Step 4: replay every sprint with rules v1 and v2 and write runs/results.json.

Also writes runs/actions.jsonl, the action log of this replay: within a run the
engine only appends to it, and each new replay starts the file again. Results are by team and by item only:
no per-person counts.
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine.replay import load_items, outcome, replay, score  # noqa: E402

TRAIN, TEST, CURRENT = set(range(5)), set(range(5, 9)), 9


def chains(items):
    """Items that missed in two or more sprints in a row (via carry-over links)."""
    by_id = {r["id"]: r for r in items}
    out = []
    for r in items:
        if outcome(r) != "miss":
            continue
        # only start from the latest link of a chain
        if any(x.get("carried_from_id") == r["id"] for x in items if outcome(x) == "miss"):
            continue
        chain, p = [r], by_id.get(r.get("carried_from_id") or "")
        while p and outcome(p) == "miss":
            chain.append(p)
            p = by_id.get(p.get("carried_from_id") or "")
        if len(chain) >= 2:
            out.append({"team": r["team_name"], "sprints": [c["sprint"] + 1 for c in reversed(chain)],
                        "text": r["text"], "statuses": [c["status"] for c in reversed(chain)],
                        "ids": [c["id"] for c in reversed(chain)]})
    return sorted(out, key=lambda c: (-len(c["sprints"]), c["team"]))


def main():
    items = load_items()
    links = json.loads((ROOT / "data/link_signals.json").read_text())
    sprints = json.loads((ROOT / "data/sprints.json").read_text())
    log = ROOT / "runs/actions.jsonl"
    log.unlink(missing_ok=True)
    res = {"sprints": [{"n": i + 1, **s} for i, s in enumerate(sprints)], "rules": {}, "chains": chains(items)}
    all_flags = {}
    for v in ("v1", "v2"):
        flags, _ = replay(items, links, sprints, v, log_path=log)
        all_flags[v] = flags
        res["rules"][v] = {
            "train": score(items, flags, TRAIN),
            "test": score(items, flags, TEST),
            "current_sprint_flags": sum(1 for i in flags if i.startswith(f"s{CURRENT}-")),
            "per_sprint": [score(items, flags, {s}) for s in range(9)],
        }
    # what tuning added: v2 flags that v1 did not raise, on the held-out sprints
    extra = [r for r in items if r["sprint"] in TEST and outcome(r) and r["id"] in all_flags["v2"]
             and r["id"] not in all_flags["v1"]]
    res["rules"]["v2"]["extra_vs_v1"] = {"flagged": len(extra), "misses": sum(outcome(r) == "miss" for r in extra)}
    # baselines on the held-out sprints: a one-line rule, and flagging at random at the base rate
    by_id = {r["id"]: r for r in items}
    one_line = {r["id"]: {"lead_days": 0} for r in items
                if r["carried_over"] and outcome(by_id.get(r.get("carried_from_id") or "", {"status": None})) == "miss"}
    bl = score(items, one_line, TEST)
    t = res["rules"]["v1"]["test"]
    res["baselines"] = {
        "carried_after_miss": {"flagged": bl["flagged"], "misses_flagged": bl["misses_flagged"],
                               "false_alarms": bl["false_alarms"]},
        "random_precision": round(t["misses"] / t["items_with_outcome"], 3),
    }
    # by team: goal metric (kept share) per sprint, plus v2 flags caught
    teams = defaultdict(lambda: defaultdict(lambda: {"items": 0, "kept": 0, "miss": 0, "unknown": 0, "flagged": 0,
                                                     "flagged_miss": 0}))
    for r in items:
        t = teams[r["team_name"]][r["sprint"]]
        t["items"] += 1
        o = outcome(r)
        if o:
            t[o] += 1
        else:
            t["unknown"] += 1
        if r["id"] in all_flags["v2"]:
            t["flagged"] += 1
            t["flagged_miss"] += o == "miss"
    res["teams"] = {k: {str(s + 1): v for s, v in sorted(d.items())} for k, d in sorted(teams.items())}
    # per item, for the demo (no owners)
    res["items"] = []
    for r in items:
        f1, f2 = all_flags["v1"].get(r["id"]), all_flags["v2"].get(r["id"])
        res["items"].append({
            "id": r["id"], "sprint": r["sprint"] + 1, "team": r["team_name"], "text": r["text"],
            "priority": r["priority"], "status": r["status"], "status_source": r["status_source"],
            "reason": r["reason"] or (f"retro line: {r['retro_line']}" if r["retro_line"] else None),
            "carried_over": r["carried_over"], "has_link": bool(r["links"]),
            "v1": f1, "v2": f2,
        })
    totals = defaultdict(int)
    for r in items:
        totals[r["status"]] += 1
    res["status_counts"] = dict(totals)
    res["status_sources"] = {
        "code": sum(r["status_source"] == "code" for r in items),
        "model": sum(r["status_source"] == "model" for r in items),
        "model_unknown": sum(r["status_source"] == "model" and r["status"] == "unknown" for r in items),
    }
    (ROOT / "runs/results.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    for v in ("v1", "v2"):
        print(v, "train", res["rules"][v]["train"])
        print(v, "test ", res["rules"][v]["test"], "current flags", res["rules"][v]["current_sprint_flags"])
    print("chains (2+ sprints missed in a row):", len(res["chains"]))


if __name__ == "__main__":
    main()
