"""Lessons THOMAS learns from the user's corrections.

When the user corrects an action ("no, I meant within this video", "not that, show me the tab"), THOMAS writes one
short rule ("When the user says 'skip ahead' he means jump within the current video (seek_video)") and follows it
from then on: the newest lessons are added to his instructions. Saved in lessons.json; "what have you learned?"
lists them and "forget lesson N" removes one."""
import datetime as dt
import json
import os
import re
import threading

import config

FILE = os.path.join(config.HERE, "lessons.json")
MAX_KEEP = 40          # stored
MAX_PROMPT = 15        # newest ones put in the instructions
_lock = threading.Lock()

CORRECTION = re.compile(r"^\W*(?:(?:hey\s+)?thomas\W+)?(?:no|nope|nah|not that|wrong|that'?s not|that isn'?t|i meant|"
                        r"i said|actually|why did you|you didn'?t|that didn'?t)\b|\bi meant\b|\bnot\b.{0,40}\binstead\b|"
                        r"\binstead of\b|"
                        r"\bnot (?:skip|that|this|what i)\b|\bi want(?:ed)? you to\b.*\bnot\b", re.I)


def load():
    try:
        with open(FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def _save(items):
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items[-MAX_KEEP:], f, indent=1, ensure_ascii=False)
    os.replace(tmp, FILE)


def add(rule, source=""):
    rule = re.sub(r"\s+", " ", rule).strip().strip('"')
    if not rule or len(rule) > 300:
        return False
    with _lock:
        items = load()
        low = rule.lower()
        import difflib
        if any(difflib.SequenceMatcher(None, low, i["rule"].lower()).ratio() > 0.8 for i in items):
            return False                                     # already know it
        items.append({"rule": rule, "learned": dt.date.today().isoformat(), "from": source[:200]})
        _save(items)
    return True


def remove(which):
    with _lock:
        items = load()
        w = str(which).strip().lower()
        keep = []
        removed = []
        for i, it in enumerate(items, 1):
            if w == "all" or w == str(i) or (len(w) > 3 and w in it["rule"].lower()):
                removed.append(it["rule"])
            else:
                keep.append(it)
        _save(keep)
    return removed


def prompt_block():
    items = load()[-MAX_PROMPT:]
    if not items:
        return ""
    return ("LESSONS FROM HIS CORRECTIONS (follow these; they override the general rules):\n"
            + "\n".join(f"- {i['rule']}" for i in items))


def is_correction(text):
    return bool(CORRECTION.search(text or ""))
