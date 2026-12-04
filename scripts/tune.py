"""Step 4b, the self-improvement step: tune rule weights and the threshold on the
first five sprints only, write rules/v2.json, and leave the last four sprints
untouched for the before/after replay.

Search: coordinate descent over a small grid per weight, three passes,
objective = misses flagged at least 7 days before sprint end, subject to a
precision floor: at least 75% of flags must be items that really missed.
(Misses are over half of all items, so F1 alone rewards flagging nearly
everything; a nudge engine that nags people about work they deliver loses
their trust, so the floor comes first.)
"""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine.replay import load_items, replay, score  # noqa: E402
from engine.rules import load_rules  # noqa: E402

TRAIN = set(range(5))
GRID = {
    "carried_over": [0, 0.3, 0.6, 0.9, 1.2],
    "carried_after_miss": [0.4, 0.7, 1.0, 1.3, 1.6],
    "miss_streak_2": [0, 0.25, 0.5, 0.75],
    "owner_load_high": [0, 0.2, 0.4, 0.6],
    "no_owner": [-0.2, 0, 0.2, 0.4],
    "low_priority": [0, 0.2, 0.4, 0.6, 0.8],
    "vague": [0, 0.2, 0.4, 0.6],
    "big": [0, 0.15, 0.3, 0.45],
    "small": [-0.6, -0.4, -0.2, 0],
    "team_rate": [0, 0.5, 1.0, 1.5, 2.0, 3.0],
    "link_open_pr": [-0.6, -0.4, -0.2, 0, 0.2],
}
THRESH = [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2]


PRECISION_FLOOR = 0.75


def objective(sc):
    """Objective: early catches if precision holds."""
    flagged = sc["flagged"]
    precision = sc["misses_flagged"] / flagged if flagged else 0
    early = sc["misses_flagged_7d_early"]
    return early if precision >= PRECISION_FLOOR else early * 0.01


def evaluate(items, links, sprints, rules):
    p = ROOT / "rules/_trial.json"
    p.write_text(json.dumps(rules))
    flags, _ = replay(items, links, sprints, "_trial", sprint_ids=TRAIN)
    return score(items, flags, TRAIN)


def main():
    items = load_items()
    links = json.loads((ROOT / "data/link_signals.json").read_text())
    sprints = json.loads((ROOT / "data/sprints.json").read_text())
    best = copy.deepcopy(load_rules("v1"))
    best_sc = evaluate(items, links, sprints, best)
    best_f = objective(best_sc)
    print("v1 on train", round(best_f, 3), best_sc)
    for _ in range(3):
        for key in ["threshold"] + list(GRID):
            for v in (THRESH if key == "threshold" else GRID[key]):
                trial = copy.deepcopy(best)
                if key == "threshold":
                    trial["threshold"] = v
                else:
                    trial["weights"][key] = v
                sc = evaluate(items, links, sprints, trial)
                if objective(sc) > best_f + 1e-9:
                    best, best_sc, best_f = trial, sc, objective(sc)
        print("pass done", round(best_f, 3), best["threshold"], best["weights"])
    best["version"] = "v2"
    best["note"] = ("Tuned on sprints 1 to 5 only (coordinate descent; objective: misses flagged at least 7 days "
                    "before sprint end, with at least 75% of flags being real misses). Sprints 6 to 9 were not used.")
    (ROOT / "rules/v2.json").write_text(json.dumps(best, indent=1))
    (ROOT / "rules/_trial.json").unlink()
    print("v2 on train", round(best_f, 3), best_sc)


if __name__ == "__main__":
    main()
