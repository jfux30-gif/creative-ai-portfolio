"""Proactive THOMAS: reminders, recurring schedules, routines (your own multi-step commands), event alerts,
folder watching, health warnings and a morning briefing. Everything is saved in schedule.json, so it
survives restarts.

  reminder : "remind me to stretch in 20 minutes", "every weekday at 9am tell me the weather"
  routine  : "gaming time" = open Steam, open Discord, play my playlist Chill Mix
  alert    : "tell me when the GPU goes over 85 degrees", "tell me when Roblox closes"
"""
import datetime as dt
import json
import os
import re
import threading
import time
import uuid

import psutil

import config
import log

FILE = os.path.join(config.HERE, "schedule.json")
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_lock = threading.RLock()
_data = {"reminders": [], "routines": {}, "alerts": [], "watch": [], "briefing_done": ""}
_hooks = {"say": print, "run": print, "busy": lambda: False}


# ------------------------------------------------------------------ storage
def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            _data.update(json.load(f))
    except FileNotFoundError:
        pass
    except Exception:
        log.error("schedule load")


def _save():
    with _lock:
        tmp = FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_data, f, indent=1)
        os.replace(tmp, FILE)


# ------------------------------------------------------------------ understanding times
def _clock(text):
    """'9', '9am', '9:30 pm', 'noon' -> (hour, minute) or None."""
    t = text.strip().lower()
    if t in ("noon", "midday"):
        return 12, 0
    if t == "midnight":
        return 0, 0
    m = re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?$", t)
    if not m:
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").replace(".", "")
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    return (h, mi) if h < 24 and mi < 60 else None


def parse_when(phrase, now=None):
    """Natural time -> (first datetime, repeat rule or None). Raises ValueError if it can't be understood."""
    now = now or dt.datetime.now()
    p = re.sub(r"\s+", " ", (phrase or "").lower().strip().rstrip("."))
    p = p.replace("a.m.", "am").replace("p.m.", "pm")
    # ---- repeating
    m = re.match(r"^every (\d+) (minute|minutes|min|mins|hour|hours)$", p)
    if m:
        n = int(m.group(1)) * (60 if m.group(2).startswith("h") else 1)
        return now + dt.timedelta(minutes=n), f"every {n} minutes"
    m = re.match(r"^(?:every|each) (day|morning|evening|night|weekday|weekend day|"
                 r"monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?(?: (?:at|@) (.+))?$", p) \
        or re.match(r"^(daily|weekdays|weekends)(?: (?:at|@) (.+))?$", p)
    if m:
        what, at = m.group(1), m.group(2)
        default = {"morning": "8am", "evening": "6pm", "night": "9pm"}.get(what, "9am")
        hm = _clock(at or default)
        if not hm:
            raise ValueError(f"couldn't understand the time '{at}'")
        if what in ("morning", "evening", "night") and at and not re.search(r"am|pm", at):
            if what != "morning" and hm[0] < 12:
                hm = (hm[0] + 12, hm[1])
        rule = {"day": "daily", "morning": "daily", "evening": "daily", "night": "daily", "daily": "daily",
                "weekday": "weekdays", "weekdays": "weekdays", "weekend day": "weekends", "weekends": "weekends"
                }.get(what, f"weekly:{what}")
        return _next(rule, hm, now), rule
    # ---- one time
    p2 = re.sub(r"\b(tonight|this evening)\b(?: at)?\s*(\d{1,2}(?::\d{2})?)(?!\s*[ap]m)", r"today at \2 pm", p)
    p2 = re.sub(r"\b(tonight|this evening)\b", "today at 8 pm", p2)
    p2 = re.sub(r"\bthis morning\b", "today", p2)
    p2 = re.sub(r"\btomorrow morning\b", "tomorrow at 9am", p2)
    p2 = re.sub(r"\btomorrow (?:night|evening)\b", "tomorrow at 8pm", p2)
    p2 = re.sub(r"\bin an? (hour|minute)\b", r"in 1 \1", p2)
    p2 = re.sub(r"\bin half an hour\b", "in 30 minutes", p2)
    when = None
    m = re.match(r"^(?:(today|tomorrow)\s+)?(?:at|@)\s*(.+)$", p2)
    hm = _clock(m.group(2)) if m else None
    if hm:                                       # "at 9" is a clock time, not September
        when = now.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
        if m.group(1) == "tomorrow":
            when += dt.timedelta(days=1)
    if when is None:
        import dateparser
        when = dateparser.parse(p2, settings={"PREFER_DATES_FROM": "future", "RETURN_AS_TIMEZONE_AWARE": False,
                                              "RELATIVE_BASE": now})
    if when is None:
        hm = _clock(re.sub(r"^(at|@)\s*", "", p2))
        if hm:
            when = now.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
    if when is None:
        raise ValueError(f"couldn't understand when '{phrase}' is")
    if (when.hour, when.minute) == (0, 0) and not re.search(r"\d\s*(?::\d\d)?\s*(?:am|pm)|\bat\b|midnight|:\d\d|"
                                                             r"\bin \d|\bin an?\b", p):
        when = when.replace(hour=9)              # "on December 11th" -> that morning, not midnight
    if when <= now:                              # "at 9" when it's already 10 -> tomorrow (or tonight for pm)
        if when.date() == now.date() and when.hour < 12 and when.replace(hour=when.hour + 12) > now \
                and not re.search(r"(?:\d|\b)am\b|noon|midnight", p):
            when = when.replace(hour=when.hour + 12)
        else:
            when += dt.timedelta(days=1)
    return when, None


