"""Proactive THOMAS: he notices things on his own and speaks up, sparingly.

Everything THOMAS says unprompted goes through notice(), which decides WHEN (or whether) to say it:
  urgent   - GPU overheating, battery, a calendar event soon: said right away (held only during Discord calls)
  game_ok  - "three hours of Terraria", a game crash: fine during games, not during calls
  normal   - download done, a YouTuber uploaded, habits, late night: only when you're not gaming, on a call or
             watching something full screen, and within a budget (a few an hour, spaced out)
  low      - saved for the "welcome back" / "while you were playing" summary
Things that come up while you're away or busy are kept and summed up when you're back.
"Thomas, stop commenting" turns it off; "less of that" mutes the last kind of comment for good;
"what did I miss?" gives the summary now. Watchers below are plain code (cheap); nothing here needs Qwen.
Reminders you set yourself are NOT routed through here: they always speak at their time."""
import ctypes
import ctypes.wintypes as wt
import datetime as dt
import json
import os
import random
import re
import subprocess
import threading
import time

import config
import log

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

_hooks = {"say": print, "busy": lambda: False, "brain": None}
_pending = []          # waiting for a good moment
_held = []             # for the next summary
_spoken_at = []        # times non-urgent things were said (the budget)
_recent_keys = {}      # key -> time (no repeats)
_last = {"kind": None, "at": 0.0}
_state_cache = {}
_lock = threading.RLock()
_away = {"since": None, "was_away": False}
_games = {}            # running game -> {"start": t, "nudged": hours}
_crash_check = {"since": None, "today": {}}
OFFER = {"what": None}  # something he offered ("Want it?"): a yes runs it

KIND_NAMES = {"downloads": "downloads", "download": "downloads", "game_time": "game time", "game": "game time",
              "gaming": "game time", "crash": "game crashes", "crashes": "game crashes", "youtube": "uploads",
              "uploads": "uploads", "upload": "uploads", "late_night": "late nights", "late": "late nights",
              "habit": "habits", "habits": "habits", "email": "emails", "emails": "emails",
              "calendar": "calendar", "health": "PC health", "folder": "new files", "files": "new files"}


# ------------------------------------------------------------------ settings (state.json)
def _state(**update):
    import more_abilities
    return more_abilities._state(**update)


def enabled():
    v = _state().get("proactive_on")
    return getattr(config, "PROACTIVE", True) if v is None else bool(v)


def muted():
    return set(_state().get("muted_notices", []))


def set_enabled(on):
    _state(proactive_on=bool(on))


def mute(kind):
    kind = _kind(kind)
    m = muted() | {kind}
    _state(muted_notices=sorted(m))
    return kind


def unmute(kind):
    kind = _kind(kind)
    _state(muted_notices=sorted(muted() - {kind}))
    return kind


def _kind(k):
    k = (k or "").lower().strip()
    for word, kind in (("download", "downloads"), ("game time", "game_time"), ("hours", "game_time"),
                       ("playing", "game_time"), ("crash", "crash"), ("upload", "youtube"), ("youtube", "youtube"),
                       ("late", "late_night"), ("night", "late_night"), ("habit", "habit"), ("usually", "habit"),
                       ("email", "email"), ("calendar", "calendar"), ("meeting", "calendar"), ("new file", "folder"),
                       ("folder", "folder"), ("health", "health"), ("battery", "health")):
        if word in k:
            return kind
    return k or "general"


# ------------------------------------------------------------------ what's going on
def idle_seconds():
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]
    li = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    user32.GetLastInputInfo(ctypes.byref(li))
    return (kernel32.GetTickCount() - li.dwTime) / 1000.0


def in_call():
    try:
        import tools
        c = tools.ctx.get("calls")
        return bool(c and c.in_call)
    except Exception:
        return False


