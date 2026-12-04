"""Onboarding scout: read an organisation's public planning footprint and write the
engine's onboarding pack (systems map, teams, what counts as a commitment, past
cases to replay, a draft approval policy and the goal metric).

Code collects the facts (sprint issues, team list, status vocabulary, past cases)
and the public handbook pages; one Claude call (Batches, cached system prompt)
writes the judgment parts. Every handbook quote it returns is checked against
the page text, and quotes that are not found are removed.

Usage: python scout/scout.py [--dry]
Inputs: data/*.json(l), runs/results.json, private/handbook/*.md (fetched from
the public PostHog/posthog.com repo by scripts/fetch_handbook.sh).
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine.llm import params, run_batch  # noqa: E402

PAGES = {
    "company_sprints.md": "https://posthog.com/handbook/company/sprints",
    "company_goal-setting.md": "https://posthog.com/handbook/company/goal-setting",
    "company_small-teams.md": "https://posthog.com/handbook/company/small-teams",
    "engineering_development-process.md": "https://posthog.com/handbook/engineering/development-process",
}

SYSTEM = """You are an onboarding scout for an engine that owns one outcome for a software organisation: more of each team's sprint commitments delivered by the end of the sprint. Before the engine goes live you read the organisation's public planning footprint and write the onboarding pack a deployment lead would review with the customer on day one.

You get: public handbook pages about how the organisation plans, facts that code extracted from its sprint planning issues, and a list of past cases (items that missed several sprints in a row) chosen by code.

