import json
from datetime import datetime, timezone
from pathlib import Path

from engine import clock
from engine.match import carried_from, match_items, similarity
from engine.parse import code_status, markers_in, parse_comment, strip_handles, team_key
from engine.replay import Context, replay, score
from engine.rules import load_rules, risk, signals

ROOT = Path(__file__).resolve().parents[1]

COMMENT = """# Team Example (formerly Team Demo)

**Support hero:** @alice

## Quarter goals
- 🟡 Goal 1: make things faster

## Retro
<details>

### High priority

- ✅ Ship the importer @alice
- 🟡 Migrate billing jobs @bob
- 🔴 Explore new charts @carol

</details>

## Plan

### High priority

- Migrate billing jobs @bob
- Fix the flaky login test @alice

### Low priority / side quests

- Investigate a faster cache? @carol
"""


def test_team_key_aliases():
    assert team_key("Team Data Fools") == team_key("Team Data Tools")
    assert team_key("Team APM (formerly Team Logs)") == "apm"
    assert team_key("Team Self-Driving") == team_key("Team Self-driving")


def test_markers_and_status():
    assert code_status(markers_in("✅ done")) == "kept"
    assert code_status(markers_in("🟡 halfway")) == "slipped"
    assert code_status(markers_in("🔴 not now")) == "dropped"
    assert code_status(markers_in("🟢 part 🟡 part")) == "partial"
    assert code_status(markers_in("- [x] ticked")) == "kept"
    assert code_status([]) is None


def test_parse_comment_splits_retro_and_plan():
    team, plan, retro, rtext = parse_comment(COMMENT)
    assert team.startswith("Team Example")
    assert [p["text"] for p in plan] == ["Migrate billing jobs", "Fix the flaky login test",
                                         "Investigate a faster cache?"]
    assert [p["priority"] for p in plan] == ["high", "high", "low"]
    assert plan[0]["owners"] == ["bob"]
    assert len(retro) == 3 and "Ship the importer" in rtext
    # the quarter goal is not a plan item
    assert not any("Goal 1" in p["text"] for p in plan)


def test_handles_never_in_display_text():
    assert strip_handles("Ship it @alice and @bob") == "Ship it and"
    assert "@" not in strip_handles("@carol: Explore new charts")


def test_match_and_carry_over():
    _, plan, retro, _ = parse_comment(COMMENT)
    nxt = [{"text": "Migrate the billing jobs to the new queue", "raw": "🟡 Migrate the billing jobs to the new queue",
            "markers": ["progress"], "sub_markers": [], "owners": ["bob"]}]
    match_items(plan, nxt)
    assert plan[0]["code_status"] == "slipped"
    assert plan[1]["code_status"] is None
    prev, s = carried_from({"text": "Migrate billing jobs"}, [{"text": "Migrate billing jobs"}])
    assert prev is not None and s >= 0.6
    assert similarity("Fix the flaky login test", "Rewrite the pricing page") < 0.4


def test_clock_is_simulated_only_inside_replay():
    t = datetime(2026, 8, 17, 9, tzinfo=timezone.utc)
    with clock.replaying() as set_time:
        set_time(t)
        assert clock.now() == t
    assert clock.now() != t


def _item(i, sprint, status, **kw):
    base = {"id": i, "sprint": sprint, "team": "demo", "team_name": "Demo", "text": "Ship the importer",
            "priority": "high", "links": [], "carried_over": False, "carried_from_id": None, "owner_load": 2,
            "owner_count": 1, "status": status, "plan_posted_at": "2026-08-07T10:00:00Z"}
    base.update(kw)
    return base


def test_no_hindsight_from_future_merges():
    """A pull request merged after now() must not count as done."""
    links = {"posthog#1": {"found": True, "kind": "pr", "created_at": "2026-08-11T00:00:00Z",
                           "merged_at": "2026-08-20T00:00:00Z", "closed_at": "2026-08-20T00:00:00Z"}}
    it = _item("a", 1, "kept", links=[{"repo": "posthog", "number": 1, "kind": "pr"}])
    ctx = Context([it], links)
    with clock.replaying() as set_time:
        set_time(datetime(2026, 8, 17, tzinfo=timezone.utc))
        assert signals(it, ctx)["link_done"] is False
        set_time(datetime(2026, 8, 21, tzinfo=timezone.utc))
        assert signals(it, ctx)["link_done"] is True


def test_risk_reasons_are_plain_words():
    rules = load_rules("v1")
    sig = {"carried_over": True, "carried_after_miss": True, "miss_streak": 2, "owner_load": 8, "no_owner": False,
           "low_priority": True, "vague": True, "big": False, "small": False, "team_miss_rate": 0.7,
           "has_link": False, "link_done": False, "link_open_pr": False}
    s, reasons = risk(sig, rules)
    assert s >= rules["threshold"]
    assert "carried over after it missed last sprint" in reasons


def test_replay_logs_in_time_order_and_scores():
    sprints = [{"issue": 1, "title": "S0", "start": "2026-07-27", "end": "2026-08-07"},
               {"issue": 2, "title": "S1", "start": "2026-08-10", "end": "2026-08-21"}]
    a = _item("s0-a", 0, "slipped", text="Explore a new chart type")
    b = _item("s1-b", 1, "slipped", text="Explore a new chart type", carried_over=True, carried_from_id="s0-a",
              priority="low")
    c = _item("s1-c", 1, "kept", text="Fix the login bug")
    flags, actions = replay([a, b, c], {}, sprints, "v1")
    times = [x["sim_time"] for x in actions]
    assert times == sorted(times)
    assert "s1-b" in flags and "s1-c" not in flags
    sc = score([a, b, c], flags, {1})
    assert sc["misses"] == 1 and sc["misses_flagged"] == 1 and sc["false_alarms"] == 0


