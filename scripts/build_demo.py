"""Build docs/index.html from the recorded runs (keeps the page design on rebuild).

    python scripts/build_demo.py          # build
    python scripts/build_demo.py --check  # CI: page exists, data embedded, no dashes, no handles
"""
import html
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "sprint-commitment-engine"
DASHES = re.compile("[–—]")


def clean(x):
    """Replace dashes the page style does not allow. The page escapes text itself."""
    if isinstance(x, str):
        x = re.sub(r"(\d)\s*[–—]\s*(\d)", r"\1 to \2", x)
        return re.sub(r"\s*[–—]\s*", ", ", x)
    if isinstance(x, list):
        return [clean(v) for v in x]
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    return x


def flag(f):
    return {"checkpoint": f["checkpoint"], "lead_days": f["lead_days"], "reasons": f["reasons"]} if f else None


def build():
    res = json.loads((ROOT / "runs/results.json").read_text())
    np = ROOT / "runs/nudges.json"
    nudges = json.loads(np.read_text()) if np.exists() else []
    sp = ROOT / "scout/pack.json"
    scout = json.loads(sp.read_text()) if sp.exists() else None
    items = [{"id": it["id"], "s": it["sprint"], "t": it["team"], "x": it["text"], "p": it["priority"],
              "st": it["status"], "src": it["status_source"], "r": it["reason"], "c": it["carried_over"],
              "v1": flag(it["v1"]), "v2": flag(it["v2"])} for it in res["items"]]
    # nudges carry the owner's handle only inside the drafted text; no tallies by person
    nd = [{k: n[k] for k in ("sprint", "team", "text", "checkpoint", "lead_days", "reasons", "nudge")}
          for n in sorted(nudges, key=lambda n: (-n["sprint"], -n["lead_days"]))]
    usage = [json.loads(x) for x in (ROOT / "runs/usage.jsonl").read_text().splitlines() if x.strip()]
    spend = sum(u["cost_usd"] for u in usage)
    ss = res["status_sources"]
    datanote = (f"Public sprint planning issues from PostHog's GitHub repository: nine finished two-week sprints plus the one now running, "
                f"{res['sprints'][0]['start']} to {res['sprints'][-1]['end']}. {len(items):,} planned items; names and time-off notes removed. Outcomes "
                f"come from each team's retro in the next sprint: {ss['code']:,} read by code from status markers, "
                f"{ss['model']:,} judged by Claude where the retro was prose. Results are by team and item only; no "
                f"person is scored. Total API spend for this build: ${spend:.2f}.")
    pipeline = [
        ["Parse.", "Code splits each team comment into the retro for last sprint and the plan for this one, and reads status markers (green circle, tick, red circle and so on) from the retro."],
        ["Match.", "Each plan item is matched to its retro line by text similarity. Items code cannot match go to Claude in one batch, which returns delivered, partly done, slipped, won't complete or unknown with a one line reason."],
        ["Signals.", "For every item: carried over from last sprint, missed last time, how many items its owner holds, vague or very large wording, the team's past miss rate, and the state of any linked pull request or issue."],
        ["Replay.", "A simulated clock steps through every plan posting, pull request event, day 7 check and sprint end in time order. Rules only see events at or before the current simulated time, and an item is only checked once its plan is posted. In practice every flag fires at plan posting: the day 7 check, which only learns about linked pull requests and issues, flagged nothing."],
        ["Flag and draft.", "Items over the risk threshold are flagged and logged; Claude drafts one kind nudge per owner for the sprint now running, from the rules in production (v1). policy.yml is in shadow mode, so every draft is held in runs/actions.jsonl, the action log of the latest replay."],
        ["Score and tune.", "Flags are scored against the retros. A tuned rule set (v2) was fitted on sprints 1 to 5 and replayed on sprints 6 to 9 next to v1; it lost precision there, so it was not shipped."],
    ]
    data = clean({"sprints": res["sprints"], "rules": res["rules"], "chains": res["chains"], "items": items,
                  "nudges": nd, "baselines": res["baselines"], "scout": scout and {k: scout[k] for k in ("summary", "systems_map", "commitment_definition",
                                                                       "policy_yaml", "goal_metric", "replay_plan",
                                                                       "open_questions", "quotes")},
                  "datanote": datanote, "pipeline": pipeline})
    t = res["rules"]["v1"]["test"]
    desc = (f"Replays ten public sprints on a simulated clock: on four held-out sprints the shipped rules flagged "
            f"{t['flagged']} items as each plan was posted, and {t['misses_flagged']} of them missed.")
    page = (ROOT / "docs/template.html").read_text()
    page = page.replace("__DESC__", html.escape(desc)).replace(
        "__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    out = ROOT / "docs/index.html"
    out.write_text(page)
    subprocess.run([sys.executable, str(ROOT / "scripts/demo_chrome.py"), str(out), "--repo", REPO], check=True)
    print("built", out, f"spend ${spend:.2f}")


def check():
    p = ROOT / "docs/index.html"
    assert p.exists(), "no page"
    s = p.read_text()
    assert "__DATA__" not in s and "__DESC__" not in s, "placeholders left"
    visible = re.sub(r"<script.*?</script>", "", s, flags=re.S)
    assert not DASHES.search(visible), "dash in visible text"
    data = json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', s, re.S).group(1))
    assert not DASHES.search(json.dumps(data, ensure_ascii=False)), "dash in page data"
    assert all("handle" not in n for n in data["nudges"]), "handles outside nudge text"
    print("page ok")


if __name__ == "__main__":
    check() if "--check" in sys.argv else build()
