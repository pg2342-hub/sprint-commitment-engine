"""Match a sprint's plan items to the retro lines a team posted after it (code only)."""
from difflib import SequenceMatcher

from .parse import code_status, norm_words

MATCH_MIN = 0.62
CARRY_MIN = 0.8  # same item carried into the next plan; 0.6 linked different subtasks with a shared prefix


def similarity(a, b):
    wa, wb = norm_words(a), norm_words(b)
    if not wa or not wb:
        return 0.0
    seq = SequenceMatcher(None, " ".join(wa), " ".join(wb)).ratio()
    sa, sb = set(wa), set(wb)
    jac = len(sa & sb) / len(sa | sb)
    contain = len(sa & sb) / min(len(sa), len(sb))
    return max(seq, jac, 0.9 * contain if min(len(sa), len(sb)) >= 3 else 0)


def best_match(item, retro_items):
    best, score = None, 0.0
    for r in retro_items:
        s = similarity(item["text"], r["text"])
        if item["owners"] and r["owners"] and set(item["owners"]) & set(r["owners"]):
            s += 0.05
        if s > score:
            best, score = r, s
    return best, round(score, 3)


def match_items(plan_items, retro_items):
    """Attach a code status to each plan item where a marked retro line matches it.

    Sets item["code_status"] (kept / partial / slipped / dropped / None),
    item["retro_line"], item["match_score"] and item["match_source"].
    """
    used = {}
    for it in plan_items:
        r, s = best_match(it, retro_items)
        it["match_score"] = s
        it["retro_line"] = r["raw"] if r and s >= MATCH_MIN else None
        st = code_status(r["markers"] + r["sub_markers"]) if r and s >= MATCH_MIN else None
        it["code_status"] = st
        it["retro_markers"] = (r["markers"] + r["sub_markers"]) if r and s >= MATCH_MIN else None
        it["match_source"] = "code" if st else None
        if r and s >= MATCH_MIN:
            used[id(r)] = used.get(id(r), 0) + 1
    return plan_items


def carried_from(item, prev_items):
    """Best fuzzy match of this plan item in the previous sprint's plan (same team)."""
    best, score = None, 0.0
    for p in prev_items:
        s = similarity(item["text"], p["text"])
        if s > score:
            best, score = p, s
    return (best, round(score, 3)) if score >= CARRY_MIN else (None, round(score, 3))
