"""Step 4c: Claude drafts a short, kind nudge for flagged items (Batches, cached prompt).

Covers flags from the rules in production (policy.yml, v1) in the sprint now running (sprint 10): that is where a
nudge can still change the outcome. Policy: at most one nudge per owner per sprint, so each owner gets the
nudge for their highest-risk item and the rest stay on the team's at-risk list.
In shadow mode every draft is logged and nothing is sent.
"""
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine.llm import params, run_batch  # noqa: E402
from engine.privacy import public_text  # noqa: E402

CURRENT = 10  # 1-based sprint number of the sprint now running
RULES = "v1"  # set from policy.yml

SYSTEM = """You draft short private nudges from an internal planning assistant to an engineer at a software company.

Context: each team posts a two-week sprint plan in a public GitHub issue. The assistant reads those plans on a schedule and, when an item looks at risk of not landing by the end of the sprint, it drafts a direct message to the item's owner. A person on the team reviews every draft before anything is sent.

Write the nudge so that it:
- Opens with the owner's GitHub handle exactly as given (for example "@octocat"), then one friendly sentence naming the item in plain words.
- Says in one sentence why the item might be at risk, using only the reasons given. Never invent facts, dates, numbers, blockers or people. If the reason is that the item came back from an earlier sprint, say so gently.
- Offers one or two concrete, low-effort options, such as splitting it into a smaller first step, moving it to next sprint now so the plan stays honest, or flagging a blocker in the team channel. Frame them as choices, not instructions.
- Is warm, respectful and brief: 35 to 70 words, plain text, no emoji, no exclamation marks, no blame, no mention of scores, rules, models or other people's work.
- Never suggests the person is slow or underperforming. Sprints slip for good reasons; the point is to help the plan reflect reality early.

Return the nudge text only in the message field."""

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["message"],
          "properties": {"message": {"type": "string"}}}