def _next(rule, hm, after):
    """Next time a repeating rule fires after `after`."""
    if rule.startswith("every "):
        return after + dt.timedelta(minutes=int(rule.split()[1]))
    t = after.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
    for _ in range(8):
        if t > after:
            wd = t.weekday()
            if rule == "daily" or (rule == "weekdays" and wd < 5) or (rule == "weekends" and wd >= 5) \
                    or (rule.startswith("weekly:") and DAYS[wd] == rule.split(":")[1]):
                return t
        t += dt.timedelta(days=1)
    return t


def _speak_time(t):
    now = dt.datetime.now()
    day = "today" if t.date() == now.date() else "tomorrow" if t.date() == (now + dt.timedelta(days=1)).date() \
        else t.strftime("%A %B %d")
    return f"{day} at {t.strftime('%I:%M %p').lstrip('0')}"


# ------------------------------------------------------------------ reminders
def add_reminder(text, when, do=None):
    first, rule = parse_when(when)
    r = {"id": uuid.uuid4().hex[:6], "text": text.strip(), "at": first.isoformat(timespec="seconds"),
         "repeat": rule, "hm": [first.hour, first.minute], "do": (do or "").strip() or None}
    with _lock:
        _data["reminders"].append(r)
        _save()
    return {"status": "scheduled", "what": r["text"], "first_time": _speak_time(first),
            "repeats": rule or "no", "will_run_command": r["do"]}


def list_reminders():
    with _lock:
        items = sorted(_data["reminders"], key=lambda r: r["at"])
    return [{"what": r["text"], "when": _speak_time(dt.datetime.fromisoformat(r["at"])),
             "repeats": r["repeat"] or "no", "runs": r["do"]} for r in items]


def cancel_reminder(text):
    key = (text or "").lower().strip()
    with _lock:
        keep = [r for r in _data["reminders"] if key not in (r["text"] + " " + (r["do"] or "")).lower()]
        gone = len(_data["reminders"]) - len(keep)
        if key in ("all", "everything", "all reminders"):
            keep, gone = [], len(_data["reminders"])
        _data["reminders"] = keep
        _save()
    return {"status": "cancelled" if gone else "not_found", "removed": gone}


