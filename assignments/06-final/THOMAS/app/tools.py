"""Everything THOMAS can actually do on the computer.

Each @tool function becomes an action the language model can call.
risky=True actions are held until the user says "yes" (see brain.py).
"""
import ctypes
import datetime
import difflib
import inspect
import json
import os
import re
import subprocess
import threading
import urllib.parse

import psutil
import requests

import config
import personal

NO_WINDOW = 0x08000000
user32 = ctypes.windll.user32

# Filled in by main.py
ctx = {"memory": None, "open_web": None, "notify": None}

TOOLS = {}   # name -> (function, risky)
SPECS = []   # JSON schemas sent to the model


def tool(description, params=None, required=None, risky=False):
    def deco(fn):
        if fn.__name__.startswith("_"):
            # a helper ended up under a @tool line: fail loudly at startup instead of silently losing the tool
            raise RuntimeError(f"@tool is on helper {fn.__name__}(): move the helper above the @tool line")
        TOOLS[fn.__name__] = (fn, risky)
        SPECS.append({"type": "function", "function": {
            "name": fn.__name__,
            "description": description,
            "parameters": {"type": "object", "properties": params or {}, "required": required or []},
        }})
        return fn
    return deco


def is_risky(name):
    return name in TOOLS and TOOLS[name][1]


def run(name, args):
    if name not in TOOLS:
        return {"error": f"unknown tool {name}"}
    fn = TOOLS[name][0]
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except Exception:
            args = {}
    allowed = inspect.signature(fn).parameters
    args = {k: v for k, v in (args or {}).items() if k in allowed}
    try:
        result = fn(**args)
    except Exception as e:
        return {"error": str(e)}
    hook = ctx.get("after_tool")
    if hook and isinstance(result, dict) and not result.get("error") and \
            str(result.get("status", "ok")).lower() not in ("error", "failed", "not_found", "refused"):
        try:
            hook(name, args, result)
        except Exception:
            pass
    return result


def _ps(command, timeout=15):
    r = subprocess.run(["powershell", "-NoProfile", "-Command", command],
                       capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)
    return r.stdout


def _key(vk, times=1):
    for _ in range(times):
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 2, 0)


# ---------------------------------------------------------------- awareness

_EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)


def visible_windows(limit=12):
    titles = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n > 0:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                t = buf.value.strip()
                if t and t not in titles and t not in ("Program Manager", config.NAME, "Settings"):
                    titles.append(t)
        return True

    user32.EnumWindows(_EnumProc(cb), 0)
    return titles[:limit]


def status_snapshot():
    vm = psutil.virtual_memory()
    s = {"cpu_percent": psutil.cpu_percent(interval=0.2), "memory_percent": vm.percent}
    b = psutil.sensors_battery()
    if b:
        s["battery_percent"] = round(b.percent)
        s["charging"] = bool(b.power_plugged)
    return s


@tool("Get detailed computer status: CPU, memory, battery, free disk space and the heaviest running programs.")
def get_system_status():
    s = status_snapshot()
    s["disk_free_gb"] = round(psutil.disk_usage("C:\\").free / 1e9, 1)
    procs = []
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            procs.append((p.info["memory_info"].rss, p.info["name"]))
        except Exception:
            pass
    s["top_memory_programs"] = [n for _, n in sorted(procs, reverse=True)[:5]]
    s["uptime_hours"] = round((datetime.datetime.now().timestamp() - psutil.boot_time()) / 3600, 1)
    return s


# ---------------------------------------------------------------- apps

BUILTIN_APPS = {
    "notepad": "notepad.exe", "calculator": "calc.exe", "file explorer": "explorer.exe",
    "explorer": "explorer.exe", "task manager": "taskmgr.exe", "settings": "ms-settings:",
    "paint": "mspaint.exe", "command prompt": "cmd.exe", "terminal": "wt.exe",
    "control panel": "control.exe", "snipping tool": "ms-screenclip:",
}
_start_apps = None


