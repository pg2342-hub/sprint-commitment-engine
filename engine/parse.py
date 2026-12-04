"""Parse public sprint-planning comments into plan items and retro items.

Each team posts one comment per sprint issue. The comment usually holds the
retro for the previous sprint and the plan for this one, in free-form
markdown that differs team by team. This module splits a comment into
regions (retro, plan, skipped), then pulls out item lines with their owner
handles, priority, links and (for retros) status markers. Code only; no model.
"""
import re
import unicodedata

# ---------------------------------------------------------------- team names
TEAM_ALIASES = {
    "data fools": "data tools",
    "modeling sausages": "data modeling",
    "too sexy for this model": "data modeling",
    "self driving": "self-driving",
    "context mcp": "context & mcp",
}


def team_key(name):
    """Normalise a team heading to a stable key across sprints."""
    s = name.lower()
    s = re.sub(r"\(.*?\)", "", s)
    s = re.sub(r"^\W*team\s+", "", s.strip())
    s = re.sub(r"[^a-z0-9&\- ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = s.replace("self-driving", "self driving").replace("context & mcp", "context mcp")
    return TEAM_ALIASES.get(s, s)


def team_of(body):
    for line in body.splitlines():
        m = re.match(r"^\s*#{0,4}\s*(Team\s+.+?)\s*$", line.strip())
        if m:
            return m.group(1)
        if line.strip():
            return None
    return None


# ------------------------------------------------------------ status markers
DONE = ["🟢", "✅", ":white_check_mark:", ":heavy_check_mark:", "✔", "[x]", "[X]", "☑"]
PROGRESS = ["🟡", ":repeat:", "🔄", "🟤", "🟠", "🟣"]
NOT_STARTED = ["⚪", ":white_circle:", "[ ]"]
DROPPED = ["🔴", ":x:", "❌", "🚫", "🔵", ":no_entry:", ":no_entry_sign:"]
ALL_MARKERS = DONE + PROGRESS + NOT_STARTED + DROPPED


def markers_in(text):
    """Return the ordered list of status classes found in a line."""
    found = []
    for tok, cls in ([(t, "done") for t in DONE] + [(t, "progress") for t in PROGRESS]
                     + [(t, "not_started") for t in NOT_STARTED] + [(t, "dropped") for t in DROPPED]):
        i = text.find(tok)
        while i != -1:
            found.append((i, cls))
            i = text.find(tok, i + 1)
    return [c for _, c in sorted(found)]


def code_status(classes):
    """Map the markers on one retro line (and its sub-lines) to an outcome.

    kept: done. slipped: still in progress or not started at sprint end.
    dropped: won't complete or abandoned. partial: a mix of done and not done.
    """
    if not classes:
        return None
    s = set(classes)
    if s == {"done"}:
        return "kept"
    if "done" in s:
        return "partial"
    if s <= {"dropped"}:
        return "dropped"
    if "dropped" in s and not (s & {"progress", "not_started"}):
        return "dropped"
    return "slipped"


# ------------------------------------------------------------- text helpers
LINK_RE = re.compile(r"https://github\.com/PostHog/([\w.-]+)/(pull|issues)/(\d+)")
HASH_RE = re.compile(r"(?<![\w/#])#(\d{4,6})\b")
HANDLE_RE = re.compile(r"(?<![\w/])@([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))(?![\w/-])")
NOT_PEOPLE = {"posthog", "team", "here", "channel"}


def handles_in(text):
    return [h for h in HANDLE_RE.findall(text) if h.lower() not in NOT_PEOPLE]


def strip_handles(text):
    """Display text without people's handles (owners are kept apart)."""
    s = re.sub(r"(?<![\w/])@[A-Za-z0-9][\w-]*(?:/[\w-]+)?", "", text)
    s = re.sub(r"\(\s*(?:,|and|&)?\s*\)", "", s)
    s = re.sub(r"^\s*[:,&-]+\s*", "", s)
    s = re.sub(r"\s+([,.:;)])", r"\1", s)
    return re.sub(r"\s{2,}", " ", s).strip(" ,:;&-")
EMOJI_SHORT = re.compile(r":[a-z0-9_+-]+:")


def links_in(text):
    out = []
    for repo, kind, num in LINK_RE.findall(text):
        out.append({"repo": repo, "kind": "pr" if kind == "pull" else "issue", "number": int(num)})
    for num in HASH_RE.findall(text):
        out.append({"repo": "posthog", "kind": "ref", "number": int(num)})
    seen, uniq = set(), []
    for x in out:
        k = (x["repo"], x["number"])
        if k not in seen:
            seen.add(k)
            uniq.append(x)
    return uniq


def clean_text(text):
    """Item text for display and matching: no markdown, links, markers or handles."""
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    s = re.sub(r"https?://\S+", "", s)
    for m in ALL_MARKERS:
        s = s.replace(m, " ")
    s = EMOJI_SHORT.sub(" ", s)
    s = "".join(ch for ch in s if unicodedata.category(ch)[0] not in ("S", "C") or ch in "&$%+")
    s = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", s)
    s = s.replace("**", "").replace("__", "").replace("`", "")
    s = re.sub(r"\s+", " ", s).strip(" -:–—|>")
    return s.strip()


def norm_words(text):
    s = HANDLE_RE.sub(" ", clean_text(text).lower())
    s = re.sub(r"[^a-z0-9$ ]", " ", s)
    stop = {"the", "a", "an", "and", "or", "to", "of", "for", "on", "in", "with", "we", "our", "it", "is", "be", "this", "that", "into", "by"}
    return [w for w in s.split() if w not in stop]


# ------------------------------------------------------------------ regions
SKIP_KEYS = ["quarter", "okr", "objective", "goal", "legend", "support hero", "support:", "off during",
             "time off", "ooo", "out of office", "team prs", "are any other teams", "projects", "links",
             "previous sprint", "metrics", "kpi", "on call", "rotation", "notes", "what else did we do"]
PLAN_KEYS = ["plan", "high prio", "low prio", "side quest", "stretch", "priorit", "this sprint", "sprint goal",
             "tasks", "incident follow", "support follow", "other", "must", "nice to have", "focus"]


def heading_of(line):
    """Return (level, text) if the line is a heading-like line, else None."""
    s = line.strip()
    m = re.match(r"^(#{1,6})\s*(.*)$", s)
    if m:
        return len(m.group(1)), m.group(2).strip()
    m = re.match(r"^\*\*([^*]{2,60})\*\*\s*:?\s*$", s)
    if m:
        return 4, m.group(1).strip()
    m = re.match(r"^<summary>(.*?)</summary>$", s, re.I)
    if m:
        return 5, m.group(1).strip()
    if re.match(r"^(retro|plan|high priority|low priority|side quests?|stretch|high prio|low prio)\b[^@]{0,40}:?\s*$", s, re.I):
        return 3, s.rstrip(":")
    return None


def classify_heading(text):
    t = text.lower()
    if "retro" in t:
        return "retro"
    if t.startswith("team ") or re.match(r"^team\b", t):
        return "team"
    for k in PLAN_KEYS:
        if k in t:
            return "plan"
    for k in SKIP_KEYS:
        if k in t:
            return "skip"
    return "other"


def priority_of(text):
    t = text.lower()
    if "stretch" in t:
        return "stretch"
    if "low" in t or "side" in t or "nice" in t:
        return "low"
    if "high" in t or "must" in t:
        return "high"
    if "incident" in t or "support" in t:
        return "follow-up"
    return None


def split_regions(body):
    """Yield (region, priority, line) for every line of a comment.

    region is retro, plan or skip. A retro region runs from its heading to the
    end of the <details> block that opens right after it, or to the next
    heading of the same or a higher level.
    """
    lines = body.replace("\r\n", "\n").split("\n")
    region, level, prio = "plan", 0, None
    in_details_retro, details_depth, pending_details = False, 0, False
    skip_details = 0
    out = []
    for i, line in enumerate(lines):
        s = line.strip()
        low = s.lower()
        # details blocks
        if low.startswith("<details"):
            if pending_details and region == "retro":
                in_details_retro, details_depth = True, 1
                pending_details = False
                continue
            if in_details_retro:
                details_depth += 1
            elif region != "retro":
                # a details block that starts outside the retro: skip it unless its summary says plan
                nxt = lines[i + 1].strip().lower() if i + 1 < len(lines) else ""
                summ = re.match(r"<summary>(.*?)</summary>", nxt)
                skip_details += 1 if not (summ and classify_heading(summ.group(1)) == "plan") else 0
            continue
        if low.startswith("</details"):
            if in_details_retro:
                details_depth -= 1
                if details_depth == 0:
                    in_details_retro = False
                    region, prio = "plan", None
            elif skip_details:
                skip_details -= 1
            continue
        if skip_details and not in_details_retro:
            out.append(("skip", None, line))
            continue
        h = heading_of(line)
        if h and not in_details_retro:
            lv, text = h
            kind = classify_heading(text)
            if kind == "retro":
                region, level, prio = "retro", lv, None
                pending_details = True
                continue
            if region == "retro" and lv > level and kind != "skip":
                prio = priority_of(text) or prio
                continue
            if kind == "team":
                region, level, prio = "skip", lv, None
                continue
            if kind == "plan":
                region, level, prio = "plan", lv, priority_of(text) or prio
                continue
            if kind == "skip":
                region, level, prio = "skip", lv, None
                continue
            # other heading: a group label inside the current region
            if region == "retro":
                continue
            region = "plan" if region != "skip" or lv <= level else region
            continue
        if h and in_details_retro:
            prio = priority_of(h[1]) or prio
            continue
        if pending_details and s and not low.startswith("<details"):
            pending_details = False
        out.append((region, prio, line))
    return out


# -------------------------------------------------------------------- items
ITEM_RE = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+(.*)$")


def _indent(raw):
    return len(raw.replace("\t", "    ")) - len(raw.replace("\t", "    ").lstrip())


def extract_items(regioned, want):
    """Pull item lines from one region. Returns dicts with text, owners, links,
    markers (with sub-line markers rolled up), notes and priority."""
    items = []
    owner_ctx = []          # handles from a bare "@handle" line (owner groups)
    group_ctx = None        # a short group label such as "PersonHog"
    for region, prio, raw in regioned:
        if region != want:
            continue
        s = raw.strip()
        if not s:
            continue
        if re.match(r"^(?:@[\w-]+[\s,&and]*)+:?$", s):
            owner_ctx = handles_in(s)
            continue
        m = ITEM_RE.match(raw)
        ind = _indent(raw)
        body = m.group(2) if m else s
        starts_marked = any(body.lstrip().startswith(t) for t in ALL_MARKERS) or (want == "retro" and markers_in(body))
        is_item = bool(m) or s.startswith("@") or starts_marked
        if not is_item:
            # a plain sentence; in a retro, attach to the last item as a note
            if items and ind > 0:
                items[-1]["notes"].append(clean_text(s))
            continue
        text = clean_text(body)
        words = norm_words(body)
        if ind > 0 and items and items[-1]["indent"] < ind:
            parent = items[-1]
            # parent is a short group label: children are real items
            if parent.get("group_label"):
                pass
            else:
                parent["notes"].append(text)
                parent["sub_markers"] += markers_in(body)
                parent["links"] += links_in(body)
                continue
        if len(words) < 2 and not HANDLE_RE.search(body):
            continue
        handles = handles_in(body)
        label = (len(words) <= 3 and not handles and not markers_in(body) and not links_in(body)
                 and ind == 0)
        if label and want == "plan":
            group_ctx = text
        it = {
            "raw": body.strip()[:400],
            "text": strip_handles(text)[:300],
            "owners": handles or list(owner_ctx),
            "links": links_in(body),
            "markers": markers_in(body),
            "sub_markers": [],
            "notes": [],
            "priority": prio,
            "indent": ind,
            "group": group_ctx if ind > 0 else None,
            "group_label": label,
        }
        if ind == 0 and not label:
            group_ctx = None
        items.append(it)
    # drop group labels that ended up with children; keep a label that has none
    out = []
    for i, it in enumerate(items):
        has_child = i + 1 < len(items) and items[i + 1]["indent"] > it["indent"]
        if it["group_label"] and has_child:
            continue
        if it["group"] and it["group"].lower() not in it["text"].lower():
            it["text"] = f"{it['group']}: {it['text']}"
        out.append(it)
    return out


def parse_comment(body):
    """Return (team_name, plan_items, retro_items, retro_text) for one comment."""
    team = team_of(body)
    reg = split_regions(body)
    plan = extract_items(reg, "plan")
    retro = extract_items(reg, "retro")
    retro_text = "\n".join(line for r, _, line in reg if r == "retro").strip()
    return team, plan, retro, retro_text