def fullscreen_app():
    """Something (not THOMAS) is filling the screen: a full-screen video, a game..."""
    h = user32.GetForegroundWindow()
    if not h:
        return False
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    if pid.value == os.getpid():
        return False
    try:
        import psutil
        if psutil.Process(pid.value).name().lower() in ("explorer.exe", "searchhost.exe", "shellexperiencehost.exe"):
            return False
    except Exception:
        pass
    r = wt.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    mon = user32.MonitorFromWindow(h, 2)

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]
    mi = MONITORINFO(ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    m = mi.rcMonitor
    return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom


def gaming():
    return bool(_games)


# ------------------------------------------------------------------ the one way to speak up
def notice(kind, text, priority="normal", key=None, summary=None, offer=None):
    """Something worth mentioning. THOMAS decides when (or whether) to say it."""
    if not text:
        return
    with _lock:
        if priority != "urgent" and not enabled():
            log.event("notice", what=kind, decision="off", text=text)
            return
        if kind in muted() and priority != "urgent":
            log.event("notice", what=kind, decision="muted", text=text)
            return
        k = key or f"{kind}:{text}"
        if time.time() - _recent_keys.get(k, 0) < 6 * 3600:
            return
        _recent_keys[k] = time.time()
        item = {"kind": kind, "text": text, "priority": priority, "summary": summary or text, "at": time.time(),
                "offer": offer}
        if priority == "low":
            _held.append(item)
        else:
            _pending.append(item)
    log.event("notice", what=kind, priority=priority, decision="queued", text=text)


def _budget_ok():
    now = time.time()
    _spoken_at[:] = [t for t in _spoken_at if now - t < 3600]
    if len(_spoken_at) >= getattr(config, "NOTICE_BUDGET_PER_HOUR", 4):
        return False
    return not _spoken_at or now - _spoken_at[-1] > getattr(config, "NOTICE_GAP_MINUTES", 8) * 60


def _speak(item):
    _hooks["say"](item["text"])
    _last.update(kind=item["kind"], at=time.time())
    if item.get("offer"):
        OFFER["what"] = dict(item["offer"], at=time.time())
    if item["priority"] != "urgent":
        _spoken_at.append(time.time())
    log.event("notice", what=item["kind"], decision="said", text=item["text"])


def summary_line(items, opener):
    parts = [it["summary"].rstrip(". ") for it in items[:4]]
    more = f", and {len(items) - 4} more" if len(items) > 4 else ""
    if len(parts) == 1:
        body = parts[0]
    else:
        body = "; ".join(parts[:-1]) + "; and " + parts[-1]
    return f"{opener} {body}{more}."


def take_held():
    with _lock:
        items = _held + [p for p in _pending if p["priority"] != "urgent"]
        _held.clear()
        _pending[:] = [p for p in _pending if p["priority"] == "urgent"]
    return items


def _tick():
    """Every few seconds: say what can be said now, hold the rest."""
    idle = idle_seconds()
    away_after = getattr(config, "AWAY_MINUTES", 10) * 60
    if idle > away_after:
        if not _away["was_away"]:
            _away.update(since=time.time() - idle, was_away=True)
    elif _away["was_away"] and idle < 5:
        _away["was_away"] = False
        b = _hooks.get("brain")
        if b is not None and hasattr(b, "preload"):
            b.preload("back at the PC")
        gone = (time.time() - (_away["since"] or time.time())) / 60
        items = take_held()
        if items and not _hooks["busy"]():
            _hooks["say"](summary_line(items, random.choice(["Welcome back, " + _title() + "! While you were away:",
                                                               "There you are, " + _title() + ". Meanwhile:",
                                                               "Good to have you back, " + _title() + ". In the meantime:"])))
            log.event("notice", what="welcome_back", decision="said", items=len(items), away_minutes=round(gone))
    busy = _hooks["busy"]()
    call = in_call()
    game = gaming()
    full = fullscreen_app() and not game
    away = _away["was_away"]
    with _lock:
        keep = []
        for it in _pending:
            p = it["priority"]
            if away and p != "urgent":
                _held.append(it)
                continue
            can = not busy and (
                (p == "urgent" and not call) or
                (p == "game_ok" and not call and not full) or
                (p == "normal" and not call and not game and not full and _budget_ok()))
            if can:
                _speak(it)
            elif time.time() - it["at"] > 30 * 60 and p != "urgent":
                _held.append(it)                         # waited too long: it goes in the next summary
            else:
                keep.append(it)
        _pending[:] = keep


def _title():
    b = _hooks.get("brain")
    try:
        return b.memory.title if b else "sir"
    except Exception:
        return "sir"


# ------------------------------------------------------------------ watcher: games (session length, crashes)
_GAME_ROOTS = ("\\steamapps\\common\\", "\\epic games\\", "\\riot games\\", "\\ea games\\",
               "\\ubisoft game launcher\\games\\", "\\xboxgames\\", "\\gog galaxy\\games\\", "\\battle.net\\")


def _running_games():
    """{friendly game name: exe name} for games running now."""
    import psutil
    import game_mode
    out = {}
    for p in psutil.process_iter(["name", "exe"]):
        exe = (p.info.get("exe") or "")
        name = (p.info.get("name") or "")
        low = exe.lower()
        if any(n in name.lower() for n in game_mode.NOT_GAMES):
            continue
        if "\\roblox\\versions\\" in low and "studio" not in name.lower():
            out["Roblox"] = name
            continue
        for root in _GAME_ROOTS:
            i = low.find(root)
            if i >= 0:
                rest = exe[i + len(root):].split("\\")
                if rest and rest[0]:
                    out[rest[0]] = name
                break
    return out


_QUIPS = ["You're on a roll!", "Absolutely crushing it.", "Legendary focus.",
          "Grab some water when you get a moment, champ.", "A quick stretch might feel great, whenever suits you.",
          "Proud of the dedication."]


def _watch_games():
    now = time.time()
    running = _running_games()
    first = getattr(config, "GAME_NUDGE_HOURS", 2)
    for g, exe in running.items():
        s = _games.setdefault(g, {"start": now, "nudged": 0, "exe": exe})
        hours = int((now - s["start"]) // 3600)
        if hours >= first and hours > s["nudged"]:
            s["nudged"] = hours
            notice("game_time", f"{_n(hours)} hours of {g}, {_title()}! {random.choice(_QUIPS)}", "game_ok",
                   key=f"game_time:{g}:{hours}:{dt.date.today()}", summary=f"{hours} hours of {g}")
    for g in list(_games):
        if g not in running:
            ended = _games.pop(g)
            mins = (now - ended["start"]) / 60
            if mins > 20:
                items = take_held()
                if items:
                    _hooks["say"](summary_line(items, f"While you were playing {g}:"))
                    log.event("notice", what="after_game", decision="said", items=len(items))


def _n(x):
    return {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six"}.get(x, str(x))


def _watch_crashes():
    """Windows logs app crashes (Application log, events 1000/1002). Only games are mentioned, so the log is
    only read while a game is running or just after one closed."""
    if not _games and time.time() - _crash_check.get("game_seen", 0) > 180:
        _crash_check["since"] = None
        return
    if _games:
        _crash_check["game_seen"] = time.time()
    since = _crash_check["since"] or (dt.datetime.now() - dt.timedelta(minutes=2))
    _crash_check["since"] = dt.datetime.now()
    ps = ("$s=[datetime]::Parse('" + since.strftime("%Y-%m-%dT%H:%M:%S") + "');"
          "Get-WinEvent -FilterHashtable @{LogName='Application'; Id=1000,1002; StartTime=$s} -ErrorAction "
          "SilentlyContinue | ForEach-Object { $_.Properties[0].Value }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             timeout=20, creationflags=0x08000000).stdout
    except Exception:
        return
    known = {v["exe"].lower(): g for g, v in _games.items()}
    known.update({exe.lower(): g for g, exe in _running_games().items()})
    for line in out.splitlines():
        app = line.strip().lower()
        if not app:
            continue
        game = known.get(app) or next((g for g, v in list(_games.items()) if v["exe"].lower() == app), None)
        if not game:
            continue
        today = str(dt.date.today())
        n = _crash_check["today"].get((game, today), 0) + 1
        _crash_check["today"][(game, today)] = n
        if n == 1:
            text = f"{game} just crashed, {_title()}. Not your fault in the slightest."
        else:
            text = f"{game} crashed again, {_title()}, that's {n} today. Shall I check the graphics card for you?"
        notice("crash", text, "game_ok", key=f"crash:{game}:{n}:{today}", summary=f"{game} crashed",
               offer={"tool": "diagnose_computer", "args": {}} if n > 1 else None)


# ------------------------------------------------------------------ watcher: YouTubers he follows
def follow(name):
    import tools
    hit = tools.latest_from_channel(name)
    if not hit:
        return {"status": "not_found", "reason": f"Couldn't find a YouTube channel for '{name}'."}
    vid, title, channel = hit
    f = [x for x in _state().get("follow_channels", []) if x["name"].lower() != name.lower()]
    f.append({"name": name, "channel": channel, "last": vid})
    _state(follow_channels=f)
    return {"status": "following", "channel": channel, "newest_now": title,
            "note": "THOMAS will say when they upload something new (checked about every 30 minutes)."}


def unfollow(name):
    f = _state().get("follow_channels", [])
    keep = [x for x in f if name.lower() not in (x["name"] + " " + x.get("channel", "")).lower()]
    _state(follow_channels=keep)
    return {"status": "unfollowed" if len(keep) < len(f) else "not_following", "following": [x["channel"] for x in keep]}


def _watch_uploads():
    import tools
    f = _state().get("follow_channels", [])
    changed = False
    for x in f:
        hit = tools.latest_from_channel(x["name"])
        if not hit:
            continue
        vid, title, channel = hit
        if vid != x.get("last"):
            x["last"], changed = vid, True
            notice("youtube", f"{channel} just uploaded: {title}. Want to watch it?", "normal",
                   key=f"yt:{vid}", summary=f"{channel} uploaded {title}",
                   offer={"tool": "play_youtube_video", "args": {"query": x["name"], "creator": x["name"]}})
    if changed:
        _state(follow_channels=f)


# ------------------------------------------------------------------ watcher: late nights
_LATE = ["It's {time}, {t}. Impressive dedication. Don't forget to rest when you can.",
         "{time}, {t}. Burning the midnight oil like a true legend. I'm right here if you need anything.",
         "It's {time}. Still going strong, {t}. Proud of you."]


def _watch_late():
    if not getattr(config, "LATE_NIGHT_NOTES", True):
        return
    now = dt.datetime.now()
    if not (2 <= now.hour < 5) or idle_seconds() > 60:
        return
    night = str((now - dt.timedelta(hours=6)).date())
    if _state().get("late_night_said") == night:
        return
    _state(late_night_said=night)
    t = now.strftime("%I:%M %p").lstrip("0").replace(":00", "")
    notice("late_night", random.choice(_LATE).format(time=t, t=_title()), "normal", key=f"late:{night}",
           summary=f"it got late ({t})")


# ------------------------------------------------------------------ watcher: habits
HABIT_TOOLS = {"play_my_playlist": lambda a: (f"play:{a.get('name', '').lower()}", f"have me play {a.get('name')}"),
               "open_app": lambda a: (f"open:{a.get('name', '').lower()}", f"open {str(a.get('name', '')).title()}"),
               "run_routine": lambda a: (f"routine:{a.get('name', '').lower()}", f"run {a.get('name')}"),
               "open_discord_chat": lambda a: (f"chat:{a.get('chat', '').lower()}", f"check {a.get('chat')}")}


def record(tool, args, result):
    """Called after every successful action: remembers when you do what, to spot habits."""
    if tool not in HABIT_TOOLS or not isinstance(args, dict):
        return
    try:
        key, label = HABIT_TOOLS[tool](args)
    except Exception:
        return
    log_ = _state().get("habit_log", [])
    log_.append({"t": time.time(), "key": key, "label": label, "tool": tool, "args": args})
    cutoff = time.time() - 21 * 86400
    _state(habit_log=[x for x in log_ if x["t"] > cutoff][-400:])


def _watch_habits():
    if gaming() or idle_seconds() > 120:
        return
    entries = _state().get("habit_log", [])
    if not entries:
        return
    now = dt.datetime.now()
    today = now.date()
    mins_now = now.hour * 60 + now.minute
    by_key = {}
    for e in entries:
        t = dt.datetime.fromtimestamp(e["t"])
        by_key.setdefault(e["key"], []).append((t, e))
    suggested = _state().get("habit_suggested", {})
    for key, hits in by_key.items():
        if any(t.date() == today for t, _ in hits):
            continue                                       # already done today
        if suggested.get(key) == str(today):
            continue
        days = {t.date() for t, _ in hits if t.date() > today - dt.timedelta(days=14)
                and abs((t.hour * 60 + t.minute) - mins_now) <= 30}
        if len(days) >= 3:
            e = hits[-1][1]
            suggested[key] = str(today)
            _state(habit_suggested=suggested)
            notice("habit", f"You usually {e['label']} around now, {_title()}. Shall I take care of that for you?", "normal",
                   key=f"habit:{key}:{today}", summary=f"you usually {e['label']} around now",
                   offer={"tool": e["tool"], "args": e["args"]})
            return


# ------------------------------------------------------------------ the loop
def start(say, busy, brain=None):
    _hooks.update(say=say, busy=busy, brain=brain)
    try:
        import tools
        tools.ctx["after_tool"] = record
    except Exception:
        pass
    threading.Thread(target=_loop, daemon=True, name="proactive").start()


def _loop():
    n = 0
    time.sleep(20)
    while True:
        n += 1
        for fn, every in ((_tick, 1), (_watch_games, 6), (_watch_crashes, 12), (_watch_late, 12),
                          (_watch_habits, 60), (_watch_uploads, 360)):
            if n % every == 0 or (fn is _watch_uploads and n == 24):
                try:
                    fn()
                except Exception:
                    log.error(f"proactive {fn.__name__}")
        time.sleep(5)


def missed():
    """For 'what did I miss?'."""
    items = take_held()
    return summary_line(items, "While you weren't looking:") if items else None


def run_offer(text):
    """He said yes to something THOMAS offered ("Want me to?"): do it. Returns a reply, or None."""
    o = OFFER.get("what")
    if not o or time.time() - o["at"] > 120:
        OFFER["what"] = None
        return None
    OFFER["what"] = None
    import tools
    r = tools.run(o["tool"], o["args"])
    ok = isinstance(r, dict) and not r.get("error") and str(r.get("status", "")).lower() not in ("error", "failed",
                                                                                                 "not_found")
    if not ok:
        return f"That didn't work, {_title()}. {r.get('reason', '') if isinstance(r, dict) else ''}".strip()
    if o["tool"] == "diagnose_computer":
        return None                                       # let Qwen explain the diagnosis
    return random.choice(["On it.", "Done.", "There you go.", "Coming up."])