def test_public_data_has_no_people():
    rows = [json.loads(x) for x in (ROOT / "data/commitments.jsonl").read_text().splitlines()]
    assert rows and all("owners" not in r for r in rows)
    assert not any("@" in r["text"] for r in rows if "@ " not in r["text"] and "/@" not in r["text"])
    res = json.loads((ROOT / "runs/results.json").read_text())
    assert all("owners" not in it for it in res["items"])


def test_v2_was_tuned_on_first_five_sprints_only():
    v2 = load_rules("v2")
    assert "sprints 1 to 5 only" in v2["note"]


def test_personal_notes_are_not_commitments():
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_data", ROOT / "scripts/build_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.ABSENCE.search("PTO two days") and mod.ABSENCE.search("OOO next week")
    assert not mod.ABSENCE.search("Tidy up the AB tests I started before I went on PTO")
    rows = [json.loads(x) for x in (ROOT / "data/commitments.jsonl").read_text().splitlines()]
    assert not any(mod.ABSENCE.search(r["text"]) for r in rows)
    # no time-off or health wording anywhere public
    from engine.privacy import PERSONAL
    for f in PUBLIC_FILES():
        hit = PERSONAL.search(f.read_text())
        assert not hit, f"{f.name}: {hit.group(0)}"
    ids = {r["id"] for r in rows}
    assert set(json.loads((ROOT / "data/model_matches.json").read_text())["items"]) <= ids


def PUBLIC_FILES():
    return [*sorted((ROOT / "data").glob("*")), *sorted((ROOT / "runs").glob("*")), ROOT / "docs/index.html",
            *sorted((ROOT / "scout").glob("*.md")), *sorted((ROOT / "scout").glob("*.json"))]


def test_no_names_in_public_outputs():
    """Pattern scrub: any first name (big list if present, plus names seen by hand) not on the allowlist."""
    import re
    from engine.privacy import NAME_ANY_CASE as NAME_RE, public_text
    initial = re.compile(r"\ba teammate [A-Z]\.|\b[A-Z][a-z]+ [A-Z] [-:]")
    for f in PUBLIC_FILES():
        text = f.read_text()
        hit = NAME_RE.search(text) or initial.search(text)
        assert not hit, f"{f.name}: {hit.group(0)}"
    # personal notes go with or without a name list
    assert public_text("caught up after three weeks of leave.") == "caught up."
    assert public_text("Owner was out for most of the sprint, so the work paused.") == ""
    assert public_text("SDKs for Go, Ruby, Rust") == "SDKs for Go, Ruby, Rust"
    # name rules need a first-name list: the system's (macOS ships one) or private/; CI on Linux has neither
    from engine.privacy import NAMES, SEEN
    if {"Matt", "Daniel", "Alex", "Max", "Adam"} <= NAMES:
        assert public_text("Dashboards v2 (Matt, Daniel): query sharing") == "Dashboards v2: query sharing"
        assert public_text("Prepare onboarding for Alex (31.08) and Daniel (14.09)") == "Prepare onboarding for new teammates"
        assert public_text("Be able to change email (Max - blocked on team2 rollout)") == "Be able to change email (blocked on team2 rollout)"
        assert public_text("Adam B - context layer") == "context layer"
        assert public_text("support Matt G. with cost projection model") == "support a teammate with cost projection model"
    if SEEN:
        assert public_text("work with alex on query") == "work with a teammate on query"
        assert public_text("hackathon prep (thanks joe)") == "hackathon prep"
    assert public_text("retry with max retries") == "retry with max retries"


def test_public_nudges_name_no_one():
    nudges = json.loads((ROOT / "runs/nudges.json").read_text())
    assert nudges and all("handle" not in n for n in nudges)
    assert all(n["nudge"].startswith("@owner") or "@owner" in n["nudge"] for n in nudges)


def test_flags_never_fire_before_the_plan_is_posted():
    from engine.clock import ts
    from engine.replay import load_items
    items = load_items()
    by_id = {r["id"]: r for r in items}
    links = json.loads((ROOT / "data/link_signals.json").read_text())
    sprints = json.loads((ROOT / "data/sprints.json").read_text())
    for v in ("v1", "v2"):
        flags, _ = replay(items, links, sprints, v)
        for i, f in flags.items():
            assert ts(f["sim_time"]) >= ts(by_id[i]["plan_posted_at"]).replace(second=0, microsecond=0), (v, i)


def test_tuning_only_sees_the_first_five_sprints(monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("tune", ROOT / "scripts/tune.py")
    tune = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tune)
    assert tune.TRAIN == set(range(5))
    seen = {}

    def fake_replay(items, links, sprints, version, sprint_ids=None, log_path=None):
        seen["ids"] = sprint_ids
        return {}, []

    def fake_score(items, flags, sprint_ids, early_days=7):
        seen["score_ids"] = sprint_ids
        return {}

    monkeypatch.setattr(tune, "replay", fake_replay)
    monkeypatch.setattr(tune, "score", fake_score)
    tune.evaluate([], {}, [], load_rules("v1"))
    assert seen["ids"] == tune.TRAIN and seen["score_ids"] == tune.TRAIN


def test_nudges_are_short_and_for_the_running_sprint():
    nudges = json.loads((ROOT / "runs/nudges.json").read_text())
    assert nudges and all(n["sprint"] == 10 for n in nudges)
    assert all(35 <= len(n["nudge"].split()) <= 70 for n in nudges)
