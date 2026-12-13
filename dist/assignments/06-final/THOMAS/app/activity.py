"""Memory of your day: what you did on the PC, kept for the last 7 days (rolling: each day only the oldest day
is deleted). Lets THOMAS answer "what was that song I played last night?", "how long did I game this week?",
"what was I doing Tuesday afternoon?".

Every 30 seconds a cheap check notes the app in front, and every minute what's playing (from Windows' own media
controls, the same info as the volume-key pop-up). Only CHANGES are written, one line each, to
activity/YYYY-MM-DD.jsonl (a few hundred KB a day). No screenshots, no keystrokes, nothing leaves the PC.
Private-looking windows (passwords, banking, incognito, password managers) are noted by app name only, and any
app can be left out entirely (ACTIVITY_EXCLUDE_APPS). "Stop remembering what I do" pauses it; "forget today" /
"forget my activity" deletes it."""
import datetime as dt
import json
import os
import re
import subprocess
import threading
import time

import config
import log

DIR = os.path.join(config.HERE, "activity")
PRIVATE = re.compile(r"password|passwort|bank|banking|paypal|venmo|credit card|incognito|inprivate|private brows|"
                     r"1password|bitwarden|keepass|lastpass|dashlane|sign in|log ?in|verification code|2fa|"
                     r"authenticator|tax|medical|patient", re.I)
FRIENDLY = {"chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox", "discord": "Discord", "code": "VS Code",
            "explorer": "File Explorer", "notepad": "Notepad", "winword": "Word", "excel": "Excel",
            "powerpnt": "PowerPoint", "steam": "Steam", "steamwebhelper": "Steam", "spotify": "Spotify",
            "claude": "Claude", "robloxstudiobeta": "Roblox Studio", "robloxplayerbeta": "Roblox",
            "windowsterminal": "Terminal", "obs64": "OBS", "photoshop": "Photoshop", "vlc": "VLC"}
_now = {"app": None, "media": None, "game": None, "away": False}
_lock = threading.Lock()


# ------------------------------------------------------------------ settings
def enabled():
    try:
        import more_abilities
        v = more_abilities._state().get("activity_on")
    except Exception:
        v = None
    return getattr(config, "ACTIVITY_MEMORY", True) if v is None else bool(v)


def set_enabled(on):
    import more_abilities
    more_abilities._state(activity_on=bool(on))


# ------------------------------------------------------------------ writing
def _write(kind, value, detail=""):
    os.makedirs(DIR, exist_ok=True)
    rec = {"t": dt.datetime.now().isoformat(timespec="seconds"), "k": kind, "v": value}
    if detail:
        rec["d"] = detail
    with _lock:
        with open(os.path.join(DIR, f"{dt.date.today()}.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def cleanup():
    """Rolling window: delete only days older than ACTIVITY_DAYS."""
    keep = getattr(config, "ACTIVITY_DAYS", 7)
    oldest = dt.date.today() - dt.timedelta(days=keep - 1)
    if not os.path.isdir(DIR):
        return
    for name in os.listdir(DIR):
        try:
            if dt.date.fromisoformat(name[:10]) < oldest:
                os.remove(os.path.join(DIR, name))
        except (ValueError, OSError):
            pass


# ------------------------------------------------------------------ sensing (cheap)
def _foreground():
    """(app name, window title) of the window in front, or (None, None)."""
    import ctypes
    import ctypes.wintypes as wt
    import psutil
    u = ctypes.windll.user32
    h = u.GetForegroundWindow()
    if not h:
        return None, None
    pid = wt.DWORD()
    u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    if pid.value == os.getpid():
        return None, None                                   # THOMAS himself
    try:
        exe = psutil.Process(pid.value).name().lower().removesuffix(".exe")
    except Exception:
        return None, None
    if exe in ("searchhost", "shellexperiencehost", "lockapp", "startmenuexperiencehost", "applicationframehost"):
        return None, None
    n = u.GetWindowTextLengthW(h)
    b = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(h, b, n + 1)
    title = re.sub(r"\s+-\s+(Google Chrome|Microsoft​? Edge|Mozilla Firefox|Discord)$", "", b.value).strip()
    title = re.sub(r"\s+-\s+(High memory usage|Audio playing|Camera or microphone recording).*$", "", title)
    return FRIENDLY.get(exe, exe.title()), title


_MEDIA_PS = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and
  $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }
[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime] | Out-Null
$mgr = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
foreach ($s in $mgr.GetSessions()) {
  $p = Await ($s.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
  "{0}`t{1}`t{2}`t{3}" -f $s.SourceAppUserModelId, $s.GetPlaybackInfo().PlaybackStatus, $p.Title, $p.Artist
}
"""


def now_playing():
    """[(app, status, title, artist)] from Windows' media controls (YouTube, YouTube Music, Spotify...)."""
    import tempfile
    script = os.path.join(tempfile.gettempdir(), "thomas_media.ps1")
    if not os.path.exists(script) or open(script, encoding="utf-8").read() != _MEDIA_PS:
        with open(script, "w", encoding="utf-8") as f:
            f.write(_MEDIA_PS)
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script],
                           capture_output=True, timeout=15, creationflags=0x08000000)
    except Exception:
        return []
    out = []
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        parts = line.split("\t")
        if len(parts) == 4 and parts[2].strip():
            out.append(tuple(p.strip() for p in parts))
    return out


