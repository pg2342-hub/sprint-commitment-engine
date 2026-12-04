"""Step 3a: look up every pull request or issue linked from a plan item (gh api).

Saves data/link_signals.json: repo#number -> kind, state, created_at, closed_at,
merged_at. Stops while at least 300 GitHub API calls remain in the hour.
"""
import json
import sys
import subprocess
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.privacy import public_text  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RESERVE = 300


def remaining():
    r = subprocess.run(["gh", "api", "rate_limit"], capture_output=True, text=True)
    return json.loads(r.stdout)["resources"]["core"]["remaining"]


def main():
    rows = [json.loads(x) for x in (ROOT / "data/commitments.jsonl").read_text().splitlines()]
    out_p = ROOT / "data/link_signals.json"
    out = json.loads(out_p.read_text()) if out_p.exists() else {}
    want = sorted({(lk["repo"], lk["number"]) for r in rows for lk in r["links"]} - {tuple(k.split("#")) for k in out})
    want = [(repo, n) for repo, n in want if f"{repo}#{n}" not in out]
    left = remaining()
    print(f"{len(want)} links to look up, {left} calls left")
    for i, (repo, n) in enumerate(want):
        if i % 50 == 0 and remaining() <= RESERVE + 50:
            print("stopping to keep the reserve")
            break
        r = subprocess.run(["gh", "api", f"repos/PostHog/{repo}/issues/{n}"], capture_output=True, text=True)
        key = f"{repo}#{n}"
        if r.returncode:
            out[key] = {"found": False}
            continue
        d = json.loads(r.stdout)
        pr = d.get("pull_request")
        out[key] = {
            "found": True,
            "kind": "pr" if pr else "issue",
            "state": d["state"],
            "created_at": d["created_at"],
            "closed_at": d["closed_at"],
            "merged_at": (pr or {}).get("merged_at"),
            "title": public_text(d["title"][:160]),
        }
    out_p.write_text(json.dumps(dict(sorted(out.items())), indent=0, ensure_ascii=False))
    found = [v for v in out.values() if v.get("found")]
    print("looked up", len(out), "found", len(found), "prs", sum(v["kind"] == "pr" for v in found),
          "merged", sum(bool(v.get("merged_at")) for v in found), "calls left", remaining())


if __name__ == "__main__":
    main()