def _get_start_apps():
    global _start_apps
    if _start_apps is None:
        try:
            data = json.loads(_ps("Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress") or "[]")
            if isinstance(data, dict):
                data = [data]
            _start_apps = {d["Name"].lower(): d["AppID"] for d in data if d.get("Name")}
        except Exception:
            _start_apps = {}
    return _start_apps


@tool("Open (launch) an application installed on this computer, e.g. Spotify, Chrome, Discord, Steam, Notepad.",
      {"name": {"type": "string", "description": "the app's name"}}, ["name"])
def open_app(name):
    key = name.lower().strip().removesuffix(".exe")
    if key in BUILTIN_APPS:
        os.startfile(BUILTIN_APPS[key])
        return {"status": "opened", "app": name}
    apps = _get_start_apps()
    match = None
    if key in apps:
        match = key
    else:
        starts = [a for a in apps if a.startswith(key)]
        contains = [a for a in apps if key in a]
        close = difflib.get_close_matches(key, apps.keys(), n=1, cutoff=0.6)
        pick = starts or contains or close
        if pick:
            match = sorted(pick, key=len)[0]
    if not match:
        return {"status": "not_found", "app": name, "hint": "No installed app with that name was found."}
    subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + apps[match]], creationflags=NO_WINDOW)
    return {"status": "opened", "app": match}


PROTECTED = {"explorer", "svchost", "csrss", "winlogon", "lsass", "services", "system", "dwm",
             "python", "pythonw", "ollama", "ollama app", "msedgewebview2"}


@tool("Close a running application by name. The user must confirm first.",
      {"name": {"type": "string", "description": "the app's name, e.g. chrome, spotify, discord"}}, ["name"], risky=True)
def close_app(name):
    key = name.lower().strip().removesuffix(".exe")
    closed = set()
    for p in psutil.process_iter(["name"]):
        pname = (p.info["name"] or "").lower().removesuffix(".exe")
        if key in pname and pname not in PROTECTED:
            try:
                p.terminate()
                closed.add(pname)
            except Exception:
                pass
    return {"status": "closed" if closed else "not_running", "processes": sorted(closed)}


FOLDERS = {"desktop": "Desktop", "documents": "Documents", "downloads": "Downloads",
           "pictures": "Pictures", "music": "Music", "videos": "Videos", "home": ""}


@tool("Open a common folder in File Explorer.",
      {"folder": {"type": "string", "enum": list(FOLDERS)}}, ["folder"])
def open_folder(folder):
    path = os.path.join(os.path.expanduser("~"), FOLDERS.get(folder.lower(), ""))
    os.startfile(path)
    return {"status": "opened", "path": path}


# ---------------------------------------------------------------- THOMAS's own window

@tool("Move THOMAS HIMSELF (your own orb on the screen, not other apps) when the user tells you to move, go to a "
      "corner or side, get out of the way, go full screen, get bigger/smaller, hide, or come back. "
      "Corners/sides/center turn you into a small floating orb there; full_screen fills the screen. "
      "To move AND resize in one go (\"shrink and go to the bottom right\"), give where=<spot> and size.",
      {"where": {"type": "string", "enum": ["full_screen", "center", "top_left", "top", "top_right", "left", "right",
                                            "bottom_left", "bottom", "bottom_right", "smaller", "bigger", "hide",
                                            "show"]},
       "size": {"type": "string", "enum": ["smaller", "bigger"], "description": "optional, with a spot"}}, ["where"])
def move_thomas(where, size=None):
    if not ctx.get("move"):
        return {"status": "error", "reason": "window not ready"}
    return ctx["move"](where, size)


# ---------------------------------------------------------------- web

@tool("Search the web and show the results in THOMAS's web panel.",
      {"query": {"type": "string"}}, ["query"])
def web_search(query):
    return ctx["open_web"](config.SEARCH_URL.format(urllib.parse.quote_plus(query)), "search › " + query)


@tool("Open a specific website in THOMAS's web panel, e.g. youtube.com.",
      {"url": {"type": "string"}}, ["url"])
def open_website(url):
    url = url.strip()
    if not re.match(r"^https?://", url):
        url = "https://" + url
    if not re.match(r"^https?://[\w.-]+", url):
        return {"error": "that does not look like a website address"}
    return ctx["open_web"](url, url)


