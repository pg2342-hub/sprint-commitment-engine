"""Keep people out of the public outputs.

Results are by team and item only. Public text (item text, retro line, notes, the
model's reason, drafted nudges) has people's first names and initials removed,
and any clause or sentence about someone being away, on leave or unwell removed.
GitHub handles are stripped earlier, in parse.py.

Names are matched as a pattern, not a fixed list: any capitalised token that is a
known first name is removed unless it is on a hand-built allowlist of product,
tool and ordinary English words. The first-name list is the system's
/usr/share/dict/propernames (or private/first_names.txt if present), plus the
names found by hand review below.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# a few more hand-found terms are kept out of the repo itself (private/ is not committed)
_EXTRA_P = ROOT / "private/extra_terms.json"
EXTRA = json.loads(_EXTRA_P.read_text()) if _EXTRA_P.exists() else {}

def _alt(words):
    return "(?:" + "|".join(sorted(map(re.escape, words), key=len, reverse=True)) + ")" if words else "(?!x)x"


# names found by reading the sprint issues. They are kept in private/ (not committed) so the repo does not
# list them; the public data was built with them, and a clone without them still has the big name list.
SEEN = EXTRA.get("names", [])
# hand-found names are also matched in lower case ("work with <name>"), except ones that are common words
LOWER_OK = [n for n in SEEN if n not in EXTRA.get("no_lower", [])]
_L = _alt([n.lower() for n in LOWER_OK])
# private tokens used like an internal tool or model name; unsure, so they are replaced everywhere
_T = _alt(EXTRA.get("tool_like", []))
TOOLISH = re.compile(r"(?<![\w/.@-])" + _T + r"(?![\w/-])", re.I)
# names that are also a language or a place: removed only in the possessive ("<name>'s email")
_P = _alt(EXTRA.get("possessive_only", []) + LOWER_OK)
# phrases found by review that name people in ways the patterns miss
PHRASES = [(r"^\s*" + _T + r"\s*[-:\u2013\u2014]\s*", ""), (r"\b" + _T + r" internal\b", "internal"),
           (r"\bwork " + _L + r" from\b", "work with a teammate from"),
           (r"\s*\((?:thanks|chat w/|chat with) [a-z]+\)", ""),
           (r"\b" + _P + r"(?:\u2019s|'s)\b", "a teammate's")]
# capitalised words that are on the first-name list but are used here as words, products or tools
ALLOW = {"The", "No", "Claude", "List", "Think", "Major", "Per", "Will", "Shadow", "Clay", "Skip", "Ads", "Belo",
         "Horizonte", "London", "Expo", "Valkey", "Kargo", "Trino", "Donut", "Loops", "Paths", "Logs", "Flags",
         "Keys", "Events", "Tasks", "Signals", "Surveys", "Cohorts", "Notebooks", "Inbox", "Hogstation", "Grafana",
         "Django", "Redis", "Postgres", "Vercel", "Mailgun", "Mailchimp", "Dagster", "Datadog", "Metabase",
         "Cloudflare", "Ansible", "Laravel", "Streamlit", "Cognito", "Redshift", "Baseten", "Fireworks", "Rails",
         "Shipaton", "Blitzscale", "Sherlockhog", "Hogpatch", "Stunthog", "Smokescreen", "Kviklet", "Incidentio",
         "Vmgather", "Antigravity", "Autoresearch", "Agentify", "Google", "Anthropic", "Gemini", "Bedrock",
         "Temporal", "Celery", "Elixir", "Flutter", "Android", "React", "Quill", "Pulse", "Linear", "Rust", "Argo",
         "Resend", "Kafka", "Cilium", "Nov", "Oct", "Sep", "Dec", "Aug", "Jan", "May", "June", "July", "April",
         "March", "Mark", "Case", "Hope", "Chase", "Grant", "Bill", "Dash", "Rich", "Lane", "Page", "Dot",
         "Art", "Jack", "Penny", "Sky", "Summer", "Winter", "Gene", "Ray", "Rod", "Pat", "Sandbox", "Victoria", "Real", "Ruby", "France"}


def _load_names():
    names = set(SEEN)
    for p in (ROOT / "private/first_names.txt", Path("/usr/share/dict/propernames")):
        if p.exists():
            names |= {w.strip() for w in p.read_text().split() if w.strip()[:1].isupper()}
    return names - ALLOW


NAMES = _load_names()
_N = r"(?:" + "|".join(sorted(map(re.escape, NAMES), key=len, reverse=True)) + r")"
NAME_RE = re.compile(r"(?<![\w/.@-])" + _N + r"(?![\w/-])")
LOWER_RE = re.compile(r"(?<![\w/.@-])" + _L + r"(?![\w/-])")
# for tests and greps: hand-found names in any case, plus the tool-like token
NAME_ANY_CASE = re.compile(NAME_RE.pattern + "|" + LOWER_RE.pattern + "|" + TOOLISH.pattern)
_INIT = r"(?: [A-Z]\.?(?![\w]))?"
PERSONAL = re.compile(
    r"\b(PTO|sick|leave|holiday|OOO|surgery|medical|parental|vacation|out of office|welcome back)\b"
    r"|\b(?:was|is|were|been|being|be|am|are)\s+(?:out|away)\b(?!\s+(?:of scope|from (?:the )?(?:code|repo)))",
    re.I)

NEW_HIRES = re.compile(r"\bfor " + _N + r" \(\d{1,2}[./]\d{1,2}\)(?:,? (?:and )?" + _N + r" \(\d{1,2}[./]\d{1,2}\))*")
ONBOARDING = re.compile(r"\b(Onboarding|Onboard|onboarding|onboard) " + _N + r"\b")
NAME_ONBOARDING = re.compile(r"(?<![\w/.@-])" + _N + r"(?![\w/-]) onboarding\b")
# "(Max - blocked on X)" -> "(blocked on X)"; "Name: deploy" -> "deploy"; "Adam B - context layer" -> "context layer"
LEAD = re.compile(r"(^|(?<=\())\s*" + _N + _INIT + r"\s*[-:–—]\s*")
PAREN = re.compile(r"\s*\((?:(?:WIP |prototype |blocked )?(?:with|by|behind|w/) )?" + _N + _INIT
                   + r"(?:(?:,\s*|\s+and\s+|\s+&\s+)" + _N + _INIT + r")*\)")
PREP = re.compile(r"\s*\b(?:by|behind|with|to|from|w/)\s+" + _N + _INIT
                  + r"(?:(?:,\s*|\s+and\s+)" + _N + _INIT + r")*(?![\w-])")
EMPTY_PAREN = re.compile(r"\s*\(\s*(?:with|by|w/|and|,|\+)*\s*\)")
TEAMMATE_INIT = re.compile(r"\b(a teammate) [A-Z]\.?(?!\w)")


def strip_names(s):
    if not s:
        return s
    for a, b in PHRASES:
        s = re.sub(a, b, s, flags=re.I)
    s = TOOLISH.sub("an internal model", s)
    s = re.sub(r"\b(work|chat|pair|sync) (with|w/) " + _L + r"\b",
               r"\1 with a teammate", s, flags=re.I)
    s = re.sub(r"\b(onboard|onboarding) " + _L + r"\b", r"\1 a new teammate", s)
    s = LOWER_RE.sub("a teammate", s)
    s = NEW_HIRES.sub("for new teammates", s)
    s = ONBOARDING.sub(lambda m: m.group(1) + " a new teammate", s)
    s = NAME_ONBOARDING.sub("new teammate onboarding", s)
    s = PAREN.sub("", s)
    s = LEAD.sub(lambda m: m.group(1), s)
    s = PREP.sub("", s)
    s = re.sub(r"(?<![\w/.@-])" + _N + _INIT + r"(?![\w/-])", "a teammate", s)
    s = TEAMMATE_INIT.sub(r"\1", s)
    s = EMPTY_PAREN.sub("", s)
    s = re.sub(r"(^|[.!?]\s+)a teammate", lambda m: m.group(1) + "A teammate", s)
    return _tidy(s)


def redact_personal(s):
    """Remove clauses and sentences about someone being away, on leave or unwell."""
    if not s or not PERSONAL.search(s):
        return s
    s = re.sub(r"\s*\([^()]*\)", lambda m: "" if PERSONAL.search(m.group(0)) else m.group(0), s)
    s = re.sub(r"\s*,?\s*\b(?:before|after|from|during|while|because|because of|due to|since|as)\b[^.;,()]*?(?:"
               + PERSONAL.pattern + r")[^.;,()]*", "", s, flags=re.I)
    parts = re.split(r"(?<=[.;!?])\s+", s)
    s = " ".join(p for p in parts if not PERSONAL.search(p))
    return _tidy(s)


def public_text(s):
    return redact_personal(strip_names(s))


def _tidy(s):
    s = EMPTY_PAREN.sub("", s)
    s = re.sub(r"\(\s*\)", "", s)
    s = re.sub(r"\s+([,.;:)])", r"\1", s)
    s = re.sub(r"\(\s+", "(", s)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"^[\s,;:-]+", "", s)
    s = re.sub(r"[,;:]\s*$", "", s)
    return s.strip()