def main():
    res = json.loads((ROOT / "runs/results.json").read_text())
    policy = yaml.safe_load((ROOT / "policy.yml").read_text())
    sprints = res["sprints"]
    global RULES
    RULES = policy.get("rules", "v1")
    op = ROOT / "private/owners.json"
    if not op.exists():
        if "--log-only" in sys.argv:
            return log_recorded(res, policy)
        sys.exit("private/owners.json is missing: drafting needs the private owner handles")
    owners = json.loads(op.read_text())
    pick, held = {}, []
    for it in res["items"]:
        f = it[RULES]
        if not f or it["sprint"] != CURRENT:
            continue
        handles = owners.get(it["id"], [])
        if not handles:
            held.append((it, None, "no owner named; stays on the team's at-risk list"))
            continue
        for h in handles:
            k = (it["sprint"], h)
            if k not in pick or f["score"] > pick[k][1]["score"]:
                if k in pick:
                    held.append((pick[k][0], h, "owner already has a nudge this sprint"))
                pick[k] = (it, f)
            else:
                held.append((it, h, "owner already has a nudge this sprint"))
    reqs, meta = [], {}
    for (sprint, h), (it, f) in sorted(pick.items(), key=lambda x: (x[0][0], x[1][0]["id"], x[0][1])):
        sp = sprints[sprint - 1]
        when = "when the plan was posted" if f["checkpoint"] == "plan_posted" else "at the day 7 check"
        user = (f"Owner handle: @{h}\nTeam: {it['team']}\nSprint: {sp['start']} to {sp['end']}\n"
                f"Plan item: {it['text']}\nFlagged {when}. Reasons: {'; '.join(f['reasons'])}.")
        cid = f"n{sprint}_{it['id'][-12:]}_{abs(hash(h)) % 10**6}".replace(".", "_")
        cid = "".join(c if c.isalnum() or c in "_-" else "_" for c in cid)[:64]
        reqs.append((cid, params(SYSTEM, user, SCHEMA, effort="low", max_tokens=4000)))
        meta[cid] = {"item": it["id"], "sprint": sprint, "team": it["team"], "text": it["text"], "handle": h,
                     "checkpoint": f["checkpoint"], "sim_time": f["sim_time"], "reasons": f["reasons"],
                     "lead_days": f["lead_days"], "status": it["status"]}
    print(f"{len(reqs)} nudges to draft; {len(held)} flags held without a nudge")
    if "--dry" in sys.argv:
        return
    if "--log-only" in sys.argv:
        # after a replay rewrite: log the drafts already made, no API calls
        done = {(n["item"], n["sprint"]) for n in json.loads((ROOT / "runs/nudges.json").read_text())}
        nudges = [n for n in json.loads((ROOT / "runs/nudges.json").read_text()) if (n["item"], n["sprint"]) in
                  {(m["item"], m["sprint"]) for m in meta.values()}]
        for n in nudges:
            n["text"], n["nudge"] = public_text(n["text"]), public_text(n["nudge"])
        (ROOT / "runs/nudges.json").write_text(json.dumps(nudges, indent=1, ensure_ascii=False))
        print("logging", len(nudges), "of", len(done), "existing drafts")
    else:
        if "--fix-length" in sys.argv:
            # re-draft only the existing drafts that broke the 35 to 70 word rule
            prev = {(n["item"], n["handle"]): n["nudge"] for n in json.loads((ROOT / "private/nudges_full.json").read_text())}
            out = {c: {"message": prev[(m["item"], m["handle"])]} for c, m in meta.items() if (m["item"], m["handle"]) in prev}
            failed = [c for c in meta if c not in out]
        else:
            out, failed, usage = run_batch(reqs, "nudges")
            if failed and "--no-retry" not in sys.argv:
                retry = [(c, p) for c, p in reqs if c in failed]
                out2, failed, _ = run_batch(retry, "nudges-retry")
                out.update(out2)
        # length is part of the contract: one stricter re-draft for any draft over 70 words
        long = [c for c in out if not 35 <= len(out[c]["message"].split()) <= 70]
        if long:
            fix = []
            for c, prm in reqs:
                if c in long:
                    prm = json.loads(json.dumps(prm))
                    n = len(out[c]["message"].split())
                    prm["messages"][0]["content"] += (f"\n\nA previous draft was {n} words, outside the 35 to 70 word "
                                                      "limit. Write it in 45 to 60 words.")
                    fix.append((c, prm))
            out3, _, _ = run_batch(fix, "nudges-length")
            for c, v in out3.items():
                if 35 <= len(v["message"].split()) <= 70:
                    out[c] = v
            print("re-drafted for length:", len(fix), "now in range:", sum(35 <= len(out[c]["message"].split()) <= 70 for c in out))
        full = [{**meta[c], "nudge": out[c]["message"]} for c in meta if c in out]
        (ROOT / "private/nudges_full.json").write_text(json.dumps(full, indent=1, ensure_ascii=False))
        # the public copy names no one: the handle becomes @owner
        nudges = []
        for n in full:
            n = dict(n)
            h = n.pop("handle")
            n["nudge"] = public_text(re.sub(r"@" + re.escape(h) + r"\b", "@owner", n["nudge"]))
            nudges.append(n)
        (ROOT / "runs/nudges.json").write_text(json.dumps(nudges, indent=1, ensure_ascii=False))
    mode = policy["mode"]
    with (ROOT / "runs/actions.jsonl").open("a") as fa:
        for n in nudges:
            fa.write(json.dumps({"rules": RULES, "sim_time": n["sim_time"], "action": "nudge_drafted",
                                 "sprint": n["sprint"], "item": n["item"],
                                 "decision": "held: shadow mode, not sent" if mode == "shadow" else "awaiting approval"}) + "\n")
        drafted = {(n["item"], n["sprint"]) for n in nudges}
        for m in meta.values():
            if (m["item"], m["sprint"]) not in drafted:
                fa.write(json.dumps({"rules": RULES, "sim_time": m["sim_time"], "action": "nudge_skipped",
                                     "sprint": m["sprint"], "item": m["item"],
                                     "decision": "flag added after the single drafting run; no draft made"}) + "\n")
        for it, h, why in held:
            fa.write(json.dumps({"rules": RULES, "sim_time": it[RULES]["sim_time"], "action": "nudge_skipped",
                                 "sprint": it["sprint"], "item": it["id"], "decision": why}) + "\n")
    print("nudges logged", len(nudges))


def log_recorded(res, policy):
    """Fresh clone (no private owner handles): log the recorded drafts for items still flagged, and the
    other flags in the running sprint as held. Same entries as a full --log-only run, shorter reasons."""
    flagged = {it["id"]: it for it in res["items"] if it[RULES] and it["sprint"] == CURRENT}
    nudges = [n for n in json.loads((ROOT / "runs/nudges.json").read_text()) if n["item"] in flagged]
    drafted = {n["item"] for n in nudges}
    held = "held: shadow mode, not sent" if policy["mode"] == "shadow" else "awaiting approval"
    with (ROOT / "runs/actions.jsonl").open("a") as fa:
        for n in nudges:
            fa.write(json.dumps({"rules": RULES, "sim_time": n["sim_time"], "action": "nudge_drafted",
                                 "sprint": n["sprint"], "item": n["item"], "decision": held}) + "\n")
        for i, it in flagged.items():
            if i not in drafted:
                fa.write(json.dumps({"rules": RULES, "sim_time": it[RULES]["sim_time"], "action": "nudge_skipped",
                                     "sprint": it["sprint"], "item": i,
                                     "decision": "no draft: one nudge per owner, or no owner named"}) + "\n")
    print("nudges logged", len(nudges), "held", len(flagged) - len(drafted))


if __name__ == "__main__":
    main()