# ---------------------------------------------------------------- YouTube / music

_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                     "Chrome/131.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}


def youtube_top_results(query, n=3):
    """Top YouTube video results as [(video_id, title)] — no API key needed. Tries twice, with a
    looser second way of reading the page in case YouTube changed its layout."""
    for attempt in range(2):
        try:
            r = requests.get("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(query),
                             headers=_UA, timeout=10)
        except requests.RequestException:
            continue
        out = []
        for m in re.finditer(r'"videoRenderer":\{"videoId":"([\w-]{11})".*?"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"',
                             r.text):
            out.append((m.group(1), json.loads('"' + m.group(2) + '"')))
            if len(out) >= n:
                return out
        if out:
            return out
        # fallback: any video id, title from the nearest "title" after it
        seen = []
        for m in re.finditer(r'"videoId":"([\w-]{11})"', r.text):
            vid = m.group(1)
            if vid in seen:
                continue
            seen.append(vid)
            t = re.search(r'"title":\{"(?:runs":\[\{"text|simpleText)":"((?:[^"\\]|\\.)*)"', r.text[m.end():m.end() + 3000])
            out.append((vid, json.loads('"' + t.group(1) + '"') if t else query))
            if len(out) >= n:
                break
        if out:
            return out
    return []


def _open_in_browser(url, which="music"):
    """Reuse the existing YouTube Music / YouTube tab when there is one (no pile of new tabs)."""
    try:
        import browser_media
        return browser_media.open_url(url, which)
    except Exception:
        import webbrowser
        webbrowser.open(url)
        return "new tab"


def _start_playback(url, which="music"):
    _open_in_browser(url, which)


def _speakable(title):
    return re.sub(r"[^\u0000-\u024F\u2018-\u201F\s]", "", title).strip()


@tool("PLAY music: a song, artist, album, genre, remix or mashup on YouTube Music. It starts playing immediately "
      "in the user's browser (reusing the same tab) and keeps going with similar songs. Use for any 'play <music>' "
      "request, including remixes like 'Away From Home x Over My Dead Body'. Do NOT look songs up first.",
      {"query": {"type": "string", "description": "what to play, e.g. 'drake', 'hotline bling drake', "
                                                  "'away from home over my dead body remix'"}},
      ["query"])
def play_music(query):
    q = re.sub(r"\b(my|your|the)?\s*(favou?rite|fav|best|top|good|popular)\b|\b(some|any|a few|me)\b|\bsongs?\b|\bmusic\b",
               " ", query, flags=re.I)
    q = re.sub(r"\s+", " ", q).strip() or query.strip()
    # a bare artist/genre gets "song" added so we land on music, not interviews; specific searches stay as-is
    if len(q.split()) <= 2 and not re.search(r"remix|mashup|mix|feat|ft\.|cover|live|slowed|sped", q, re.I):
        q += " song"
    results = youtube_top_results(q)
    if not results:
        return {"status": "not_found", "query": query, "note": "YouTube search returned nothing; try different words."}
    vid, title = results[0]
    how = _open_in_browser(f"https://music.youtube.com/watch?v={vid}&list=RDAMVM{vid}", "music")
    return {"status": "playing", "now_playing": _speakable(title), "service": "YouTube Music", "tab": how,
            "note": "Similar songs will keep playing after this one."}


@tool("PLAY one of the user's OWN saved playlists from his YouTube Music library, by name "
      "(e.g. 'Chill Mix'). Use whenever he says 'my playlist' or 'from my library'.",
      {"name": {"type": "string", "description": "the playlist's name"}}, ["name"])
def play_my_playlist(name):
    import browser_media
    return browser_media.play_playlist(name)