def _sound_now():
    """Is any app making sound right now? (Windows audio sessions: a cheap check, no PowerShell.)"""
    try:
        import warnings
        import comtypes
        from pycaw.pycaw import AudioUtilities
        warnings.filterwarnings("ignore")
        comtypes.CoInitialize()
        return any(s.State == 1 for s in AudioUtilities.GetAllSessions())
    except Exception:
        return True                                           # can't tell: do the normal check


def _excluded(app, title):
    ex = [a.lower() for a in getattr(config, "ACTIVITY_EXCLUDE_APPS", [])]
    return app and (app.lower() in ex or any(e and e in (title or "").lower() for e in ex))


def _sample(with_media):
    import proactive
    idle = proactive.idle_seconds()
    away = idle > getattr(config, "AWAY_MINUTES", 10) * 60
    if away != _now["away"]:
        _now["away"] = away
        _write("away" if away else "back", "", f"idle {int(idle // 60)} min" if away else "")
    if not away:
        app, title = _foreground()
        if app and not _excluded(app, title):
            detail = "(private)" if PRIVATE.search(title or "") else (title or "")[:90]
            if (app, detail) != _now["app"]:
                _now["app"] = (app, detail)
                _write("app", app, detail)
    games = list(getattr(proactive, "_games", {}).keys())
    game = games[0] if games else None
    if game != _now["game"]:
        if _now["game"]:
            _write("game_end", _now["game"])
        if game:
            _write("game", game)
        _now["game"] = game
    if with_media and not _sound_now() and not _now["media"]:
        with_media = False                                    # nothing playing before or now: skip the check
    if with_media:
        playing = [m for m in now_playing() if m[1].lower() == "playing"] if _sound_now() else []
        cur = (playing[0][2], playing[0][3]) if playing else None
        if cur != _now["media"]:
            _now["media"] = cur
            if cur:
                _write("media", cur[0], cur[1])
            else:
                _write("media_stop", "")


def start():
    def run():
        cleanup()
        n = 0
        while True:
            try:
                if enabled():
                    _sample(with_media=(n % 2 == 0))
                if n % 240 == 0:
                    cleanup()                                  # once every couple of hours
            except Exception:
                log.error("activity")
            n += 1
            time.sleep(30)
    threading.Thread(target=run, daemon=True, name="activity").start()


# ------------------------------------------------------------------ remembering
def _range(when):
    """'today', 'yesterday', 'last night', 'this week', 'tuesday', 'this morning', '3 days ago' -> (start, end, label)."""
    now = dt.datetime.now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    w = (when or "today").lower().strip()
    if w in ("", "today"):
        return today, now, "today"
    if w in ("this morning",):
        return today.replace(hour=5), today.replace(hour=12), "this morning"
    if w in ("this afternoon",):
        return today.replace(hour=12), today.replace(hour=17), "this afternoon"
    if w in ("this evening", "tonight"):
        return today.replace(hour=17), now, "this evening"
    if w == "yesterday":
        return today - dt.timedelta(days=1), today, "yesterday"
    if w in ("last night", "yesterday night", "last evening"):
        start = (today - dt.timedelta(days=1)).replace(hour=17)
        return start, today.replace(hour=6), "last night"
    if w in ("this week", "week", "the past week", "last 7 days", "past week", "recently"):
        return today - dt.timedelta(days=6), now, "the last 7 days"
    m = re.match(r"(\d+|a|one|two|three|four|five|six) days? ago", w)
    if m:
        n = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}.get(m.group(1)) or int(m.group(1))
        d = today - dt.timedelta(days=n)
        return d, d + dt.timedelta(days=1), d.strftime("%A")
    days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    for i, name in enumerate(days):
        if name in w:
            back = (today.weekday() - i) % 7 or 7
            d = today - dt.timedelta(days=back)
            part = ""
            if "morning" in w:
                return d.replace(hour=5), d.replace(hour=12), f"{name.title()} morning"
            if "afternoon" in w:
                return d.replace(hour=12), d.replace(hour=17), f"{name.title()} afternoon"
            if "night" in w or "evening" in w:
                return d.replace(hour=17), d + dt.timedelta(days=1, hours=6), f"{name.title()} night"
            return d, d + dt.timedelta(days=1), name.title() + part
    return today, now, "today"


