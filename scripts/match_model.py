"""Step 2: plan items that code could not match to a marked retro line go to the model.

One request per team and sprint: the team's retro text plus its unmatched plan
items. The cached system prompt holds the status rules. Each item comes back
as kept / partial / slipped / dropped / unknown with a one-line reason.
Run once; --retry re-sends only requests that failed to parse.
"""
import argparse
import re
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine.llm import params, run_batch  # noqa: E402

SYSTEM = """You read a software team's sprint retro and decide what happened to items from that team's sprint plan.

Each team in a public engineering organisation posts a plan at the start of a two-week sprint and, at the start of the next sprint, a retro of what happened. Retros are informal markdown. Teams mark status in different ways: coloured circles, check marks, checkboxes, words such as "done", "shipped", "carried over", "blocked", or a narrative paragraph. Some retros list merged pull requests instead of statuses.

For every plan item you are given, return exactly one status:

- kept: the retro says the item was finished, shipped, merged, released, decided or otherwise delivered in this sprint. A green circle, a check mark, a ticked checkbox or the words done, shipped, landed, finished, completed, released or live count as kept. If the item was a decision, research or a write-up and the retro says it was decided, written or presented, that is kept.
- partial: the retro says part of the item was delivered and part was not (for example some sub-points ticked and others still open, or "first half done").
- slipped: the retro says the item was started but not finished, is still in progress, is carried over to the next sprint, was blocked, or was not started but is still wanted. A yellow circle, a white circle, an unticked checkbox, "in progress", "WIP", "carry over", "next sprint" or "blocked" count as slipped.
- dropped: the retro says the item was deliberately not done and will not be pursued now: won't do, abandoned, deprioritised, descoped, cancelled, a red circle or a cross.
- unknown: the retro does not mention the item clearly enough to tell. Use unknown rather than guessing. A retro that lists merged pull requests whose titles plainly match the item counts as kept; a vague thematic overlap is not enough.

Rules:
- Judge only from the retro text given. Do not use outside knowledge and do not assume an unmentioned item was done.
- Match on meaning, not exact wording: teams often rephrase an item in the retro. The plan item and the retro line should be about the same piece of work.
- When the retro mentions the item several times with different statuses, use the latest or most specific one.
- When one retro line covers several plan items, it can apply to each of them.
- The reason is one short sentence (at most 25 words) that quotes or paraphrases the retro evidence. Do not name people in the reason.
- Return one entry per given item id, using the ids exactly as given."""

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["items"],
    "properties": {"items": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "status", "reason"],
        "properties": {
            "id": {"type": "string"},
            "status": {"type": "string", "enum": ["kept", "partial", "slipped", "dropped", "unknown"]},
            "reason": {"type": "string"},
        }}}},
}


def cid_of(team, sprint):
    return re.sub(r"[^a-zA-Z0-9_-]", "_", f"{team.replace('&', 'and')}__s{sprint}")[:64]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--retry", action="store_true", help="re-send only the groups that failed last time")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    rows = [json.loads(x) for x in (ROOT / "data/commitments.jsonl").read_text().splitlines()]
    retro = {(r["team"], r["sprint"]): r["retro_text"] for r in
             (json.loads(x) for x in (ROOT / "private/retro_sections.jsonl").read_text().splitlines())}
    out_path = ROOT / "data/model_matches.json"
    done = json.loads(out_path.read_text()) if out_path.exists() else {"items": {}, "failed_groups": []}

    groups = defaultdict(list)
    for r in rows:
        if r["has_retro"] and not r["code_status"] and (r["team"], r["sprint"]) in retro:
            groups[(r["team"], r["sprint"])].append(r)
    keys = sorted(groups)
    if a.retry:
        keys = [k for k in keys if f"{k[0]}|{k[1]}" in done["failed_groups"]]
    reqs = []
    for team, sprint in keys:
        items = "\n".join(f"- id {r['id']}: {r['text']}" for r in groups[(team, sprint)])
        user = (f"Team: {team}. Sprint {sprint}.\n\n<retro>\n{retro[(team, sprint)]}\n</retro>\n\n"
                f"Plan items to classify ({len(groups[(team, sprint)])}):\n{items}")
        cid = cid_of(team, sprint)
        reqs.append((cid, params(SYSTEM, user, SCHEMA, effort="medium")))
    n_items = sum(len(groups[k]) for k in keys)
    print(f"{len(reqs)} requests covering {n_items} plan items")
    if a.dry or not reqs:
        return
    cid_to_key = {cid_of(*k): k for k in keys}
    res, failed, usage = run_batch(reqs, "match" + ("-retry" if a.retry else ""))
    failed_groups = set(failed)
    for cid, js in res.items():
        want = {r["id"] for r in groups[cid_to_key[cid]]}
        got = {x["id"]: x for x in js["items"] if x["id"] in want}
        if len(got) < len(want):
            failed_groups.add(cid)
        for i, x in got.items():
            done["items"][i] = {"status": x["status"], "reason": x["reason"]}
    done["failed_groups"] = sorted(f"{cid_to_key[c][0]}|{cid_to_key[c][1]}" for c in failed_groups)
    out_path.write_text(json.dumps(done, indent=1, ensure_ascii=False))
    print("model statuses", len(done["items"]), "failed groups", done["failed_groups"])


if __name__ == "__main__":
    main()