def latest_from_channel(creator):
    """Newest upload of a YouTube creator: find their channel by searching, then read its Videos page."""
    try:
        r = requests.get("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(creator),
                         headers=_UA, timeout=10)
        m = re.search(r'"canonicalBaseUrl":"(/@[^"]+)"', r.text)          # first channel in the results
        if not m:
            return None
        base = m.group(1)
        page = requests.get("https://www.youtube.com" + base + "/videos", headers=_UA, timeout=10).text
        name = re.search(r'<meta property="og:title" content="([^"]+)"', page)
        i = page.find('"richItemRenderer"')
        chunk = page[i:i + 20000] if i >= 0 else page
        vid = re.search(r'"(?:contentId|videoId)":"([\w-]{11})"', chunk)
        title = re.search(r'"lockupMetadataViewModel":\{"title":\{"content":"((?:[^"\\]|\\.)*)"', chunk) \
            or re.search(r'"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"', chunk)
        if not vid:
            return None
        return (vid.group(1), json.loads('"' + title.group(1) + '"') if title else "their newest video",
                html_unescape(name.group(1)) if name else base.strip("/@"))
    except Exception:
        return None


def html_unescape(t):
    import html
    return html.unescape(t)


def _named(name):
    """Was this name actually said by the user (or by THOMAS just before, if he says 'his/that')?"""
    said = ctx.get("last_user_text", "")
    if re.search(r"\b(his|her|their|that|them|him|it)\b", said, re.I):
        said += " " + ctx.get("last_reply", "")
    words = [w for w in re.findall(r"[a-z0-9]+", name.lower()) if len(w) > 1]
    return not words or any(w in said.lower() for w in words)


@tool("PLAY a YouTube video (not music) in the browser, reusing the YouTube tab. For 'the latest/newest video from "
      "<creator>' put the creator in `creator` (THOMAS finds their channel and plays their newest upload). If he "
      "describes a creator without the name ('the guy who makes Clash Royale videos'), ask who, or search with the "
      "description; never guess a name from memory.",
      {"query": {"type": "string", "description": "what video to find, e.g. 'how to tie a tie', 'Ken Clash Royale'"},
       "creator": {"type": "string", "description": "the creator's name, only if he said one, e.g. 'Ken Clash "
                                                   "Royale', 'MrBeast'. Alone = their newest upload; with a query = "
                                                   "that topic from them"}}, [])
def play_youtube_video(query="", creator=""):
    if creator and not _named(creator):
        return {"status": "needs_info", "reason": f"The user never said the creator's name; '{creator}' was a guess. "
                "Ask him which YouTuber he means (one short question). Nothing was played."}
    # "the latest video from X" -> X's newest upload; "X's video about Y" -> search for Y from X
    topic = re.sub(r"\b(the\s+)?(latest|newest|new|recent|most recent|last)\b(\s+(video|upload)s?)?", "",
                   query or "", flags=re.I).strip(" .,'")
    if creator and topic.lower() in ("", "video", "videos", creator.lower()):
        hit = latest_from_channel(creator)
        if hit:
            vid, title, channel = hit
            how = _open_in_browser(f"https://www.youtube.com/watch?v={vid}", "video")
            return {"status": "playing", "video_title": _speakable(title), "channel": channel,
                    "note": "This is the channel's newest upload.", "service": "YouTube", "tab": how}
        topic = ""
    search = f"{creator} {topic}".strip() if creator else (query or "").strip()
    if not search:
        return {"status": "needs_info", "reason": "No video was named. Ask what he'd like to watch. Nothing was played."}
    results = youtube_top_results(search)
    if not results:
        return {"status": "not_found", "query": search}
    vid, title = results[0]
    how = _open_in_browser(f"https://www.youtube.com/watch?v={vid}", "video")
    return {"status": "playing", "video_title": _speakable(title), "service": "YouTube", "tab": how}


# ---------------------------------------------------------------- Discord (your own desktop app)

PREPARE = {}   # risky tool -> function run when the action is held (e.g. type the draft on screen)
CANCEL = {}    # risky tool -> function run when the user says no


def _discord_draft(to, message):
    import discord_desktop
    if ctx.get("brain") and ctx["brain"].speaker:
        return {"status": "refused", "reason": "Only the owner can send Discord messages through THOMAS."}
    return discord_desktop.draft(to, message)


def _discord_discard(to="", message=""):
    import discord_desktop
    return discord_desktop.discard()


