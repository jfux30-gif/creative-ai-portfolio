"""THOMAS reviews his own day.

Before a day's log is deleted (logs are kept for one day only), and whenever the user asks "what went wrong today?",
THOMAS goes through the log and writes reports/self-review_YYYY-MM-DD.md: crashes, tools that failed, times he was
corrected, things he said he couldn't do, very slow replies and repeated answers. Things he couldn't do are also
added to reports/wishlist.md, so missing abilities pile up in one place instead of being forgotten.
Nothing leaves the PC."""
import collections
import datetime as dt
import json
import os
import re

import config

REPORTS = os.path.join(os.path.dirname(config.HERE), "reports")
WISHLIST = os.path.join(REPORTS, "wishlist.md")
CANT = re.compile(r"\b(i can'?t|i cannot|i'm not able|i am not able|i don'?t have (a|any) way|i couldn'?t|"
                  r"isn'?t something i can|not something i can|no tool)\b", re.I)
SLOW = 20


def _turns(path):
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except Exception:
                    pass
    except OSError:
        pass
    return out


def analyse(path):
    ev = _turns(path)
    turns = [e for e in ev if e.get("event") == "turn"]
    found = collections.defaultdict(list)
    prev = None
    try:
        import lessons
    except Exception:
        lessons = None
    for t in turns:
        you, said = t.get("you", ""), t.get("thomas", "")
        acts = t.get("actions") or []
        if t.get("error"):
            found["Crashes"].append(f"\"{you}\" -> {t['error']}")
        for a in acts:
            r = a.get("result") if isinstance(a.get("result"), dict) else {}
            st = str(r.get("status", "")).lower()
            if r.get("error") or st in ("error", "failed", "not_found"):
                found["Tools that failed"].append(f"\"{you}\" -> {a.get('tool')}: {r.get('reason') or r.get('error') or st}")
        if lessons and prev and lessons.is_correction(you) and prev.get("actions"):
            did = ", ".join(a.get("tool", "") for a in prev["actions"])
            found["Corrected by the user"].append(f"\"{prev.get('you')}\" -> {did}; then he said \"{you}\"")
        if CANT.search(said) and not any(not (a.get("result") or {}).get("error") for a in acts if isinstance(a.get("result"), dict)):
            found["Things he couldn't do"].append(f"\"{you}\" -> \"{said[:160]}\"")
        if (t.get("reply_done_sec") or 0) > SLOW:
            found["Slow replies (over 20 s)"].append(f"\"{you}\" took {t['reply_done_sec']} s")
        if prev and said and said == prev.get("thomas") and not acts and len(said) > 15 and \
                not said.startswith("Something went wrong"):
            found["Repeated himself"].append(f"\"{you}\" -> \"{said[:120]}\"")
        prev = t
    errors = [e for e in ev if e.get("event") == "error"]
    return {"turns": len(turns), "errors": len(errors), "found": found}


def write_report(path, day=None):
    day = day or os.path.basename(path).split(".")[0]
    a = analyse(path)
    if not a["turns"]:
        return None
    os.makedirs(REPORTS, exist_ok=True)
    out = os.path.join(REPORTS, f"self-review_{day}.md")
    lines = [f"# THOMAS self-review, {day}", "",
             f"{a['turns']} conversations. Problems found: "
             + (", ".join(f"{k.lower()} ({len(v)})" for k, v in a["found"].items()) or "none") + ".", ""]
    for k, v in a["found"].items():
        lines.append(f"## {k}")
        lines += [f"- {x}" for x in v[:30]]
        lines.append("")
    lines.append("_Give this file to whoever works on THOMAS: it lists exactly what to fix._")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    cant = a["found"].get("Things he couldn't do", [])
    if cant:
        old = open(WISHLIST, encoding="utf-8").read() if os.path.exists(WISHLIST) else \
            "# Things the user asked THOMAS for that he couldn't do yet\n\n"
        new = [f"- {day}: {c}" for c in cant if c.split(" -> ")[0] not in old]
        if new:
            with open(WISHLIST, "w", encoding="utf-8") as f:
                f.write(old.rstrip() + "\n" + "\n".join(new) + "\n")
    return out


def review_today():
    import log
    path = os.path.join(log.DIR, f"{dt.date.today()}.jsonl")
    out = write_report(path)
    a = analyse(path)
    return {"report": out, "conversations": a["turns"],
            "problems": {k: len(v) for k, v in a["found"].items()},
            "examples": {k: v[:3] for k, v in a["found"].items()}}