def _fire_due():
    now = dt.datetime.now()
    due = []
    with _lock:
        for r in list(_data["reminders"]):
            at = dt.datetime.fromisoformat(r["at"])
            if at <= now:
                due.append(r)
                if r["repeat"]:
                    nxt = _next(r["repeat"], tuple(r["hm"]), max(now, at))
                    r["at"] = nxt.isoformat(timespec="seconds")
                else:
                    _data["reminders"].remove(r)
        if due:
            _save()
    for r in due:
        log.event("reminder", text=r["text"], runs=r["do"])
        if r["do"]:
            _hooks["run"]("[Scheduled] " + r["do"])          # marked, so it can't schedule itself again
        else:
            _hooks["say"](f"Reminder: {r['text']}.")


# ------------------------------------------------------------------ routines ("skills")
def add_routine(name, steps):
    name = name.strip().lower()
    steps = [s.strip() for s in (steps if isinstance(steps, list) else re.split(r"[;\n]|, then | then ", steps))
             if s and s.strip()]
    if not name or not steps:
        return {"status": "error", "reason": "A routine needs a name and at least one step."}
    with _lock:
        _data["routines"][name] = steps
        _save()
    return {"status": "saved", "routine": name, "steps": steps,
            "how_to_run": f"say '{name}' or 'run {name}'"}


def list_routines():
    with _lock:
        return dict(_data["routines"])


def delete_routine(name):
    with _lock:
        gone = _data["routines"].pop((name or "").strip().lower(), None)
        _save()
    return {"status": "deleted" if gone else "not_found"}


def match_routine(text):
    """'gaming time' / 'Thomas, run gaming time' / 'start the morning routine' -> routine name or None."""
    t = re.sub(r"^\W*(?:(?:hey|ok|okay|yo)\W+)?(?:thomas\W+)?(?:(?:can you|could you|please)\s+)?", "", text.lower())
    t = re.sub(r"^(?:run|start|do|activate|begin|launch)\s+(?:the\s+|my\s+)?", "", t)
    t = re.sub(r"\s+(?:routine|mode|please|now)\W*$|\W+$", "", t).strip()
    with _lock:
        for name in _data["routines"]:
            if t == name or t == re.sub(r"\s+(routine|mode)$", "", name):
                return name
    return None


def run_routine(name):
    with _lock:
        steps = _data["routines"].get((name or "").strip().lower())
    if not steps:
        return {"status": "not_found", "routines": list(_data["routines"])}
    for s in steps:
        _hooks["run"](s)                          # queued: each step goes through THOMAS in order
    return {"status": "running", "routine": name, "steps": steps}


# ------------------------------------------------------------------ alerts (event-driven)
METRICS = {"cpu": "CPU use %", "ram": "memory use %", "gpu": "GPU use %", "gpu_temp": "GPU temperature C",
           "battery": "battery %", "disk_free": "free space on C: in GB", "process": "a program (by name)"}


def add_alert(metric, condition, value, message="", do=""):
    metric = metric.lower().strip()
    if metric not in METRICS:
        return {"status": "error", "reason": f"metric must be one of {list(METRICS)}"}
    a = {"id": uuid.uuid4().hex[:6], "metric": metric, "cond": condition.lower().strip(), "value": value,
         "text": (message or "").strip(), "do": (do or "").strip() or None, "last": 0, "state": None,
         "once": metric == "process"}
    with _lock:
        _data["alerts"].append(a)
        _save()
    return {"status": "watching", "alert": a}


def list_alerts():
    with _lock:
        return [{k: a[k] for k in ("metric", "cond", "value", "text", "do")} for a in _data["alerts"]]


def remove_alert(text):
    key = (text or "").lower()
    with _lock:
        before = len(_data["alerts"])
        _data["alerts"] = [a for a in _data["alerts"]
                           if key not in f"{a['metric']} {a['value']} {a['text']} {a['do']}".lower()
                           and key not in ("all", "everything")]
        _save()
        return {"status": "removed", "count": before - len(_data["alerts"])}