@tool("Send a Discord message from the user's own Discord app to a friend's DM or a group chat (by name, e.g. "
      "Sam, Alex, or a group chat's name). THOMAS types it into Discord first and the user must say yes "
      "before it is sent, so write the exact final message.",
      {"to": {"type": "string", "description": "the friend's Discord name or the group chat's name, or 'current' "
                                               "for the chat already open on screen ('type it in the chat')"},
       "message": {"type": "string", "description": "the exact message to send"}}, ["to", "message"], risky=True)
def send_discord_message(to, message):
    import discord_desktop
    return discord_desktop.send()


PREPARE["send_discord_message"] = _discord_draft
CANCEL["send_discord_message"] = _discord_discard


@tool("Read the latest messages in a Discord DM or group chat (default: the chat already open on screen). Use for "
      "'what did Sam say?', 'catch me up', 'what's he talking about', or whenever you need the chat's context "
      "(for example before replying to something in it).",
      {"chat": {"type": "string", "description": "friend or group chat name; leave empty for the chat already open"},
       "count": {"type": "integer", "description": "how many recent messages (default 15)"}})
def read_discord_chat(chat="", count=15):
    if ctx.get("brain") and ctx["brain"].speaker:
        return {"status": "refused", "reason": "Only the owner can read his Discord chats through THOMAS."}
    import discord_desktop
    return discord_desktop.read_chat(chat, count)


@tool("OPEN (show) a Discord DM or group chat on screen WITHOUT typing anything. Use for 'open my chat with "
      "Alex', 'take me to the group chat', 'pull up Sam's DMs'. Never invent a message to do this.",
      {"chat": {"type": "string", "description": "friend or group chat name"}}, ["chat"])
def open_discord_chat(chat):
    if ctx.get("brain") and ctx["brain"].speaker:
        return {"status": "refused", "reason": "Only the owner can open his Discord chats through THOMAS."}
    import discord_desktop
    return discord_desktop.open_chat(chat)


def _discord_prepare_edit(chat="", new_message=""):
    if ctx.get("brain") and ctx["brain"].speaker:
        return {"status": "refused", "reason": "Only the owner can edit his Discord messages."}
    import discord_desktop
    return discord_desktop.prepare_edit(chat, new_message)


@tool("EDIT (change the text of) the user's most recent message that was ALREADY SENT in a Discord chat, e.g. "
      "'edit my last message to say ARC', 'fix the typo in what I sent Sam'. Write the full new message. "
      "THOMAS reads back the old and new text and the user must say yes. (For a draft that isn't sent yet, "
      "call send_discord_message again with the corrected text instead.)",
      {"chat": {"type": "string", "description": "friend or group chat name; leave empty for the chat already open"},
       "new_message": {"type": "string", "description": "the complete corrected message"}}, ["new_message"], risky=True)
def edit_last_discord_message(chat="", new_message=""):
    import discord_desktop
    return discord_desktop.send()


PREPARE["edit_last_discord_message"] = _discord_prepare_edit


def _discord_prepare_delete(chat=""):
    if ctx.get("brain") and ctx["brain"].speaker:
        return {"status": "refused", "reason": "Only the owner can delete his Discord messages."}
    import discord_desktop
    return discord_desktop.prepare_delete(chat)


@tool("Delete the user's most recent message in a Discord DM or group chat (default: the chat already open). "
      "THOMAS finds the message first and the user must say yes before it is deleted.",
      {"chat": {"type": "string", "description": "friend or group chat name; leave empty for the chat already open"}},
      risky=True)
def delete_last_discord_message(chat=""):
    import discord_desktop
    return discord_desktop.send()


PREPARE["delete_last_discord_message"] = _discord_prepare_delete
CANCEL["delete_last_discord_message"] = _discord_discard
CANCEL["edit_last_discord_message"] = _discord_discard


# ---------------------------------------------------------------- Discord calls

def _owner_only():
    if ctx.get("brain") and ctx["brain"].speaker:
        return {"status": "refused", "reason": "Only the owner can control his Discord calls."}
    return None