Write each section for a busy engineering manager: concrete, short, plain sentences. Rules:
- Use only the material given. If something is not in it, say it is an open question rather than guessing.
- Every claim about how the organisation works must be supported by a quote from the handbook pages or by the extracted facts. Quotes must be copied exactly, at most 25 words each, at most 6 quotes in total.
- Do not name or single out individual people. Talk about teams and items.
- The engine runs in shadow mode first: it drafts nudges and an at-risk list and posts nothing.
- systems_map: each system the engine reads or writes (planning issues, retros, pull requests, linked issues, team pages, chat), what it holds, and how the engine uses it (read, write, or not at all in shadow mode).
- commitment_definition: what counts as a commitment (and what does not, e.g. quarterly goals, legends, support rotation lines), and how an outcome is decided from the retro.
- policy_yaml: a draft approval policy in YAML with mode, checkpoints, allowed actions and which need a human click. Nothing public is ever posted without approval.
- goal_metric: the single metric, its formula, unit, what is excluded, and a guardrail metric that stops the engine from gaming it (for example teams planning less).
- replay_plan: how the past cases given should be used to test the engine before go-live.
- open_questions: what the deployment lead should ask the customer in the first meeting."""

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["summary", "systems_map", "commitment_definition", "policy_yaml", "goal_metric",
                 "replay_plan", "open_questions", "quotes"],
    "properties": {
        "summary": {"type": "string"},
        "systems_map": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["system", "holds", "engine_use"],
            "properties": {"system": {"type": "string"}, "holds": {"type": "string"}, "engine_use": {"type": "string"}}}},
        "commitment_definition": {"type": "string"},
        "policy_yaml": {"type": "string"},
        "goal_metric": {"type": "string"},
        "replay_plan": {"type": "string"},
        "open_questions": {"type": "array", "items": {"type": "string"}},
        "quotes": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["page", "quote", "supports"],
            "properties": {"page": {"type": "string"}, "quote": {"type": "string"}, "supports": {"type": "string"}}}},
    },
}


def strip_mdx(text):
    text = re.sub(r"^---.*?---", "", text, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"[ \t]+", " ", text)


def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[*_`>#\[\]]", "", s)).strip().lower()


def facts():
    rows = [json.loads(x) for x in (ROOT / "data/commitments.jsonl").read_text().splitlines()]
    sprints = json.loads((ROOT / "data/sprints.json").read_text())
    res = json.loads((ROOT / "runs/results.json").read_text())
    teams = Counter()
    seen = {}
    for r in rows:
        seen.setdefault(r["team_name"], set()).add(r["sprint"])
    for t, s in seen.items():
        teams[t] = len(s)
    status = Counter(r["status"] for r in res["items"])
    return {
        "sprint_issues": [{"n": i + 1, "title": s["title"], "issue": s["issue"]} for i, s in enumerate(sprints)],
        "cadence": "one public GitHub issue per two-week sprint; each team posts one comment holding its retro for the last sprint and its plan for this one",
        "teams_and_sprints_seen": dict(teams.most_common()),
        "plan_items": len(rows),
        "plan_items_with_links": sum(1 for r in rows if r["links"]),
        "status_vocabulary_seen": ["coloured circles (green done, yellow in progress, white not started, red won't complete, blue abandoned)",
                                   "check marks and crosses", "ticked and unticked checkboxes", "repeat icon for carry-over",
                                   "narrative paragraphs", "lists of merged pull requests"],
        "outcomes_after_parsing": dict(status),
        "status_from_code": res["status_sources"]["code"], "status_from_model": res["status_sources"]["model"],
    }


def main():
    hb = {}
    for f, url in PAGES.items():
        p = ROOT / "private/handbook" / f
        if p.exists():
            hb[f] = (url, strip_mdx(p.read_text()))
    res = json.loads((ROOT / "runs/results.json").read_text())
    cases = [{"team": c["team"], "sprints": c["sprints"], "item": c["text"], "statuses": c["statuses"]}
             for c in res["chains"] if len(c["sprints"]) >= 3][:12]
    F = facts()
    user = ("<handbook>\n" + "\n\n".join(f"<page name=\"{f}\" url=\"{u}\">\n{t[:20000]}\n</page>" for f, (u, t) in hb.items())
            + "\n</handbook>\n\n<extracted_facts>\n" + json.dumps(F, indent=1) + "\n</extracted_facts>\n\n<past_cases>\n"
            + json.dumps(cases, indent=1) + "\n</past_cases>\n\nWrite the onboarding pack.")
    if "--dry" in sys.argv:
        print(len(user), "chars of input;", len(cases), "past cases;", list(hb))
        return
    out, failed, usage = run_batch([("scout", params(SYSTEM, user, SCHEMA, effort="high", max_tokens=32000))], "scout")
    if "scout" not in out:
        out, failed, usage = run_batch([("scout", params(SYSTEM, user, SCHEMA, effort="high", max_tokens=32000))], "scout-retry")
    pack = out["scout"]
    # keep only quotes that really appear on the page
    kept, dropped = [], []
    for q in pack["quotes"]:
        src = hb.get(q["page"]) or next((v for k, v in hb.items() if q["page"] in (k, v[0])), None)
        (kept if src and norm(q["quote"]) in norm(src[1]) else dropped).append(q)
    pack["quotes"] = kept
    pack["quotes_dropped_unverified"] = len(dropped)
    pack["facts"] = F
    pack["past_cases"] = cases
    pack["sources"] = {f: u for f, (u, _) in hb.items()}
    (ROOT / "scout/pack.json").write_text(json.dumps(pack, indent=1, ensure_ascii=False))
    (ROOT / "scout/policy_draft.yml").write_text(pack["policy_yaml"].strip() + "\n")
    (ROOT / "scout/onboarding_pack.md").write_text(render(pack))
    print("quotes kept", len(kept), "dropped", len(dropped))


def render(p):
    L = ["# Onboarding pack: sprint commitment engine", "", p["summary"], "", "## Systems map", "",
         "| System | What it holds | How the engine uses it |", "|---|---|---|"]
    L += [f"| {s['system']} | {s['holds']} | {s['engine_use']} |" for s in p["systems_map"]]
    L += ["", "## Teams in the sprint issues", "", "| Team | Sprints with a plan (of 10) |", "|---|---|"]
    L += [f"| {t} | {n} |" for t, n in p["facts"]["teams_and_sprints_seen"].items()]
    L += ["", "## What counts as a commitment", "", p["commitment_definition"], "",
          "## Past cases to replay", "", "Items that missed three or more sprints in a row (picked by code):", ""]
    L += [f"- {c['team']}: \"{c['item']}\" (sprints {', '.join(map(str, c['sprints']))}: {', '.join(c['statuses'])})"
          for c in p["past_cases"]]
    L += ["", p["replay_plan"], "", "## Draft approval policy", "", "```yaml", p["policy_yaml"].strip(), "```", "",
          "## Goal metric", "", p["goal_metric"], "", "## Open questions for the first meeting", ""]
    L += [f"- {q}" for q in p["open_questions"]]
    L += ["", "## Evidence from the public handbook", ""]
    L += [f"- \"{q['quote']}\" ({p['sources'].get(q['page'], q['page'])}): {q['supports']}" for q in p["quotes"]]
    L += ["", f"Quotes removed because they were not found on the page: {p['quotes_dropped_unverified']}.", ""]
    return "\n".join(L)


if __name__ == "__main__":
    main()