def metrics():
    m = {"cpu": psutil.cpu_percent(interval=None), "ram": psutil.virtual_memory().percent,
         "disk_free": round(psutil.disk_usage("C:\\").free / 1e9, 1)}
    b = psutil.sensors_battery()
    if b:
        m["battery"], m["plugged"] = b.percent, b.power_plugged
    try:
        import subprocess
        out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5, creationflags=0x08000000).stdout
        g, tmp = [int(x) for x in out.strip().splitlines()[0].split(",")]
        m["gpu"], m["gpu_temp"] = g, tmp
    except Exception:
        pass
    return m


def _procs():
    return {(p.info["name"] or "").lower() for p in psutil.process_iter(["name"])}


def _check_alerts():
    with _lock:
        alerts = list(_data["alerts"])
    if not alerts:
        return
    m, procs = metrics(), None
    fired = False
    for a in alerts:
        if a["metric"] == "process":
            procs = procs if procs is not None else _procs()
            name = str(a["value"]).lower()
            name = name if name.endswith(".exe") else name + ".exe"
            running = any(name.replace(".exe", "") in p for p in procs)
            hit = (a["cond"] in ("starts", "opens", "running") and running and a["state"] is False) or \
                  (a["cond"] in ("stops", "closes", "exits", "ends") and not running and a["state"] is True)
            a["state"] = running
        else:
            v = m.get(a["metric"])
            if v is None:
                continue
            target = float(a["value"])
            hit = v > target if a["cond"] in ("above", "over", ">", "exceeds") else v < target
            if hit and time.time() - a["last"] < 1800:       # once every 30 minutes at most
                hit = False
        if hit:
            a["last"] = time.time()
            fired = True
            msg = a["text"] or f"Heads up: {METRICS[a['metric']]} is {a['cond']} {a['value']}."
            log.event("alert", metric=a["metric"], value=a["value"], message=msg)
            if a["do"]:
                _hooks["run"](a["do"])
            else:
                _hooks["say"](msg)
            if a.get("once"):
                with _lock:
                    if a in _data["alerts"]:
                        _data["alerts"].remove(a)
    with _lock:
        _save() if fired or any(a["metric"] == "process" for a in alerts) else None


# ------------------------------------------------------------------ built-in health warnings
_health_last = {}


def _health():
    if not getattr(config, "HEALTH_WARNINGS", True):
        return
    m = metrics()
    warn = []
    if m.get("battery") is not None and not m.get("plugged") and m["battery"] <= 15:
        warn.append(("battery", f"Battery's at {m['battery']} percent and you're unplugged."))
    if m.get("gpu_temp", 0) >= 90:
        warn.append(("gpu_temp", f"Your graphics card is running hot, {m['gpu_temp']} degrees."))
    if m.get("ram", 0) >= 93:
        warn.append(("ram", f"Memory is nearly full, {m['ram']:.0f} percent used."))
    if m.get("disk_free", 99) < 10:
        warn.append(("disk", f"Only {m['disk_free']} gigabytes left on your C drive."))
    for key, msg in warn:
        if time.time() - _health_last.get(key, 0) > 3600:
            _health_last[key] = time.time()
            log.event("health_warning", message=msg)
            _notice("health", msg, "urgent", key=f"health:{key}:{int(time.time() // 3600)}")


def _notice(kind, text, priority, key=None, summary=None):
    """Speak up through THOMAS's judgement (proactive.py); falls back to speaking right away."""
    try:
        import proactive
        proactive.notice(kind, text, priority, key=key, summary=summary)
    except Exception:
        _hooks["say"](text)


# ------------------------------------------------------------------ folder watching
_seen = {}


def watch_folder(path):
    path = os.path.expandvars(os.path.expanduser(path))
    if not os.path.isdir(path):
        return {"status": "error", "reason": f"No folder at {path}"}
    with _lock:
        if path not in _data["watch"]:
            _data["watch"].append(path)
            _save()
    _seen[path] = _snapshot(path)
    return {"status": "watching", "folder": path}