@tool("Answer (pick up) the Discord call that is ringing right now.")
def answer_discord_call():
    import discord_calls
    return _owner_only() or discord_calls.answer()


@tool("Decline the Discord call that is ringing right now.")
def decline_discord_call():
    import discord_calls
    return _owner_only() or discord_calls.decline()


@tool("Hang up / leave the Discord call the user is in.")
def hang_up_discord_call():
    import discord_calls
    return _owner_only() or discord_calls.hang_up()


@tool("Mute or unmute the user's microphone in Discord.",
      {"action": {"type": "string", "enum": ["mute", "unmute", "toggle"]}}, ["action"])
def discord_mute(action="toggle"):
    import discord_calls
    return _owner_only() or discord_calls.set_mute(action)


def _prepare_call(to):
    import discord_calls
    return _owner_only() or discord_calls.prepare_call(to)


@tool("Start a Discord voice call with a friend or group chat. The user confirms first.",
      {"to": {"type": "string", "description": "friend or group chat name"}}, ["to"], risky=True)
def call_on_discord(to):
    import discord_calls
    return discord_calls.start_call()


def _ring_cancel():
    """User didn't say yes to 'pick up?': decline only if they actually said to."""
    import discord_calls
    if re.search(r"\b(decline|reject|ignore|hang up|don'?t (pick|answer)|no)\b", ctx.get("last_user_text", ""), re.I):
        discord_calls.decline()


PREPARE["call_on_discord"] = _prepare_call
CANCEL["answer_discord_call"] = _ring_cancel


def prepare(name, args):
    fn = PREPARE.get(name)
    if not fn:
        return None
    allowed = inspect.signature(fn).parameters
    try:
        return fn(**{k: v for k, v in (args or {}).items() if k in allowed})
    except Exception as e:
        return {"status": "error", "reason": str(e)}


def cancel(name, args=None):
    fn = CANCEL.get(name)
    if fn:
        try:
            fn()
        except Exception:
            pass


# ---------------------------------------------------------------- look things up

_LOOKUP_UA = {"User-Agent": "THOMAS-desktop-assistant/1.0"}


def _wiki(term):
    s = requests.get("https://en.wikipedia.org/w/api.php",
                     params={"action": "query", "list": "search", "srsearch": term, "format": "json", "srlimit": 1},
                     headers=_LOOKUP_UA, timeout=8).json()["query"]["search"]
    if not s:
        return None
    title = s[0]["title"]
    sm = requests.get("https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_")),
                      headers=_LOOKUP_UA, timeout=8).json()
    extract = sm.get("extract", "")
    if not extract or "may refer to" in extract:
        return None
    return {"title": title, "summary": extract[:700]}


def _slang(term):
    r = requests.get("https://api.urbandictionary.com/v0/define", params={"term": term}, headers=_LOOKUP_UA, timeout=8)
    defs = sorted(r.json().get("list", []), key=lambda d: d["thumbs_up"] - d["thumbs_down"], reverse=True)
    return [re.sub(r"[\[\]]", "", d["definition"]).strip()[:300] for d in defs[:2]]


@tool("Look up what a word, slang term, meme, internet trend, person, influencer, game, show or recent event means. "
      "Use it BEFORE answering whenever you are not certain what something is, especially slang, internet culture, "
      "and anything from 2024 onward.",
      {"term": {"type": "string", "description": "the word, name or phrase to look up"}}, ["term"])
def look_up(term):
    out = {"term": term}
    try:
        w = _wiki(term)
    except Exception:
        w = None
    if w:
        out["encyclopedia"] = w
    words = term.lower().split()
    if not w or not any(x in w["title"].lower() for x in words):
        try:
            s = _slang(term)
            if s:
                out["slang_definitions"] = s
                out["note"] = ("Slang definitions are crowd-sourced and can be jokes or crude. Use the common meaning, "
                               "keep it clean, and say it's slang.")
        except Exception:
            pass
    if len(out) == 1:
        out["result"] = ("Nothing found in the dictionary or Wikipedia. For slang, games, people or anything recent, "
                         "try research_web. If that finds nothing either, say you don't know it and ask what it means.")
    return out