def _events(start, end):
    out = []
    d = start.date()
    while d <= end.date():
        p = os.path.join(DIR, f"{d}.jsonl")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                for line in f:
                    try:
                        e = json.loads(line)
                        t = dt.datetime.fromisoformat(e["t"])
                        if start <= t < end:
                            e["_t"] = t
                            out.append(e)
                    except Exception:
                        pass
        d += dt.timedelta(days=1)
    return out


def _fmt(minutes):
    if minutes < 1:
        return "under a minute"
    h, m = divmod(int(round(minutes)), 60)
    return (f"{h} h {m} min" if m else f"{h} h") if h else f"{m} min"


def recall(when="today", about=""):
    """What happened in that stretch: time per app, games, songs/videos played, and a short timeline."""
    start, end, label = _range(when)
    ev = _events(start, end)
    if not ev:
        return {"for": label, "note": "Nothing recorded for then (activity memory keeps the last "
                f"{getattr(config, 'ACTIVITY_DAYS', 7)} days, starting from when it was switched on)."}
    apps, games, media, timeline = {}, {}, [], []
    cur_app, cur_since = None, None
    game_start = {}
    stop = min(end, dt.datetime.now())
    for e in ev + [{"k": "_end", "_t": stop, "v": ""}]:
        t = e["_t"]
        if e["k"] in ("app", "away", "_end") and cur_app:
            mins = min((t - cur_since).total_seconds() / 60, 120)
            apps[cur_app] = apps.get(cur_app, 0) + mins
            cur_app = None
        if e["k"] == "app":
            cur_app, cur_since = e["v"], t
            if not timeline or timeline[-1][1] != e["v"]:
                timeline.append((t, e["v"], e.get("d", "")))
        elif e["k"] == "game":
            game_start[e["v"]] = t
        elif e["k"] == "game_end" and e["v"] in game_start:
            games[e["v"]] = games.get(e["v"], 0) + (t - game_start.pop(e["v"])).total_seconds() / 60
        elif e["k"] == "media":
            media.append((t, e["v"], e.get("d", "")))
    for g, s in game_start.items():
        games[g] = games.get(g, 0) + (stop - s).total_seconds() / 60
    a = (about or "").lower().strip()
    if a:
        media = [m for m in media if a in (m[1] + " " + m[2]).lower()] or media
        timeline = [x for x in timeline if a in (x[1] + " " + x[2]).lower()] or timeline
    multi_day = (end - start).days >= 1 and label not in ("yesterday",)
    tf = "%a %I:%M %p" if multi_day else "%I:%M %p"
    return {
        "for": label,
        "time_in_apps": {k: _fmt(v) for k, v in sorted(apps.items(), key=lambda x: -x[1])[:10] if v >= 1},
        "games": {k: _fmt(v) for k, v in sorted(games.items(), key=lambda x: -x[1])},
        "all_gaming_total": _fmt(sum(games.values())) if games else "none",
        "screen_time_total": _fmt(sum(apps.values()) + sum(games.values())) if apps or games else "none",
        "played": [f"{t.strftime(tf).replace(' 0', ' ').lstrip('0')}: {title}" + (f" ({who})" if who else "")
                   for t, title, who in media[-25:]],
        "timeline": [f"{t.strftime(tf).replace(' 0', ' ').lstrip('0')} {app}" + (f": {d}" if d and d != "(private)" else "")
                     for t, app, d in timeline[-30:]],
        "note": "Times are when each thing started. 'played' includes songs and videos (YouTube, YouTube Music, "
                "Spotify).",
    }


def forget(when="all"):
    if not os.path.isdir(DIR):
        return {"status": "nothing_to_forget"}
    w = (when or "all").lower()
    removed = 0
    for name in os.listdir(DIR):
        if w in ("all", "everything") or (w == "today" and name.startswith(str(dt.date.today()))):
            try:
                os.remove(os.path.join(DIR, name))
                removed += 1
            except OSError:
                pass
    _now.update(app=None, media=None)
    return {"status": "forgotten", "days_deleted": removed}