def unwatch_folder(path):
    with _lock:
        before = len(_data["watch"])
        _data["watch"] = [p for p in _data["watch"] if (path or "").lower() not in p.lower()]
        _save()
    return {"status": "stopped" if len(_data["watch"]) < before else "not_found"}


PARTIAL = (".crdownload", ".part", ".tmp", ".download", ".opdownload", ".partial")


def _snapshot(path):
    try:
        return {e.name: e.stat().st_size for e in os.scandir(path) if e.is_file()}
    except Exception:
        return {}


def _check_folders():
    folders = list(getattr(config, "WATCH_FOLDERS", [])) + list(_data["watch"])
    for raw in folders:
        path = os.path.expandvars(os.path.expanduser(raw if os.path.isabs(raw) else os.path.join("~", raw)))
        if not os.path.isdir(path):
            continue
        now = _snapshot(path)
        before = _seen.get(path)
        _seen[path] = now
        if before is None:
            continue
        new = [n for n in now if n not in before and not n.lower().endswith(PARTIAL) and not n.startswith("~$")]
        if new:
            names = ", ".join(os.path.splitext(n)[0][:40] for n in new[:3])
            more = f" and {len(new) - 3} more" if len(new) > 3 else ""
            log.event("folder_change", folder=path, new=new[:10])
            if os.path.basename(path).lower() == "downloads":
                line = (f"Your download's done: {names}{more}." if len(new) == 1 else
                        f"{len(new)} downloads finished: {names}{more}.")
                _notice("downloads", line, "normal", summary=f"your download finished ({names}{more})")
            else:
                _notice("folder", f"New in {os.path.basename(path)}: {names}{more}.", "normal",
                        summary=f"new in {os.path.basename(path)}: {names}{more}")


# ------------------------------------------------------------------ morning briefing
def _briefing():
    if not getattr(config, "MORNING_BRIEFING", True):
        return
    now = dt.datetime.now()
    today = now.date().isoformat()
    start = _clock(getattr(config, "BRIEFING_TIME", "8am")) or (8, 0)
    if _data.get("briefing_done") == today or (now.hour, now.minute) < start or now.hour >= 14:
        return
    with _lock:
        _data["briefing_done"] = today
        _save()
    label = "Morning briefing" if now.hour < 12 else "Daily briefing"
    extra = ""
    try:
        import google_services
        if google_services.status() == "connected":
            extra = " Also what's on my calendar today (get_calendar) and how many new emails came in since yesterday (check_email)."
    except Exception:
        pass
    _hooks["run"](f"[{label}] In three or four short spoken sentences, without calling it a morning briefing unless "
                  f"it's morning: today's weather, my reminders for today, and anything about the computer that "
                  f"needs attention.{extra} Use your tools.")


# ------------------------------------------------------------------ the loop
EXTRA = []   # (function, every N ticks of 5s) added by other modules, e.g. calendar heads-ups and new-mail checks
def start(say, run, busy=lambda: False):
    """say(text): THOMAS speaks.  run(command): THOMAS handles it like something you said.  busy(): talking?"""
    _hooks.update(say=say, run=run, busy=busy)
    _load()
    for p in list(getattr(config, "WATCH_FOLDERS", [])) + list(_data["watch"]):
        full = os.path.expandvars(os.path.expanduser(p if os.path.isabs(p) else os.path.join("~", p)))
        _seen[full] = _snapshot(full)
    psutil.cpu_percent(interval=None)
    threading.Thread(target=_loop, daemon=True, name="scheduler").start()


def _loop():
    tick = 0
    while True:
        time.sleep(5)
        tick += 1
        for fn, every in ((_fire_due, 2), (_check_folders, 3), (_check_alerts, 6), (_health, 24), (_briefing, 12),
                          *EXTRA):
            if tick % every == 0:
                try:
                    fn()
                except Exception:
                    log.error(f"scheduler {fn.__name__}")