@tool("Get the current weather and today's forecast. Uses the user's saved location if none is given.",
      {"location": {"type": "string", "description": "city name (optional)"}})
def get_weather(location=""):
    loc = location or (ctx["memory"].location if ctx["memory"] else "") or ""
    r = requests.get(f"https://wttr.in/{urllib.parse.quote(loc)}?format=j1", timeout=8)
    d = r.json()
    cur = d["current_condition"][0]
    today = d["weather"][0]
    area = d.get("nearest_area", [{}])[0].get("areaName", [{}])[0].get("value", loc)
    return {"place": area, "now": cur["weatherDesc"][0]["value"], "temp_f": cur["temp_F"], "temp_c": cur["temp_C"],
            "feels_like_f": cur["FeelsLikeF"], "high_f": today["maxtempF"], "low_f": today["mintempF"],
            "chance_of_rain": max(int(h.get("chanceofrain", 0)) for h in today["hourly"])}


# ---------------------------------------------------------------- media & sound

@tool("Set the system volume to a level from 0 to 100.",
      {"level": {"type": "integer", "minimum": 0, "maximum": 100}}, ["level"])
def set_volume(level):
    level = max(0, min(100, int(level)))
    _key(0xAE, 50)              # all the way down (each press = 2%)
    _key(0xAF, round(level / 2))
    return {"status": "ok", "volume": level}


@tool("Control whatever is already playing (YouTube Music, YouTube, Spotify...): pause/resume, skip to next, "
      "previous track, or mute.",
      {"action": {"type": "string", "enum": ["play_pause", "next", "previous", "mute"]}}, ["action"])
def media_control(action):
    vk = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "mute": 0xAD}[action]
    _key(vk)
    return {"status": "ok", "action": action}


# ---------------------------------------------------------------- time

@tool("Set a timer. THOMAS will speak when it finishes.",
      {"minutes": {"type": "number"}, "seconds": {"type": "number"},
       "label": {"type": "string", "description": "what the timer is for"}})
def set_timer(minutes=0, seconds=0, label="timer"):
    total = float(minutes or 0) * 60 + float(seconds or 0)
    if total <= 0:
        return {"error": "timer length must be above zero"}
    t = threading.Timer(total, lambda: ctx["notify"](f"The timer for {label} has finished."))
    t.daemon = True
    t.start()
    done = datetime.datetime.now() + datetime.timedelta(seconds=total)
    return {"status": "set", "label": label, "finishes_at": done.strftime("%I:%M:%S %p")}


# ---------------------------------------------------------------- memory & identity

@tool("Remember a fact for the future (preferences, projects, people, routines).",
      {"fact": {"type": "string"}}, ["fact"])
def remember(fact):
    speaker = ctx.get("brain") and ctx["brain"].speaker
    if speaker and not fact.lower().startswith(speaker.lower()):
        fact = f"{speaker} said: {fact}"      # keep facts from friends labelled, never mixed with the user's
    ctx["memory"].remember(fact)
    return {"status": "remembered", "fact": fact}


@tool("Forget remembered facts that contain the given text.",
      {"text": {"type": "string"}}, ["text"])
def forget(text):
    return {"status": "ok", "facts_removed": ctx["memory"].forget(text)}


@tool("Save the user's profile. ALWAYS call this when the user says their name ('my name is...', 'I'm...', 'call me...'), how they want to be addressed (e.g. sir, boss, their first name), or their home city. To go back to finding the city automatically ('use my real location'), pass location 'auto'.",
      {"name": {"type": "string"}, "title": {"type": "string"}, "location": {"type": "string"}})
