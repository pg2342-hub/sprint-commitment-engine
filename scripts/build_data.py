"""Step 1, code only: turn the raw sprint-issue comments into data/commitments.jsonl.

Input: a JSON file of GitHub issue comments keyed by issue number (kept out of
the repo; pass its path). Output: one line per plan item with its team, sprint,
owners, priority, links, carry-over and (where code can tell) the retro status.
Also writes data/retro_sections.jsonl (the retro section of each team comment;
used only by the model match step and not published).
"""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine.match import carried_from, match_items  # noqa: E402
from engine.parse import clean_text, parse_comment, strip_handles, team_key  # noqa: E402

SPRINTS = json.loads((ROOT / "data/sprints.json").read_text())


ABSENCE = re.compile(r"\b(surgery|sick day|out of office|OOO)\b|^(some\s+)?PTO\b|^offsite( - everyone)?$|^have a productive team offsite", re.I)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("comments", help="raw comments JSON keyed by issue number")
    ap.add_argument("--private-out", default=str(ROOT / "private"), help="where retro text goes (git-ignored)")
    a = ap.parse_args()
    raw = json.loads(Path(a.comments).read_text())

    # team -> sprint index -> (team name, plan items, retro items, retro text, comment meta)
    per = defaultdict(dict)
    for si, sp in enumerate(SPRINTS):
        for c in raw.get(str(sp["issue"]), []):
            body = c.get("body") or ""
            team, plan, retro, rtext = parse_comment(body)
            if not team:
                continue
            k = team_key(team)
            if si in per[k]:  # a second comment from the same team: merge
                t0, p0, r0, x0, m0 = per[k][si]
                per[k][si] = (t0, p0 + plan, r0 + retro, x0 + "\n" + rtext, m0)
            else:
                per[k][si] = (team.replace("Team ", "").strip(), plan, retro, rtext,
                              {"posted_at": c["created_at"], "comment_url": c["html_url"]})

    rows, retro_rows = [], []
    for k, by_s in sorted(per.items()):
        for si, (tname, plan, _retro, _rtext, meta) in sorted(by_s.items()):
            nxt = by_s.get(si + 1)
            retro_items = nxt[2] if nxt else []
            if nxt and nxt[3].strip():
                retro_rows.append({"team": k, "sprint": si, "retro_text": nxt[3][:30000]})
            match_items(plan, retro_items)
            prev_plan = by_s[si - 1][1] if si - 1 in by_s else []
            for j, it in enumerate(plan):
                prev, cscore = carried_from(it, prev_plan)
                rows.append({
                    "id": f"s{si}-{k.replace(' ', '-')}-{j:02d}",
                    "sprint": si,
                    "sprint_title": SPRINTS[si]["title"],
                    "team": k,
                    "team_name": tname,
                    "text": it["text"],
                    "owners": it["owners"],  # removed before the public file is written
                    "priority": it["priority"] or "unspecified",
                    "links": it["links"],
                    "notes": [strip_handles(n) for n in it["notes"][:6]],
                    "plan_posted_at": meta["posted_at"],
                    "carried_over": prev is not None,
                    "carried_from_id": None,
                    "carry_score": cscore,
                    "has_retro": bool(nxt and (nxt[2] or nxt[3].strip())),
                    "retro_line": strip_handles(clean_text(it["retro_line"])) if it["retro_line"] else None,
                    "retro_markers": it.get("retro_markers"),
                    "match_score": it["match_score"],
                    "code_status": it["code_status"],
                    "status": it["code_status"],
                    "status_source": "code" if it["code_status"] else None,
                    "reason": None,
                })
    # drop status legends that look like items ("finished, in progress, won't finish")
    legend = {"finished", "in", "progress", "won", "t", "finish", "not", "started", "completed", "complete",
              "abandoned", "ongoing", "done", "wip", "legend", "off", "track", "essence", "on", "and"}
    from engine.parse import norm_words
    rows = [r for r in rows if not set(norm_words(r["text"])) <= legend]
    # drop personal availability notes (time off, sick days): they are not commitments and stay out of the data
    rows = [r for r in rows if not ABSENCE.search(r["text"])]
    # no names and no time-off or health details in public text
    from engine.privacy import public_text
    # support rota lines are not commitments
    rows = [r for r in rows if not re.match(r"support hero\b", r["text"], re.I)]
    from engine.privacy import NAME_RE, PERSONAL
    seen = {}
    for r in rows:
        for t in [r["text"], r["retro_line"] or ""] + r["notes"]:
            for m in NAME_RE.finditer(t):
                seen.setdefault(m.group(0), t[max(0, m.start() - 30):m.end() + 30])
            for m in PERSONAL.finditer(t):
                seen.setdefault("[absence] " + m.group(0), t[max(0, m.start() - 30):m.end() + 30])
    for r in rows:
        r["text"] = public_text(r["text"])
        r["retro_line"] = public_text(r["retro_line"]) if r["retro_line"] else r["retro_line"]
        r["notes"] = [n for n in (public_text(n) for n in r["notes"]) if n]
    rows = [r for r in rows if r["text"]]
    # personal lines the patterns above miss (a trip, a half day off, "off throughout"). They stay as
    # placeholders so ids and counts do not move.
    personal_line = re.compile(r"^\W*(?:have a nice time\b.*|\d{1,2}[./]\d{1,2} half a day|off throughout)\W*$", re.I)
    for r in rows:
        if personal_line.match(r["text"]):
            r["text"] = "personal note (removed)"
            r["retro_line"] = "personal note (removed)" if r["retro_line"] else None
            r["notes"] = []
    # chain carry-overs to the previous sprint's item id
    by_key = defaultdict(list)
    for r in rows:
        by_key[(r["team"], r["sprint"])].append(r)
    for r in rows:
        if r["carried_over"]:
            prev = by_key.get((r["team"], r["sprint"] - 1), [])
            from engine.match import similarity
            best = max(prev, key=lambda p: similarity(r["text"], p["text"]), default=None)
            r["carried_from_id"] = best["id"] if best else None
    # owner load this sprint (count of items naming the owner)
    load = defaultdict(int)
    for r in rows:
        for o in r["owners"]:
            load[(r["sprint"], o)] += 1
    for r in rows:
        r["owner_load"] = max((load[(r["sprint"], o)] for o in r["owners"]), default=0)

    p = Path(a.private_out)
    p.mkdir(exist_ok=True)
    # people's handles stay out of the public data: kept privately for drafting nudges only
    (p / "owners.json").write_text(json.dumps({r["id"]: r["owners"] for r in rows}, indent=0))
    for r in rows:
        r["owner_count"] = len(r.pop("owners"))
    # model outcomes: keep only ids still in the data, with the same text rules for the reason
    raw = p / "model_matches_raw.json"
    if raw.exists():
        mm = json.loads(raw.read_text())
        ids = {r["id"] for r in rows}
        for v in mm["items"].values():
            for m in NAME_RE.finditer(v.get("reason") or ""):
                seen.setdefault(m.group(0), v["reason"][max(0, m.start() - 30):m.end() + 30])
            for m in PERSONAL.finditer(v.get("reason") or ""):
                seen.setdefault("[absence] " + m.group(0), v["reason"][max(0, m.start() - 30):m.end() + 30])
        mm["items"] = {k: {**v, "reason": public_text(v.get("reason")) or "Outcome taken from the retro."}
                       for k, v in mm["items"].items() if k in ids}
        (ROOT / "data/model_matches.json").write_text(json.dumps(mm, indent=1, ensure_ascii=False))
    (p / "redacted_tokens.json").write_text(json.dumps(seen, indent=1, ensure_ascii=False))
    print("redacted tokens:", sorted(seen))
    out = ROOT / "data/commitments.jsonl"
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    (p / "retro_sections.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in retro_rows))

    scored = [r for r in rows if r["has_retro"]]
    print("plan items", len(rows), "teams", len(per), "with a retro to check", len(scored),
          "code status", sum(1 for r in scored if r["code_status"]),
          "need model", sum(1 for r in scored if not r["code_status"]),
          "no retro (current sprint or team missing)", len(rows) - len(scored))


if __name__ == "__main__":
    main()
