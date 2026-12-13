"""Extra abilities, registered as THOMAS tools: diagnostics, verified media control, reminders and schedules,
routines, alerts, folder watching, files, web research / news / stocks, memory tools, background tasks and
offline handling. (Loaded at the end of tools.py.)"""
import datetime as dt
import functools
import os
import re
import subprocess
import time

import psutil

import agent
import config
import files
import scheduler
import web
from tools import CANCEL, PREPARE, SPECS, TOOLS, ctx, tool

NO_WINDOW = 0x08000000


def _replace(name):
    """Drop an older tool of the same name, so a newer version here takes its place."""
    SPECS[:] = [s for s in SPECS if s["function"]["name"] != name]
    TOOLS.pop(name, None)


def _owner_only():
    b = ctx.get("brain")
    if b and b.speaker:
        return {"status": "refused", "reason": f"Only the owner can do that, not {b.speaker}."}
    return None


# ================================================================== system diagnostics
def _nvidia():
    try:
        q = "utilization.gpu,temperature.gpu,power.draw,memory.used,memory.total,clocks.sm,name"
        out = subprocess.run(["nvidia-smi", f"--query-gpu={q}", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW).stdout
        u, temp, pw, mu, mt, clk, name = [x.strip() for x in out.strip().splitlines()[0].split(",")]
        return {"name": name, "use_percent": int(u), "temperature_c": int(temp), "power_watts": float(pw),
                "vram_used_gb": round(int(mu) / 1024, 1), "vram_total_gb": round(int(mt) / 1024, 1),
                "clock_mhz": int(clk)}
    except Exception:
        return None


@tool("Full health check of the computer: CPU, graphics card (use, temperature, power, video memory), RAM, disk, "
      "battery, the programs using the most CPU and memory, and likely reasons it's slow or hot. Use for 'why is my "
      "PC slow', 'check my temps', 'how's the GPU doing', 'what's eating my RAM'.")
def diagnose_computer():
    procs = list(psutil.process_iter(["name", "memory_info"]))
    for p in procs:
        try:
            p.cpu_percent(None)
        except Exception:
            pass
    total_cpu = psutil.cpu_percent(interval=1.0)
    cpu_top, mem_top = {}, {}
    for p in procs:
        try:
            n = p.info["name"] or "?"
            cpu_top[n] = cpu_top.get(n, 0) + p.cpu_percent(None) / psutil.cpu_count()
            mem_top[n] = mem_top.get(n, 0) + p.info["memory_info"].rss
        except Exception:
            pass
    vm = psutil.virtual_memory()
    d = {"cpu_percent": total_cpu, "cpu_cores": psutil.cpu_count(),
         "cpu_freq_mhz": round(psutil.cpu_freq().current) if psutil.cpu_freq() else None,
         "ram_percent": vm.percent, "ram_used_gb": round(vm.used / 1e9, 1), "ram_total_gb": round(vm.total / 1e9, 1),
         "disk_c_free_gb": round(psutil.disk_usage("C:\\").free / 1e9, 1),
         "uptime_hours": round((time.time() - psutil.boot_time()) / 3600, 1),
         "top_cpu": [f"{n} {v:.0f}%" for n, v in sorted(cpu_top.items(), key=lambda x: -x[1])[:5] if v >= 1],
         "top_memory": [f"{n} {v / 1e9:.1f} GB" for n, v in sorted(mem_top.items(), key=lambda x: -x[1])[:5]],
         "gpu": _nvidia(), "cpu_temperature": "not readable on this laptop without admin tools"}
    b = psutil.sensors_battery()
    if b:
        d["battery"] = {"percent": b.percent, "plugged_in": b.power_plugged}
    notes = []
    g = d["gpu"]
    if g:
        if g["use_percent"] > 70:
            notes.append("The graphics card is very busy; a game, Roblox Studio, video or THOMAS's own brain may be using it.")
        if g["temperature_c"] >= 85:
            notes.append("The graphics card is hot; check the vents and fan mode.")
        if g["use_percent"] > 70 and g["power_watts"] < 50:
            notes.append("The GPU is busy but drawing little power: the laptop may be in quiet / power-saving mode "
                         "(Lenovo Vantage or Fn+Q), which slows games and THOMAS.")
        if g["vram_used_gb"] > g["vram_total_gb"] - 0.6:
            notes.append("Video memory is almost full, which slows things down.")
    if vm.percent > 85:
        notes.append("Memory is nearly full; closing the biggest programs will help.")
    if total_cpu > 85:
        notes.append("The CPU is maxed out.")
    if d["disk_c_free_gb"] < 20:
        notes.append("The C drive is low on space.")
    if b and not b.power_plugged:
        notes.append("Running on battery, so performance may be limited.")
    d["notes"] = notes or ["Nothing looks wrong."]
    d["say"] = "Give the two or three findings that matter in plain spoken sentences."
    return d


# ================================================================== media, with a check that it worked
def _audio_playing():
    """True/False if a YouTube Music / YouTube tab is (not) playing sound, None if there's no such tab."""
    try:
        import browser_media as bm
        auto = bm._auto()
        with auto.UIAutomationInitializerInThread():
            found = None
            for hwnd in bm._browser_windows():
                for el in bm._find_all(auto, hwnd, auto.ControlType.TabItemControl):
                    n = el.CurrentName or ""
                    if "YouTube" in n:
                        if "Audio playing" in n:
                            return True
                        found = False
            return found
    except Exception:
        return None


def _press_player_play():
    """Press the Play button of the YouTube Music / YouTube player (needed when Chrome blocks autoplay)."""
    try:
        import browser_media as bm
        auto = bm._auto()
        with auto.UIAutomationInitializerInThread():
            for which in ("music", "video"):
                hwnd, tab = bm._find_tab(auto, which)
                if tab is None:
                    continue
                bm._select_tab(auto, hwnd, tab)
                btns = [el for el in bm._find_all(auto, hwnd, auto.ControlType.ButtonControl)
                        if (el.CurrentName or "").strip().lower() in ("play", "play (k)", "start playback")]
                if not btns:
                    continue
                btns.sort(key=lambda el: -el.CurrentBoundingRectangle.bottom)   # player bar sits lowest
                auto.Control.CreateControlFromElement(btns[0]).GetInvokePattern().Invoke()
                return True
    except Exception:
        pass
    return False


def _make_sure_playing(name):
    """Wrap a play_* tool: after it starts something, check sound is really playing; if not, press Play."""
    if name not in TOOLS:
        return
    fn, risky = TOOLS[name]

    @functools.wraps(fn)
    def wrapped(*a, **k):
        r = fn(*a, **k)
        if not isinstance(r, dict) or r.get("status") not in ("playing", "opened", "ok"):
            return r
        for _ in range(8):                       # give the page a moment to start on its own
            time.sleep(0.8)
            if _audio_playing():
                r["verified_playing"] = True
                return r
        if _press_player_play():
            for _ in range(5):
                time.sleep(0.8)
                if _audio_playing():
                    r["verified_playing"] = True
                    r["note"] = (r.get("note", "") + " (Chrome blocked autoplay, so I pressed Play.)").strip()
                    return r
        r["verified_playing"] = False
        r["note"] = "It opened, but I couldn't confirm sound is playing. Say so and suggest pressing play."
        return r
    TOOLS[name] = (wrapped, risky)


for _n in ("play_music", "play_my_playlist", "play_youtube_video"):
    _make_sure_playing(_n)

_replace("media_control")


_WORDNUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
            "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty five": 45,
            "fifty": 50, "sixty": 60, "ninety": 90, "half a": 0.5, "a couple": 2, "a few": 3, "couple": 2, "few": 3}