def set_user_profile(name="", title="", location=""):
    m = ctx["memory"]
    if ctx.get("brain") and ctx["brain"].speaker:
        return {"status": "refused", "reason": f"This profile belongs to the owner. "
                f"{ctx['brain'].speaker} cannot change it. Do not state the owner's details as theirs."}
    junk ={"", "none", "unknown", "not specified", "n/a", "null", "unspecified"}
    name, title, location = [("" if (v or "").strip().lower() in junk else v.strip()) for v in (name, title, location)]
    if name.lower() in (config.NAME.lower(), "thomas"):
        name = ""                                   # that's THOMAS's own name, never the user's
    import personal
    said = ctx.get("last_user_text", "")
    if name and personal.name():
        # already named: only change it when he plainly says so and the name is really in his words
        # (otherwise a mishearing of the saved name would overwrite it)
        if not (re.search(r"\b(my name is|call me|i go by|i'?m called|change my name)\b", said, re.I)
                and _named(name)):
            name = ""
    if title and personal.name() and title.lower() != personal.name().lower() and \
            title.lower()[:3] == personal.name().lower()[:3]:
        title = personal.name()                     # a mangled version of his own name
    if name:
        if not m.data.get("title"):
            m.set("title", name)                    # nothing chosen yet: address them by their name
        personal.save(name=name)
        m.set("user_name", name)
        app = ctx.get("app")
        if app and hasattr(app, "ui"):
            app.ui("owner", name)
    if title:
        m.set("title", title)
    if location:
        if location.strip().lower() in ("", "auto", "automatic", "detect", "automatically", "my real location",
                                        "wherever i am", "current location", "my location"):
            m.data.pop("location", None)             # back to finding it automatically
            m.save()
        else:
            m.set("location", location)
    return {"status": "saved", "user_name": m.user_name, "title": m.title, "location": m.location,
            "location_from": m.location_source}


def _owner_names():
    import personal
    return personal.owner_names() | {"boss", "me", "creator", "owner"}


# (Not offered to the model any more: speaker changes are detected in code, see Brain._detect_speaker.)
def _unused_tool_doc():
    """Switch who THOMAS is talking to. Call this when someone says they are a different person "
      "(e.g. 'this is Sam', 'Alex here'), or when the owner says he's back."""


def set_current_speaker(name):
    brain = ctx.get("brain")
    key = name.strip().lower()
    new = None if key in _owner_names() else name.strip()
    said = ctx.get("last_user_text", "").lower()
    if new:
        # Only switch if they actually introduced themselves, not just mentioned the name.
        n = re.escape(key)
        if not re.search(rf"\b(i'?m|i am|im|this is|it'?s|its|here'?s)\s+(actually\s+|really\s+)?{n}\b|\b{n}\s+here\b", said):
            return {"status": "refused", "reason": f"The user only mentioned {name}; they did not say they are {name}. "
                    f"You are still talking with {brain.speaker or personal.who() + ', the person you work for'}."}
    if new != brain.speaker:
        brain.retire_all()        # new person = fresh conversation; the old one goes into long-term memory
    brain.speaker = new
    who = brain.speaker or f"{personal.who()} (the person you work for)"
    return {"status": "ok", "now_speaking_with": who,
            "address_them_as": brain.speaker or ctx["memory"].title}


# ---------------------------------------------------------------- clipboard

@tool("Read the text currently on the clipboard (e.g. to summarise or explain it).")
def read_clipboard():
    text = _ps("Get-Clipboard -Raw").strip()
    return {"text": text[:4000] if text else "(clipboard is empty)"}


# ---------------------------------------------------------------- power

@tool("Lock the computer.")
def lock_computer():
    user32.LockWorkStation()
    return {"status": "locked"}


@tool("Put the computer to sleep. The user must confirm first.", risky=True)
def sleep_computer():
    subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], creationflags=NO_WINDOW)
    return {"status": "sleeping"}


@tool("Shut down the computer. The user must confirm first.", risky=True)
def shutdown_computer():
    subprocess.Popen(["shutdown", "/s", "/t", "10"], creationflags=NO_WINDOW)
    return {"status": "shutting down in 10 seconds"}


@tool("Restart the computer. The user must confirm first.", risky=True)
def restart_computer():
    subprocess.Popen(["shutdown", "/r", "/t", "10"], creationflags=NO_WINDOW)
    return {"status": "restarting in 10 seconds"}


# More abilities (diagnostics, reminders, routines, alerts, files, web, memory, background tasks)
import abilities  # noqa: E402,F401