def _seek_target(position, now, length):
    """'middle' / '30%' / 'forward 30 seconds' / 'back a minute' / '5:30' / 'start' -> target second, or None."""
    p = position.lower().strip()
    if re.search(r"middle|halfway|half way|\bhalf\b(?! a)", p):
        return length * 0.5
    m = re.search(r"(\d+)\s*(%|percent)", p)
    if m:
        return length * int(m.group(1)) / 100
    if re.search(r"\b(start|beginning|restart|from the top|over)\b", p):
        return 0
    if re.search(r"\b(near the end|almost the end|end)\b", p):
        return max(0, length - 30)
    m = re.search(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\b", p)
    if m:
        parts = [int(x) for x in m.groups() if x is not None]
        return parts[0] * 60 + parts[1] if len(parts) == 2 else parts[0] * 3600 + parts[1] * 60 + parts[2]
    amt = re.search(r"(\d+(?:\.\d+)?|half a|a couple|a few|couple|few|forty five|[a-z]+)\s*(?:of\s+)?"
                    r"(seconds?|secs?|minutes?|mins?|hours?)\b", p)
    secs = None
    if amt:
        n = amt.group(1)
        n = float(n) if re.fullmatch(r"\d+(?:\.\d+)?", n) else _WORDNUM.get(n)
        if n is not None:
            unit = amt.group(2)
            secs = n * (3600 if unit.startswith("h") else 60 if unit.startswith("m") else 1)
    back = re.search(r"\b(back|rewind|backward|go back|earlier|before)\b", p)
    fwd = re.search(r"\b(forward|ahead|skip|fast ?forward|past|later|further|on)\b", p)
    if secs is not None and re.search(r"\b(to|at)\b", p) and not (back or fwd):
        return secs                                      # "go to 5 minutes in"
    if back or fwd:
        d = secs if secs is not None else 10
        return now - d if back else now + d
    if secs is not None:
        return secs
    return None


@tool("JUMP / SEEK within the video or song that's playing (it does NOT change the video): 'skip to the middle', "
      "'go forward 30 seconds', 'skip ahead a bit', 'back a minute', 'go to 5:30', 'start it over'. For the NEXT "
      "video/song use media_control instead.",
      {"position": {"type": "string", "description": "where to go, in his words, e.g. 'middle', 'forward 30 "
                                                     "seconds', 'back 1 minute', '5:30', '75%', 'start'"}}, ["position"])
def seek_video(position):
    import browser_media as bm
    import discord_desktop as dd
    auto = bm._auto()
    with auto.UIAutomationInitializerInThread():
        for which in ("video", "music"):
            hwnd, tab = bm._find_tab(auto, which)
            if tab is None:
                continue
            bm._select_tab(auto, hwnd, tab)
            sl = next((auto.Control.CreateControlFromElement(e) for e in bm._find_all(auto, hwnd, auto.ControlType.SliderControl)
                       if (e.CurrentName or "") == "Seek slider"), None)
            if not sl:
                continue
            rv = sl.GetRangeValuePattern()
            now, length = rv.Value, rv.Maximum
            target = _seek_target(position, now, length)
            if target is None:
                return {"status": "error", "reason": f"Couldn't tell where '{position}' is. It understands things like "
                        "'middle', 'forward 30 seconds', 'back a minute', '5:30', '75%' or 'start'."}
            target = max(0, min(length - 1, target))
            sl.SetFocus()
            time.sleep(0.2)
            if which == "video" and abs(target - now) > 60:     # big jump: YouTube's 0-9 keys go to 0%..90%
                tenth = min(9, int(target / length * 10))
                dd._press(ord(str(tenth)))
                time.sleep(0.6)
                now = sl.GetRangeValuePattern().Value
            step = 5                                             # arrow keys move 5 seconds
            presses = int(round((target - now) / step))
            key = 0x27 if presses > 0 else 0x25                  # Right / Left
            for _ in range(min(abs(presses), 200)):
                dd._press(key)
                time.sleep(0.02)
            time.sleep(0.6)
            got = sl.GetRangeValuePattern().Value
            fmt = lambda s: f"{int(s // 60)}:{int(s % 60):02d}"
            ok = abs(got - target) <= 8
            return {"status": "ok" if ok else "error", "now_at": f"{fmt(got)} of {fmt(length)}",
                    "wanted": fmt(target), "player": "YouTube" if which == "video" else "YouTube Music",
                    **({} if ok else {"reason": "The player didn't move where expected."})}
    return {"status": "error", "reason": "No YouTube or YouTube Music player is open in the browser to seek in."}


@tool("Control whatever is playing (YouTube Music, YouTube...): pause, resume, skip to the NEXT video/song, previous "
      "one, or mute. (To jump inside the current video, e.g. 'skip to the middle', use seek_video.) Use 'pause' / 'resume' rather than a toggle, so it never does the opposite of what was asked.",
      {"action": {"type": "string", "enum": ["pause", "resume", "play_pause", "next", "previous", "mute"]}}, ["action"])
def media_control(action):
    from tools import _key
    keys = {"play_pause": 0xB3, "pause": 0xB3, "resume": 0xB3, "next": 0xB0, "previous": 0xB1, "mute": 0xAD}
    if action not in keys:
        return {"status": "error", "reason": f"unknown action {action}"}
    before = _audio_playing() if action in ("pause", "resume") else None
    if action == "pause" and before is False:
        return {"status": "already_paused"}
    if action == "resume" and before is True:
        return {"status": "already_playing"}
    want = action == "resume"

    def settled():
        # Chrome's "playing" label lags the sound by ~2.5 s, so wait for it before judging
        for _ in range(9):
            time.sleep(0.5)
            now = _audio_playing()
            if now == want:
                return now
        return now

    _key(keys[action])
    if action in ("pause", "resume") and before is not None:
        after = settled()
        if after is not None and after != want:          # didn't take (e.g. the key went elsewhere): once more
            if action == "resume" and _press_player_play():
                after = settled()
            else:
                _key(keys[action])
                after = settled()
        return {"status": "ok" if after == want or after is None else "failed", "action": action,
                "verified": after == want}
    return {"status": "ok", "action": action}


# ================================================================== reminders, schedules, routines, alerts
_replace("set_timer")


@tool("THOMAS SPEAKS a reminder out loud at a time (not the Google Calendar: birthdays, appointments and "
      "anything 'on my calendar' go to add_calendar_event). Set a reminder or schedule something, one-off or repeating. 'remind me to stretch in 20 minutes', "
      "'remind me at 5pm to call mom', 'every weekday at 9am tell me the weather', 'every night at 11 remind me "
      "to sleep', 'in 10 minutes pause my music'. Also use this for timers ('timer for 5 minutes'). If THOMAS "
      "should DO something at that time (not just say it), put that request in `command`.",
      {"what": {"type": "string", "description": "what to remind about (short)"},
       "when": {"type": "string", "description": "natural time exactly as said: 'in 20 minutes', 'at 5pm', "
                                                 "'tomorrow at 9am', 'every day at 8am', 'every monday at 7pm'"},
       "command": {"type": "string", "description": "optional: a request for THOMAS to carry out at that time, "
                                                    "e.g. 'pause my music' or 'tell me the weather'"}},
      ["what", "when"])
def set_reminder(what, when, command=""):
    if re.fullmatch(r"\s*(now|right now|immediately|always|forever|indefinitely)\s*", when or "", re.I):
        return {"status": "error", "reason": "A reminder needs a future time. For something ongoing (like keeping "
                "the PC awake) use the right tool instead (keep_awake)."}
    if ctx.get("running_scheduled"):
        return {"status": "error", "reason": "A scheduled task can't schedule more reminders."}
    try:
        return scheduler.add_reminder(what, when, command)
    except ValueError as e:
        return {"status": "error", "reason": str(e) + ". Reminders understand times like 'in 20 minutes', "
                "'tomorrow at 9am', 'December 11 at 10am', 'every Monday at 6pm', 'every weekday at 8am'. They can't "
                "repeat every year: yearly things like birthdays belong on the calendar (add_calendar_event)."}


@tool("List upcoming reminders and scheduled tasks.")
def list_reminders():
    items = scheduler.list_reminders()
    return {"reminders": items} if items else {"reminders": [], "note": "Nothing scheduled."}


@tool("Cancel reminders / scheduled tasks whose text contains the given words ('all' cancels everything).",
      {"which": {"type": "string"}}, ["which"])
def cancel_reminder(which):
    return scheduler.cancel_reminder(which)


@tool("Create (or replace) a ROUTINE: a named list of steps THOMAS runs in order when the user says its name, "
      "e.g. 'gaming time' = open Steam, open Discord, play my playlist Chill Mix. Each step is a request "
      "written the way the user would say it.",
      {"name": {"type": "string"}, "steps": {"type": "array", "items": {"type": "string"}}}, ["name", "steps"])
def create_routine(name, steps):
    return _owner_only() or scheduler.add_routine(name, steps)


@tool("Run a saved routine by name.", {"name": {"type": "string"}}, ["name"])
def run_routine(name):
    return _owner_only() or scheduler.run_routine(name)


@tool("List saved routines and their steps.")
def list_routines():
    r = scheduler.list_routines()
    return {"routines": r} if r else {"routines": {}, "note": "No routines yet."}


@tool("Delete a saved routine.", {"name": {"type": "string"}}, ["name"])
def delete_routine(name):
    return _owner_only() or scheduler.delete_routine(name)


@tool("Watch for something and speak up (or act) when it happens: 'tell me when my GPU goes over 85 degrees', "
      "'tell me if my battery drops below 30', 'let me know when Roblox closes', 'when CPU is over 90 tell me'. "
      "metric: cpu, ram, gpu (use %), gpu_temp, battery, disk_free (GB), process (a program name). "
      "condition: above/below for numbers, starts/stops for a process.",
      {"metric": {"type": "string", "enum": list(scheduler.METRICS)},
       "condition": {"type": "string", "enum": ["above", "below", "starts", "stops"]},
       "value": {"type": "string", "description": "the number, or the program name for process"},
       "message": {"type": "string", "description": "what to say when it happens (optional)"},
       "command": {"type": "string", "description": "optional request to carry out when it happens"}},
      ["metric", "condition", "value"])
def add_alert(metric, condition, value, message="", command=""):
    if metric != "process":
        try:
            float(value)
        except ValueError:
            return {"status": "error", "reason": "value must be a number for that metric"}
    return scheduler.add_alert(metric, condition, value, message, command)


@tool("List the alerts THOMAS is watching for.")
def list_alerts():
    return {"alerts": scheduler.list_alerts()}


@tool("Stop watching for an alert (words from it, or 'all').", {"which": {"type": "string"}}, ["which"])
def remove_alert(which):
    return scheduler.remove_alert(which)


@tool("Watch a folder and announce new files that appear in it (Downloads is watched already). Path can be a "
      "full path or a folder in the user's home like 'Desktop' or 'Pictures/Screenshots'.",
      {"folder": {"type": "string"}}, ["folder"])
def watch_folder(folder):
    path = folder if os.path.isabs(folder) else os.path.join(os.path.expanduser("~"), folder)
    return scheduler.watch_folder(path)


@tool("Stop watching a folder for new files.", {"folder": {"type": "string"}}, ["folder"])
def stop_watching_folder(folder):
    return scheduler.unwatch_folder(folder)


# ================================================================== files
@tool("FIND files or folders on this PC by what they are or contain, not just their exact name: 'my science "
      "fair doc', 'the script about space', 'the Roblox project', 'that PDF about photosynthesis'. "
      "Searches Documents, Desktop and Downloads.",
      {"description": {"type": "string"},
       "kind": {"type": "string", "enum": ["any", "file", "folder"]}}, ["description"])
def find_files(description, kind="any"):
    hits = files.search(description, n=6, kind={"file": "file", "folder": "dir"}.get(kind))
    st = files.status()
    return {"matches": hits, "index": f"{st['indexed_items']} items indexed" + (" (still indexing)" if st["indexing_now"] else ""),
            "note": "Name the best one or two matches briefly (name and folder); offer to open or read it."}


@tool("READ a document or text file (txt, md, code, docx, pdf, pptx) so you can summarise it, answer questions "
      "about it, or use its contents. Give a path or a description of the file.",
      {"file": {"type": "string"}}, ["file"])
def read_file(file):
    p = files.resolve(file)
    if not p or not os.path.isfile(p):
        return {"status": "not_found", "reason": f"Couldn't find a file matching '{file}'."}
    text = files.extract_text(p, 8000)
    if not text.strip():
        return {"status": "unreadable", "file": p, "reason": "I can't read text out of that kind of file."}
    return {"status": "ok", "file": p, "text": text, "truncated": len(text) >= 8000}


@tool("OPEN a file or folder on this PC (by path or description) in its normal app.",
      {"file": {"type": "string"}}, ["file"])
def open_file(file):
    p = files.resolve(file)
    if not p:
        return {"status": "not_found", "reason": f"Couldn't find '{file}'."}
    os.startfile(p)
    return {"status": "opened", "path": p}


@tool("CREATE a new text file (notes, lists, drafts, scripts) with the given content. Default folder: Documents. "
      "Use .md for formatted notes, .txt otherwise.",
      {"name": {"type": "string"}, "content": {"type": "string"},
       "folder": {"type": "string", "description": "Documents, Desktop, Downloads or a full path"}},
      ["name", "content"])
def create_file(name, content, folder="Documents"):
    return _owner_only() or files.create(name, content, folder)


@tool("ADD text to the end of an existing text file (e.g. a to-do list or notes).",
      {"file": {"type": "string"}, "text": {"type": "string"}}, ["file", "text"])
def add_to_file(file, text):
    return _owner_only() or files.append(file, text)


_tidy = {}


def _prepare_tidy(folder="Downloads"):
    moves, info = files.plan_tidy(folder)
    if moves is not None:
        _tidy["moves"] = moves
    return info


@tool("TIDY a folder (default Downloads): sort its loose files into subfolders like Images, Videos, Documents, "
      "Installers, Archives. The user confirms first.", {"folder": {"type": "string"}}, risky=True)
def tidy_folder(folder="Downloads"):
    moves = _tidy.pop("moves", None)
    if not moves:
        return {"status": "error", "reason": "Nothing was prepared."}
    return files.do_tidy(moves)


PREPARE["tidy_folder"] = _prepare_tidy
CANCEL["tidy_folder"] = lambda *a, **k: _tidy.clear()


# ================================================================== internet
@tool("RESEARCH a question on the web: searches, reads the top pages and returns what they say. Use for current "
      "events, product comparisons, release dates, how-tos, anything recent or detailed. (look_up is for quick "
      "definitions/slang; web_search only opens a browser for the user to look.)",
      {"question": {"type": "string"}}, ["question"])
def research_web(question):
    return web.research(question)


@tool("Get the latest news headlines. Leave topic EMPTY for general news ('what's in the news'); only pass a "
      "topic when the user names one ('news about Drake', 'gaming news', 'tech news').",
      {"topic": {"type": "string", "description": "only if the user named a topic"}})
def get_news(topic=""):
    return web.news(topic)


@tool("Get the current price of a stock or crypto (company name or ticker, e.g. Nvidia, AAPL, bitcoin). "
      "Information only: never give investment advice.", {"name": {"type": "string"}}, ["name"])
def get_stock_price(name):
    return web.stock(name)


# offline: internet tools say so plainly instead of failing
def _needs_internet(name):
    if name not in TOOLS:
        return
    fn, risky = TOOLS[name]

    @functools.wraps(fn)
    def wrapped(*a, **k):
        if not web.online():
            return dict(web.OFFLINE)
        return fn(*a, **k)
    TOOLS[name] = (wrapped, risky)


for _n in ("get_weather", "look_up", "web_search", "open_website", "play_music", "play_youtube_video",
           "play_my_playlist", "research_web", "get_news", "get_stock_price"):
    _needs_internet(_n)


# ================================================================== memory
@tool("Say what THOMAS remembers: saved facts about the user and his friends, temporary notes, and his profile. "
      "Use for 'what do you remember about me', 'what do you know about Sam'. Always returns everything.")
def list_memories(about=""):
    m = ctx["memory"]
    facts = m.data.get("facts", [])
    temp = [f"{t['text']} (until {t['until']})" for t in active_temp(m)]
    if about:
        facts = [f for f in facts if about.lower() in f.lower()]
        temp = [t for t in temp if about.lower() in t.lower()]
    return {"profile": {"user_name": m.user_name, "title": m.title, "location": m.location,
                        "location_from": m.location_source}, "facts": facts[-60:],
            "temporary": temp, "note": "Summarise naturally; the user can say 'forget ...' or 'open your memory "
                                       "file' to edit them."}


@tool("Remember something only for a while (temporary), e.g. 'I'm at my mom's this weekend', 'my exam is on "
      "Friday'. It's forgotten automatically after `days`.",
      {"fact": {"type": "string"}, "days": {"type": "number", "description": "how many days to keep it (default 7)"}},
      ["fact"])
def remember_for(fact, days=7):
    if _owner_only():
        return _owner_only()
    m = ctx["memory"]
    until = (dt.date.today() + dt.timedelta(days=max(1, float(days or 7)))).isoformat()
    m.data.setdefault("temp_facts", []).append({"text": fact.strip(), "until": until})
    m.save()
    return {"status": "remembered", "fact": fact, "until": until}


def active_temp(m):
    today = dt.date.today().isoformat()
    keep = [t for t in m.data.get("temp_facts", []) if t.get("until", "") >= today]
    if len(keep) != len(m.data.get("temp_facts", [])):
        m.data["temp_facts"] = keep
        m.save()
    return keep


@tool("Open THOMAS's memory file in Notepad so the user can read, edit or delete memories by hand.")
def open_memory_file():
    if _owner_only():
        return _owner_only()
    subprocess.Popen(["notepad.exe", config.MEMORY_FILE])
    return {"status": "opened", "note": "Tell him to save the file when he's done; changes apply after a restart."}


# ================================================================== background tasks
@tool("Start a BACKGROUND task that takes a while (research and write a summary, compare products, find and "
      "gather files, put together a report). THOMAS works on it while the user does other things and says when "
      "it's done. Several can be queued. Use when the user says 'in the background', 'while I...', 'look into', "
      "'write me a report/summary on', or the job clearly needs several searches.",
      {"task": {"type": "string", "description": "the full task, in the user's words"}}, ["task"])
def start_background_task(task):
    return _owner_only() or agent.start(task)


@tool("Status of background tasks (queued, working, done) and their summaries.")
def background_task_status():
    s = agent.status()
    return {"tasks": s} if s else {"tasks": [], "note": "No background tasks yet."}


@tool("Open the most recent background-task report.")
def open_last_report():
    p = agent.last_report()
    if not p:
        return {"status": "not_found", "reason": "No reports yet."}
    os.startfile(p)
    return {"status": "opened", "path": p}


# ================================================================== Gmail + Google Calendar
import google_services as gs  # noqa: E402


@tool("Connect THOMAS to the user's Google account (Gmail + Calendar): opens the Google sign-in page in the browser. "
      "Use for 'connect Google', 'connect my email', 'sign in to Google', or when an email/calendar tool says "
      "Google isn't connected or the sign-in expired.")
def connect_google():
    if not os.path.exists(gs.CREDS):            # never set up: start the guided setup instead
        return _owner_only() or gs.guide("start", say=ctx.get("say"))
    def done(ok):
        say = ctx.get("say")
        if say:
            say("Google's connected. I can see your email and calendar now." if ok else
                "The Google sign-in didn't finish. Say connect Google to try again.")
    return _owner_only() or gs.connect(done)


@tool("Walk the user through the one-time setup that lets THOMAS use HIS OWN Gmail and Google Calendar (free, "
      "about 5 minutes, 6 steps). Opens each Google page and says what to click; when he downloads the key file "
      "THOMAS installs it and signs in by himself. 'set up my email', 'help me connect my Gmail', 'next', 'done', "
      "'go back', 'say that again' while setting up Google.",
      {"action": {"type": "string", "enum": ["start", "next", "back", "repeat", "status"]}})
def google_setup_guide(action="start"):
    return _owner_only() or gs.guide(action, say=ctx.get("say"))


@tool("CHECK the user's Gmail: lists emails (sender, subject, preview, time). With no search it shows unread emails "
      "in the Primary inbox. 'check my email', 'any new emails?', 'did Sam email me?', 'emails about my order'. "
      "Search uses Gmail search words, e.g. 'from:sam', 'subject:invoice', 'is:starred', 'newer_than:3d'.",
      {"search": {"type": "string", "description": "Gmail search; leave EMPTY for unread inbox emails"},
       "count": {"type": "integer", "description": "how many (default 5)"}})
def check_email(search="", count=5):
    return _owner_only() or gs.inbox(search, count)


@tool("READ one email in full so you can summarise it or answer questions about it: 'read it', 'read the second "
      "one', 'what does the email from Sam say'. Use the number from check_email, or words to find it.",
      {"which": {"type": "string", "description": "a number from the last check_email list (1 = newest), 'latest', "
                                                  "or words such as the sender or subject"}})
def read_email(which="latest"):
    return _owner_only() or gs.read(which)


def _prep_email(to="", subject="", body=""):
    return _owner_only() or gs.prepare_email(to, subject, body)


@tool("SEND a NEW email from the user's Gmail. 'to' can be a name (THOMAS finds the address from past emails) or an "
      "email address. Write the full email the way the user would (short and natural, sign off with his name only if it "
      "is formal). THOMAS reads it back and the user must say yes before it is sent. This is EMAIL, not Discord.",
      {"to": {"type": "string", "description": "name or email address"},
       "subject": {"type": "string"},
       "body": {"type": "string", "description": "the complete email text"}}, ["to", "subject", "body"], risky=True)
def send_email(to, subject, body):
    return gs.send(to, subject, body)


PREPARE["send_email"] = _prep_email


def _prep_reply(which="latest", body=""):
    return _owner_only() or gs.prepare_reply(which, body)


@tool("REPLY to an email in the user's Gmail (keeps it in the same thread). THOMAS reads the reply back and the user "
      "must say yes before it is sent.",
      {"which": {"type": "string", "description": "which email: a number from the last check_email list, 'latest', "
                                                  "or words such as the sender or subject"},
       "body": {"type": "string", "description": "the complete reply text"}}, ["body"], risky=True)
def reply_email(which="latest", body=""):
    return gs.send_reply(which, body)


PREPARE["reply_email"] = _prep_reply


@tool("Save an email as a DRAFT in Gmail without sending it ('draft an email to...', 'write it but don't send').",
      {"to": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"}}, ["subject", "body"])
def save_email_draft(to="", subject="", body=""):
    return _owner_only() or gs.save_draft(to, subject, body)


@tool("What's on the user's Google Calendar: 'what's on my calendar', 'am I free tomorrow', 'what do I have this "
      "week', 'my schedule for Friday'.",
      {"when": {"type": "string", "description": "today (default), tomorrow, this week, next week, upcoming, a "
                                                 "weekday or a date"}})
def get_calendar(when="today"):
    return _owner_only() or gs.agenda(when)


@tool("ADD something to the user's GOOGLE CALENDAR: birthdays, appointments, events, plans, deadlines. 'add my "
      "mom's birthday on December 11th', 'put dentist on Friday at 3pm', 'every Monday at 6pm gym'. No time = an "
      "all-day event. Birthdays and anniversaries repeat every year automatically. Use this (not set_reminder) "
      "whenever he says calendar, or it's a birthday/appointment/event on a date.",
      {"title": {"type": "string", "description": "e.g. Mom's birthday, Dentist"},
       "when": {"type": "string", "description": "the date/time in natural words exactly as said, e.g. 'December "
                                                 "11', 'friday at 3pm', 'every monday at 6pm', 'December 11 all day'"},
       "repeat": {"type": "string", "enum": ["none", "yearly", "monthly", "weekly", "daily", "weekdays"],
                  "description": "how often it repeats (default none; birthdays are yearly)"},
       "minutes": {"type": "integer", "description": "length in minutes for timed events (default 60)"},
       "location": {"type": "string"},
       "notes": {"type": "string", "description": "only extra details he actually gave; usually leave empty"}},
      ["title", "when"])
def add_calendar_event(title, when, repeat="", minutes=60, location="", notes=""):
    if not _said_when(when):
        return {"status": "needs_info", "reason": f"The user never said when '{title}' is; '{when}' was a guess. "
                "Ask him for the date (one short question). Nothing was added."}
    return _owner_only() or gs.add_event(title, when, minutes, location, notes, repeat)


def _date_words(text):
    return set(re.findall(r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*|\b(?:mon|tues?|wed(?:nes)?|"
                          r"thu(?:rs)?|fri|sat(?:ur)?|sun)day\b|\b\d{1,2}\b|today|tomorrow|tonight|weekend|week|month",
                          (text or "").lower()))


def _said_when(when):
    """The date must come from what the user just said (or what THOMAS just said, if he says 'add that'), not be
    copied from something else, like Mom's birthday for his sister's."""
    words = _date_words(when)
    if not words:
        return True
    said = ctx.get("last_user_text", "")
    if re.search(r"\b(that|it|this|those|them|then)\b", said, re.I):      # "add that to my calendar"
        said += " " + ctx.get("last_reply", "")
    said = said.lower()
    norm = lambda w: w[:3] if w.isalpha() else w
    said_words = {norm(w) for w in _date_words(said)}
    return any(norm(w) in said_words for w in words)


@tool("CHANGE an event already on the user's Google Calendar: move it to a new time or day, or rename it. "
      "'actually make it 4', 'move the dentist to Saturday', 'push gym to 7pm', 'rename it to Mom's party'. Use "
      "this instead of deleting and re-adding.",
      {"which": {"type": "string", "description": "words from the event's title (e.g. 'dentist'), or 'next'"},
       "new_when": {"type": "string", "description": "the new time or day as said, e.g. '4pm', 'saturday at 2pm'"},
       "new_title": {"type": "string"},
       "minutes": {"type": "integer", "description": "new length in minutes, if he changes it"}}, ["which"])
def change_calendar_event(which, new_when="", new_title="", minutes=0):
    return _owner_only() or gs.change_event(which, new_when, new_title, minutes)


def _prep_delete_event(which=""):
    return _owner_only() or gs.prepare_delete_event(which)


@tool("DELETE / cancel an upcoming event on the user's Google Calendar (by words from its title, or 'next'). "
      "THOMAS says which event it found and the user must say yes.",
      {"which": {"type": "string"}}, ["which"], risky=True)
def delete_calendar_event(which):
    return gs.delete_event(which)


PREPARE["delete_calendar_event"] = _prep_delete_event

for _n in ("connect_google", "check_email", "read_email", "send_email", "reply_email", "save_email_draft",
           "get_calendar", "add_calendar_event", "delete_calendar_event", "change_calendar_event"):
    _needs_internet(_n)


def _prep_online(f):
    @functools.wraps(f)
    def wrapped(*a, **k):
        return dict(web.OFFLINE) if not web.online() else f(*a, **k)
    return wrapped


for _n in ("send_email", "reply_email", "delete_calendar_event"):
    PREPARE[_n] = _prep_online(PREPARE[_n])


import more_abilities  # noqa: E402,F401  (keep awake, desktops, tabs, audio output, clicks, joins...)
