"""Abilities added after reading the logs: keep the PC awake, switch virtual desktops, bring a browser tab to
the front, what's playing, skip several songs, choose speakers vs headphones, click a button on screen, open
websites in your real browser, close File Explorer windows, join a Discord server from an invite, and add the
current song to a YouTube Music playlist. (Loaded at the end of abilities.py.)"""
import ctypes
import difflib
import json
import os
import re
import threading
import time
import webbrowser

import config
import log
from tools import CANCEL, PREPARE, SPECS, TOOLS, ctx, tool

user32 = ctypes.windll.user32
STATE = os.path.join(config.HERE, "state.json")


def _replace(name):
    SPECS[:] = [s for s in SPECS if s["function"]["name"] != name]
    TOOLS.pop(name, None)


def _owner_only():
    b = ctx.get("brain")
    if b and b.speaker:
        return {"status": "refused", "reason": f"Only the owner can do that, not {b.speaker}."}
    return None


def _state(**update):
    try:
        with open(STATE, encoding="utf-8") as f:
            s = json.load(f)
    except Exception:
        s = {}
    if update:
        s.update(update)
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=1)
    return s


# ================================================================== keep the PC awake
ES_CONTINUOUS, ES_SYSTEM_REQUIRED, ES_DISPLAY_REQUIRED = 0x80000000, 0x00000001, 0x00000002
_awake = {"stop": None, "until": None}


def _awake_loop(stop, until):
    k32 = ctypes.windll.kernel32
    k32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)
    while not stop.wait(30):
        if until and time.time() > until:
            break
        k32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)
    k32.SetThreadExecutionState(ES_CONTINUOUS)
    if until and time.time() > until:
        _state(keep_awake=False)


def _set_awake(on, hours=0):
    if _awake["stop"]:
        _awake["stop"].set()
        _awake["stop"] = None
    if on:
        until = time.time() + hours * 3600 if hours else None
        stop = threading.Event()
        _awake.update(stop=stop, until=until)
        threading.Thread(target=_awake_loop, args=(stop, until), daemon=True, name="keep-awake").start()
    _state(keep_awake=bool(on), keep_awake_until=_awake.get("until") if on else None)


@tool("KEEP THE COMPUTER AWAKE (no sleep, screen stays on) while THOMAS runs, or let it sleep normally again. "
      "'don't let my PC go to sleep', 'keep it awake for 2 hours', 'you can let it sleep now'. (Not a reminder.)",
      {"on": {"type": "boolean", "description": "true = stay awake, false = normal sleep again"},
       "hours": {"type": "number", "description": "optional: only for this many hours (0 = until turned off)"}},
      ["on"])
def keep_awake(on=True, hours=0):
    _set_awake(bool(on), float(hours or 0))
    if not on:
        return {"status": "ok", "keep_awake": False, "note": "Normal sleep settings apply again."}
    return {"status": "ok", "keep_awake": True,
            "for": f"{hours:g} hours" if hours else "until he says it can sleep (also after restarts)",
            "note": "Windows won't sleep or turn the screen off while THOMAS is running."}


def restore_keep_awake():
    s = _state()
    if s.get("keep_awake"):
        until = s.get("keep_awake_until")
        if until and until < time.time():
            _state(keep_awake=False)
            return
        _set_awake(True, ((until - time.time()) / 3600) if until else 0)


# ================================================================== virtual desktops
@tool("SWITCH the screen to another VIRTUAL DESKTOP (Windows desktops 1, 2, 3...): 'switch to desktop 2', 'next "
      "desktop', 'go to the other desktop'. (Not moving THOMAS.)",
      {"to": {"type": "string", "description": "'next', 'previous', or a desktop number like '2'"}}, ["to"])
def switch_desktop(to="next"):
    import desktops
    if not desktops.available():
        return {"status": "error", "reason": "Virtual desktops aren't available on this Windows build."}
    from pyvda import VirtualDesktop, get_virtual_desktops
    desktops._com()
    total = len(get_virtual_desktops())
    cur = VirtualDesktop.current().number
    t = str(to).lower().strip()
    m = re.search(r"\d+", t)
    if m:
        n = int(m.group())
    elif re.search(r"prev|back|left|last", t):
        n = cur - 1 if cur > 1 else total
    else:
        n = cur + 1 if cur < total else 1
    if not 1 <= n <= total:
        return {"status": "error", "reason": f"There are only {total} desktops."}
    VirtualDesktop(n).go()
    return {"status": "ok", "now_on_desktop": n, "desktops": total}


# ================================================================== browser tabs
SITES = {"youtube": "https://www.youtube.com", "youtube music": "https://music.youtube.com",
         "yt music": "https://music.youtube.com", "gmail": "https://mail.google.com", "google": "https://www.google.com",
         "netflix": "https://www.netflix.com", "twitch": "https://www.twitch.tv", "reddit": "https://www.reddit.com",
         "twitter": "https://x.com", "x": "https://x.com", "instagram": "https://www.instagram.com",
         "tiktok": "https://www.tiktok.com", "amazon": "https://www.amazon.com", "github": "https://github.com",
         "chatgpt": "https://chatgpt.com", "google calendar": "https://calendar.google.com",
         "calendar": "https://calendar.google.com", "google drive": "https://drive.google.com",
         "roblox": "https://www.roblox.com", "spotify": "https://open.spotify.com", "hulu": "https://www.hulu.com",
         "disney plus": "https://www.disneyplus.com", "crunchyroll": "https://www.crunchyroll.com"}


def _all_tabs(auto):
    import browser_media as bm
    out = []
    for hwnd in bm._browser_windows():
        for el in bm._find_all(auto, hwnd, auto.ControlType.TabItemControl):
            out.append((hwnd, el, el.CurrentName or ""))
    return out


def _front(hwnd):
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)                     # restore
    import discord_desktop as dd
    dd._focus(hwnd)


@tool("BRING UP / SHOW a browser tab that's already open, so the user can see it: 'bring me back to the YouTube "
      "Music screen', 'show me the YouTube tab', 'go to my Gmail tab'. Opens the site if no such tab exists. "
      "(Doesn't change what's playing.)",
      {"which": {"type": "string", "description": "the tab: 'youtube music', 'youtube', 'gmail', or words from its title"}},
      ["which"])
def show_browser_tab(which):
    import browser_media as bm
    auto = bm._auto()
    w = which.lower().strip()
    with auto.UIAutomationInitializerInThread():
        tabs = _all_tabs(auto)

        def score(name):
            n = name.lower()
            if "music" in w and "youtube" in w:
                return 2 if "youtube music" in n else 0
            if w in ("youtube", "yt", "youtube video", "the video"):
                return 2 if bm._is_video_tab(name) else 0
            return 2 if w in n else difflib.SequenceMatcher(None, w, n).ratio()
        best = max(tabs, key=lambda t: score(t[2]), default=None)
        if best and score(best[2]) >= 0.6:
            hwnd, el, name = best
            bm._select_tab(auto, hwnd, el)
            _front(hwnd)
            return {"status": "shown", "tab": name}
    url = SITES.get(w)
    if url:
        webbrowser.open(url)
        return {"status": "opened", "url": url, "note": "There was no tab for it, so it opened in a new tab."}
    return {"status": "not_found", "reason": f"No open browser tab matches '{which}'.",
            "open_tabs": [t[2] for t in tabs][:12]}


# ================================================================== websites in the real browser
_replace("open_website")


@tool("OPEN a website in the user's web browser (Chrome): 'open YouTube', 'go to reddit', 'open youtube.com'. "
      "Reuses the YouTube / YouTube Music tab if one is open.",
      {"site": {"type": "string", "description": "a site name (youtube, gmail, twitch...) or an address"}}, ["site"])
def open_website(site):
    import browser_media as bm
    s = site.strip()
    url = SITES.get(s.lower()) or (s if re.match(r"^https?://", s) else ("https://" + s if "." in s else None))
    if not url:
        return {"status": "error", "reason": f"'{site}' isn't a known site or a web address."}
    which = "music" if "music.youtube" in url else "video" if "youtube.com" in url else None
    how = bm.open_url(url, which) if which else (webbrowser.open(url) and "new tab")
    return {"status": "opened", "url": url, "how": how or "new tab"}


# open_app: an "app" that's really a website (YouTube, Netflix...) opens in the browser
_open_app = TOOLS["open_app"][0]


def _open_app_or_site(name):
    r = _open_app(name)
    if r.get("status") == "not_found" and name.lower().strip() in SITES:
        return dict(open_website(name), note="That's a website, so it opened in the browser.")
    return r


TOOLS["open_app"] = (_open_app_or_site, False)


# close_app: "close File Explorer" closes its windows (never the explorer.exe process, which is the taskbar)
_close_app = TOOLS["close_app"][0]


def _close_app_or_windows(name):
    if re.fullmatch(r"(file )?explorer|files|folders?|file explorer windows?|the folder", name.lower().strip()):
        import subprocess
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "$w=(New-Object -ComObject Shell.Application).Windows() | Where-Object { $_.FullName -like "
                            "'*explorer.exe' }; $n=@($w).Count; $w | ForEach-Object { $_.Quit() }; $n"],
                           capture_output=True, text=True, timeout=15, creationflags=0x08000000)
        n = int((r.stdout or "0").strip() or 0)
        return {"status": "closed" if n else "not_running", "closed_windows": n, "app": "File Explorer"}
    return _close_app(name)


TOOLS["close_app"] = (_close_app_or_windows, True)


# ================================================================== what's playing
@tool("WHAT'S PLAYING right now: is sound actually playing, which YouTube / YouTube Music tab, and how far in. "
      "Use for 'is anything playing?', 'what song is this?', 'it doesn't seem like anything is playing'.")
def media_status():
    import abilities
    import browser_media as bm
    out = {"sound_playing": abilities._audio_playing()}
    auto = bm._auto()
    with auto.UIAutomationInitializerInThread():
        for which in ("music", "video"):
            hwnd, tab = bm._find_tab(auto, which)
            if tab is None:
                continue
            key = "youtube_music_tab" if which == "music" else "youtube_tab"
            out[key] = re.sub(r"\s*-\s*YouTube( Music)?\s*$", "", tab.CurrentName or "").replace("Audio playing", "").strip(" -")
    if out["sound_playing"] is False:
        out["note"] = "Nothing is making sound. Offer to resume (media_control resume) or play something."
    return out


# ================================================================== speakers vs headphones
def _outputs():
    import warnings
    from pycaw.pycaw import AudioUtilities
    warnings.filterwarnings("ignore")
    out = []
    for d in AudioUtilities.GetAllDevices():
        if "Active" in str(d.state) and d.id.startswith("{0.0.0"):       # 0.0.0 = playback devices
            out.append((d.FriendlyName or "", d.id))
    return out


@tool("CHOOSE WHERE SOUND PLAYS (the audio output device): 'play it through my laptop speakers', 'switch back to my "
      "headphones', 'use my headset'. Changes the Windows default output; music and videos follow it.",
      {"device": {"type": "string", "description": "speakers / laptop / headphones / headset, or part of a device name"}},
      ["device"])
def set_audio_output(device):
    import comtypes
    from pycaw.pycaw import AudioUtilities
    comtypes.CoInitialize()
    outs = _outputs()
    if not outs:
        return {"status": "error", "reason": "No playback devices found."}
    d = device.lower()
    if re.search(r"laptop|computer|built.?in|internal|pc speaker|speakers?$|realtek", d) and not re.search(
            r"quadcast|hyperx|headphone|headset", d):
        want = [o for o in outs if re.search(r"realtek|laptop|internal", o[0], re.I)] or \
               [o for o in outs if not re.search(r"headphone|headset|quadcast|hyperx|airpods|buds", o[0], re.I)]
    elif re.search(r"head|quadcast|hyperx|earbud|airpods|buds", d):
        want = [o for o in outs if re.search(r"head|quadcast|hyperx|airpods|buds", o[0], re.I)]
    else:
        names = [o[0].lower() for o in outs]
        m = difflib.get_close_matches(d, names, n=1, cutoff=0.3)
        want = [o for o in outs if m and o[0].lower() == m[0]] or [o for o in outs if d in o[0].lower()]
    if not want:
        return {"status": "not_found", "reason": f"No output matches '{device}'.", "devices": [o[0] for o in outs]}
    name, did = want[0]
    AudioUtilities.SetDefaultDevice(did)
    now = AudioUtilities.GetSpeakers()
    ok = getattr(now, "FriendlyName", "") == name or getattr(now, "id", "") == did
    return {"status": "ok" if ok else "error", "now_playing_through": name,
            **({} if ok else {"reason": "Windows didn't switch the default device."})}


# ================================================================== click something on screen
RISKY_BUTTON = re.compile(r"send|buy|pay|purchase|order|checkout|delete|remove|uninstall|install|accept|agree|allow|"
                          r"confirm|submit|post|publish|sign ?out|log ?out|format|reset|erase|transfer|subscribe", re.I)


@tool("CLICK a button or link that's on screen right now (in the window in front, or in a named app): 'click Leave', "
      "'press Skip Ad', 'hit Continue', 'click Cancel on that popup'. Buttons that send, buy, delete, install, "
      "accept or post need the user's yes first (pass confirmed=true only after he says yes).",
      {"button": {"type": "string", "description": "the button's text, e.g. 'Leave', 'Skip Ad'"},
       "app": {"type": "string", "description": "optional: which app/window, e.g. chrome, discord (default: the "
                                                "window in front)"},
       "confirmed": {"type": "boolean", "description": "true only after the user said yes to a risky button"}},
      ["button"])
def click_on_screen(button, app="", confirmed=False):
    import uiautomation as auto
    if RISKY_BUTTON.search(button) and not confirmed:
        return {"status": "needs_yes", "reason": f"'{button}' could send, buy, delete or change something. Ask "
                f"the user 'Click {button}?' and call again with confirmed=true if he says yes."}
    want = button.lower().strip().strip("'\"")
    with auto.UIAutomationInitializerInThread():
        wins = []
        if app:
            import browser_media as bm
            a = app.lower()
            if re.search(r"chrome|browser|edge|youtube", a):
                wins = bm._browser_windows()
            else:
                proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
                buf = ctypes.create_unicode_buffer(512)

                def cb(h, _):
                    user32.GetWindowTextW(h, buf, 512)
                    if user32.IsWindowVisible(h) and a in buf.value.lower():
                        wins.append(h)
                    return True
                user32.EnumWindows(proc(cb), 0)
        if not wins:
            wins = [user32.GetForegroundWindow()]
            import browser_media as bm
            wins += [h for h in bm._browser_windows() if h not in wins]
        best, best_score = None, 0.0
        for h in wins:
            root = auto.ControlFromHandle(h)
            for c, _ in auto.WalkControl(root, maxDepth=30):
                if c.ControlTypeName not in ("ButtonControl", "HyperlinkControl", "MenuItemControl",
                                             "ListItemControl", "TabItemControl", "CheckBoxControl"):
                    continue
                n = (c.Name or "").strip().lower()
                if not n:
                    continue
                s = 1.0 if n == want else 0.9 if n.startswith(want) else difflib.SequenceMatcher(None, want, n).ratio()
                if s > best_score:
                    best, best_score = c, s
            if best_score >= 0.95:
                break
        if not best or best_score < 0.75:
            return {"status": "not_found", "reason": f"No '{button}' button is visible on screen right now."}
        name = best.Name
        try:
            best.GetInvokePattern().Invoke()
        except Exception:
            try:
                best.Click(simulateMove=False)
            except Exception as e:
                return {"status": "error", "reason": f"Found '{name}' but couldn't press it: {e}"}
    log.event("clicked", button=name)
    return {"status": "clicked", "button": name}


# ================================================================== Discord: join a server from an invite
_invite = {}


def _prepare_join(chat=""):
    if _owner_only():
        return _owner_only()
    import discord_desktop as dd
    auto = dd._auto()
    with auto.UIAutomationInitializerInThread():
        if chat:
            hwnd, err = dd._goto(chat)
            if err:
                return {"status": "error", "reason": err}
        else:
            hwnd = dd._find_window()
            if not hwnd:
                return {"status": "error", "reason": "Discord isn't open."}
        links = []
        for c, _ in auto.WalkControl(auto.ControlFromHandle(hwnd), maxDepth=40):
            n = (c.Name or "").strip()
            if c.ControlTypeName == "HyperlinkControl" and re.search(r"discord\.(gg|com/invite)/\w+", n):
                links.append(n)
        if not links:
            return {"status": "not_found", "reason": "No server invite link is visible in that chat. Scroll to it "
                    "or say which chat it's in."}
        _invite.update(link=links[-1], hwnd=hwnd)
        return {"status": "drafted_not_sent", "invite": links[-1], "chat_opened": dd._chat_name(dd._title(hwnd))}


@tool("JOIN a Discord server from an invite link someone sent in a chat ('join the server Sam sent'). THOMAS "
      "finds the newest invite in that chat and the user must say yes before joining.",
      {"chat": {"type": "string", "description": "the chat the invite is in (empty = the chat already open)"}},
      risky=True)
def join_discord_server(chat=""):
    import discord_desktop as dd
    auto = dd._auto()
    link = _invite.get("link")
    if not link:
        return {"status": "error", "reason": "No invite was found first."}
    with auto.UIAutomationInitializerInThread():
        hwnd = _invite.get("hwnd") or dd._find_window()
        dd._focus(hwnd)
        root = auto.ControlFromHandle(hwnd)
        el = next((c for c, _ in auto.WalkControl(root, maxDepth=40)
                   if c.ControlTypeName == "HyperlinkControl" and (c.Name or "").strip() == link), None)
        if not el:
            return {"status": "error", "reason": "The invite link isn't on screen any more."}
        try:
            el.GetInvokePattern().Invoke()
        except Exception:
            el.Click(simulateMove=False)
        for _ in range(16):                            # Discord shows a "Join <server>" / "Accept Invite" box
            time.sleep(0.5)
            for c, _ in auto.WalkControl(auto.ControlFromHandle(hwnd), maxDepth=40):
                n = (c.Name or "").strip()
                if c.ControlTypeName == "ButtonControl" and re.fullmatch(r"(join( server)?|accept invite|join .{1,60})",
                                                                         n, re.I):
                    try:
                        c.GetInvokePattern().Invoke()
                    except Exception:
                        c.Click(simulateMove=False)
                    _invite.clear()
                    log.event("discord_join", invite=link)
                    return {"status": "joined", "button": n}
                if c.ControlTypeName in ("TextControl", "ButtonControl") and re.search(r"already (a member|joined)|"
                                                                                        r"^joined$", n, re.I):
                    _invite.clear()
                    return {"status": "already_member"}
    return {"status": "error", "reason": "Discord didn't show a Join button for that invite (it may have expired)."}


PREPARE["join_discord_server"] = _prepare_join
CANCEL["join_discord_server"] = lambda: _invite.clear()


# ================================================================== YouTube Music: save the current song to a playlist
def _menu_items(auto, hwnd, kinds=("MenuItemControl", "ListItemControl", "ButtonControl", "CheckBoxControl")):
    out = []
    for c, _ in auto.WalkControl(auto.ControlFromHandle(hwnd), maxDepth=40):
        if c.ControlTypeName in kinds and (c.Name or "").strip():
            out.append(c)
    return out


@tool("ADD the song that's playing now to one of the user's YouTube Music playlists ('add this song to my gym "
      "playlist', 'save this to Chill Mix'). (Different from playing a playlist.)",
      {"playlist": {"type": "string", "description": "the playlist's name"}}, ["playlist"])
def add_song_to_playlist(playlist, dry_run=False):
    import browser_media as bm
    import discord_desktop as dd
    auto = bm._auto()
    with auto.UIAutomationInitializerInThread():
        hwnd, tab = bm._find_tab(auto, "music")
        if tab is None:
            return {"status": "error", "reason": "YouTube Music isn't open in the browser."}
        song = re.sub(r"\s*-\s*YouTube Music\s*$", "", tab.CurrentName or "").strip()
        if not song or song.lower() == "youtube music":
            song = "the current song"
        bm._select_tab(auto, hwnd, tab)
        btns = [e for e in bm._find_all(auto, hwnd, auto.ControlType.ButtonControl)
                if (e.CurrentName or "").strip() == "Action menu"]
        if not btns:
            return {"status": "error", "reason": "Couldn't find the song's menu in YouTube Music's player bar."}
        btns.sort(key=lambda e: -e.CurrentBoundingRectangle.bottom)          # the player bar sits lowest
        auto.Control.CreateControlFromElement(btns[0]).GetInvokePattern().Invoke()
        save = None
        for _ in range(10):
            time.sleep(0.3)
            save = next((c for c in _menu_items(auto, hwnd) if re.fullmatch(r"save to playlist", (c.Name or "").strip(),
                                                                                re.I)), None)
            if save:
                break
        if not save:
            dd._press(0x1B)
            return {"status": "error", "reason": "The song menu didn't have 'Save to playlist'."}
        try:
            save.GetInvokePattern().Invoke()
        except Exception:
            save.Click(simulateMove=False)
        target, names = None, []
        for _ in range(12):
            time.sleep(0.4)
            items = [c for c in _menu_items(auto, hwnd) if c.ControlTypeName in ("ButtonControl", "ListItemControl",
                                                                                 "CheckBoxControl")]
            names = [(c, re.sub(r"[^\w ]", " ", (c.Name or "")).lower().split()) for c in items]
            want = re.sub(r"[^\w ]", " ", playlist).lower().split()
            for c, words in names:
                if words and want and " ".join(want) in " ".join(words) and "play" not in words[:1]:
                    target = c
                    break
            if target:
                break
        if not target:
            dd._press(0x1B)
            return {"status": "not_found", "reason": f"No playlist called '{playlist}' in the save list."}
        if dry_run:
            dd._press(0x1B)
            return {"status": "dry_run_ok", "song": song, "would_add_to": target.Name}
        try:
            target.GetInvokePattern().Invoke()
        except Exception:
            target.Click(simulateMove=False)
        time.sleep(0.8)
    log.event("playlist_add", song=song, playlist=target.Name)
    return {"status": "added", "song": song, "playlist": target.Name}


# ================================================================== skip several songs
_media = TOOLS["media_control"][0]
for _s in SPECS:
    if _s["function"]["name"] == "media_control":
        _s["function"]["parameters"]["properties"]["count"] = {
            "type": "integer", "description": "for next/previous: how many songs/videos to skip (default 1)"}


def _media_control(action, count=1):
    import tools
    count = max(1, min(int(count or 1), 50))
    if action in ("next", "previous") and count > 1:
        for _ in range(count):
            tools._key(0xB0 if action == "next" else 0xB1)
            time.sleep(0.35)
        return {"status": "ok", "action": action, "skipped": count}
    return _media(action)


TOOLS["media_control"] = (_media_control, False)


# ================================================================== lessons and self-review
@tool("What THOMAS has learned from the user's corrections ('what have you learned?', 'show me your lessons').")
def list_lessons():
    import lessons
    items = lessons.load()
    return {"lessons": [f"{i}. {x['rule']}" for i, x in enumerate(items, 1)]} if items else \
        {"lessons": [], "note": "No lessons yet: they're written when the user corrects something THOMAS did."}


@tool("Forget a lesson THOMAS learned (its number from list_lessons, words from it, or 'all').",
      {"which": {"type": "string"}}, ["which"])
def forget_lesson(which):
    import lessons
    gone = lessons.remove(which)
    return {"status": "forgotten", "removed": gone} if gone else {"status": "not_found", "reason": "No lesson matched."}


@tool("THOMAS reviews his own day: crashes, failed actions, times the user corrected him, things he couldn't do, slow "
      "replies. 'what went wrong today?', 'how did you do today?', 'run a self check'. Saves a report.")
def self_review():
    import selfreview
    return selfreview.review_today()


# ================================================================== the YouTube player itself
def _player(auto, bm):
    """(window, seek slider) of the YouTube video tab, with the tab selected and the window in front."""
    full = bm._fullscreen_video_window()
    hwnd, tab = (full, None) if full else bm._find_tab(auto, "video")
    if full:
        pass
    elif tab is None:
        # full screen hides Chrome's tabs: then the window title is the YouTube tab's title
        import discord_desktop as dd
        hwnd = next((h for h in bm._windows_here_first(only_here=True) if bm._is_video_tab(re.sub(r" - (Google Chrome|Microsoft"
                                                                                  r".*Edge|Brave)$", "", dd._title(h)))),
                    None)
        if not hwnd:
            return None, None
    else:
        bm._select_tab(auto, hwnd, tab)
    _front(hwnd)
    sl = next((auto.Control.CreateControlFromElement(e) for e in bm._find_all(auto, hwnd, auto.ControlType.SliderControl)
               if (e.CurrentName or "") == "Seek slider"), None)
    return hwnd, sl


def _is_fullscreen(hwnd):
    r = ctypes.wintypes.RECT() if hasattr(ctypes, "wintypes") else None
    import ctypes.wintypes as wt
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    # full screen sits exactly on the screen (Chrome sometimes reports 1px short); a maximized window starts at -8/-11
    return -2 <= r.left <= 0 and -2 <= r.top <= 0 and r.right >= user32.GetSystemMetrics(0) - 2 and \
        r.bottom >= user32.GetSystemMetrics(1) - 2


@tool("Control the YouTube VIDEO PLAYER in the browser: make the video full screen or exit full screen, theater "
      "mode, captions on/off, or play faster / slower / at a speed. 'full screen the video', 'make the video "
      "bigger', 'exit full screen', 'turn on subtitles', 'play it at 1.5x', 'normal speed'. (Moving THOMAS himself "
      "is move_thomas.)",
      {"action": {"type": "string", "enum": ["fullscreen", "exit_fullscreen", "theater", "captions", "faster",
                                             "slower", "speed"]},
       "speed": {"type": "number", "description": "for action 'speed': 0.25 to 2 (1 = normal)"}}, ["action"])
def video_control(action, speed=1.0):
    import browser_media as bm
    import discord_desktop as dd
    auto = bm._auto()
    SHIFT, PERIOD, COMMA = 0x10, 0xBE, 0xBC
    with auto.UIAutomationInitializerInThread():
        hwnd, sl = _player(auto, bm)
        if not hwnd:
            return {"status": "error", "reason": "No YouTube video is open in the browser."}
        if sl:
            sl.SetFocus()                               # keyboard goes to the player, not a text box
            time.sleep(0.2)
        full = _is_fullscreen(hwnd)
        if action == "fullscreen":
            if full:
                return {"status": "ok", "note": "The video is already full screen."}
            dd._press(ord("F"))
            time.sleep(0.8)
            return {"status": "ok" if _is_fullscreen(hwnd) else "error", "fullscreen": _is_fullscreen(hwnd)}
        if action == "exit_fullscreen":
            if not full:
                return {"status": "ok", "note": "The video isn't full screen."}
            dd._press(0x1B)
            time.sleep(0.8)
            return {"status": "ok" if not _is_fullscreen(hwnd) else "error", "fullscreen": _is_fullscreen(hwnd)}
        if action == "theater":
            dd._press(ord("T"))
            return {"status": "ok", "action": "theater mode toggled"}
        if action == "captions":
            dd._press(ord("C"))
            return {"status": "ok", "action": "captions toggled"}
        if action in ("faster", "slower"):
            dd._press(SHIFT, PERIOD if action == "faster" else COMMA)
            return {"status": "ok", "action": f"{action} by one step (0.25x)"}
        if action == "speed":
            target = max(0.25, min(2.0, round(float(speed or 1) * 4) / 4))
            for _ in range(8):                          # down to the slowest (0.25x) ...
                dd._press(SHIFT, COMMA)
                time.sleep(0.08)
            for _ in range(int(round((target - 0.25) / 0.25))):   # ... then up to the target
                dd._press(SHIFT, PERIOD)
                time.sleep(0.08)
            return {"status": "ok", "speed": f"{target:g}x"}
    return {"status": "error", "reason": f"Unknown video action '{action}'."}


# a video request must never move THOMAS instead
_move = TOOLS["move_thomas"][0]


def _move_thomas_checked(where, size=None):
    said = ctx.get("last_user_text", "")
    if re.search(r"\b(video|youtube|movie|film|show|episode|stream|twitch|netflix)\b", said, re.I) and \
            not re.search(r"\b(yourself|you|thomas'?s? (orb|window))\b", said, re.I):
        return {"status": "error", "reason": "He's talking about the VIDEO, not THOMAS: use video_control "
                "(e.g. action fullscreen) instead of moving yourself."}
    return _move(where, size) if size is not None else _move(where)


TOOLS["move_thomas"] = (_move_thomas_checked, False)


# ================================================================== Discord servers
@tool("OPEN a Discord SERVER (not a DM or group chat) in the user's Discord app: 'take me to the video game dev "
      "server', 'open the gaming server'. Optionally a channel in it.",
      {"server": {"type": "string", "description": "the server's name"},
       "channel": {"type": "string", "description": "optional channel name, e.g. general"}}, ["server"])
def open_discord_server(server, channel=""):
    if _owner_only():
        return _owner_only()
    import discord_desktop as dd
    hwnd = dd._open_discord()
    if not hwnd or not dd._focus(hwnd):
        return {"status": "error", "reason": "Couldn't bring Discord to the front."}
    before = dd._title(hwnd)
    for query in ([f"#{channel}"] if channel else []) + [f"*{server}"]:
        dd._press(0x1B)
        time.sleep(0.25)
        dd._press(0x1B)
        time.sleep(0.25)
        dd._press(dd.VK_CONTROL, ord("K"))             # quick switcher: * = servers, # = channels
        time.sleep(0.5)
        dd._paste(query if not channel else f"{query}")
        time.sleep(1.0)
        box = dd._focus_box_quiet(hwnd)
        if box is not None and query.lower() in dd._box_text(box).lower():
            dd._press(dd.VK_CONTROL, ord("A"))
            time.sleep(0.1)
            dd._press(dd.VK_BACK)
            return {"status": "error", "reason": "Discord's switcher didn't open (a popup may be in the way)."}
        dd._press(dd.VK_RETURN)
        time.sleep(1.2)
        title = dd._title(hwnd)
        words = [w for w in re.findall(r"\w+", server.lower()) if len(w) > 2]
        if title != before and (not words or any(w in title.lower() for w in words) or channel):
            return {"status": "opened", "now_showing": title.replace(" - Discord", "")}
    return {"status": "not_found", "reason": f"Couldn't find a server called '{server}' in Discord.",
            "now_showing": dd._title(hwnd).replace(" - Discord", "")}



# ================================================================== reading the screen
@tool("READ THE SCREEN: see what's written in the window the user is looking at (the one behind THOMAS), so you can "
      "answer about it. Use for 'what's this?', 'what am I looking at', 'explain this error', 'summarise this page', "
      "'what does this say', 'help me with this', 'translate this', 'what should I reply to this'. Then answer from "
      "the text; don't read it all out.",
      {"window": {"type": "string", "description": "optional: part of a window's name to read instead of the one in "
                                                  "front, e.g. 'discord', 'chrome'"}})
def read_screen(window=""):
    import screen
    return screen.read(window)



# ================================================================== proactive (he notices things on his own)
@tool("FOLLOW a YouTuber: THOMAS tells the user when they upload something new ('tell me when Ken uploads', 'follow "
      "MrBeast', 'let me know when Orange Juice posts').",
      {"creator": {"type": "string", "description": "the creator's name, e.g. 'Ken Clash Royale'"}}, ["creator"])
def follow_youtuber(creator):
    import proactive
    return proactive.follow(creator)


@tool("STOP following a YouTuber's uploads.", {"creator": {"type": "string"}}, ["creator"])
def unfollow_youtuber(creator):
    import proactive
    return proactive.unfollow(creator)


@tool("THOMAS's speaking-up settings: whether he comments on his own, which kinds of comments are muted, who he "
      "follows. Actions: status, on, off, mute <kind>, unmute <kind>. Kinds: downloads, game_time, crash, youtube, "
      "late_night, habit, email, calendar, folder.",
      {"action": {"type": "string", "enum": ["status", "on", "off", "mute", "unmute"]},
       "kind": {"type": "string"}}, ["action"])
def proactive_settings(action="status", kind=""):
    import proactive
    if action == "on":
        proactive.set_enabled(True)
    elif action == "off":
        proactive.set_enabled(False)
    elif action == "mute" and kind:
        proactive.mute(kind)
    elif action == "unmute" and kind:
        proactive.unmute(kind)
    st = _state()
    return {"status": "ok", "speaks_up": proactive.enabled(), "muted": st.get("muted_notices", []),
            "following_youtubers": [x.get("channel") for x in st.get("follow_channels", [])]}



# ================================================================== memory of your day (last 7 days)
@tool("REMEMBER WHAT THE USER DID on the PC in the last 7 days: songs and videos played, time spent in apps and games, "
      "what he was doing when. Use for 'what was that song I played last night?', 'how long did I game this week?', "
      "'what was I doing Tuesday afternoon?', 'what did I watch yesterday?', 'recap my day'.",
      {"when": {"type": "string", "description": "today, yesterday, last night, this morning, this week, a weekday "
                                                "('tuesday afternoon'), or '3 days ago'"},
       "about": {"type": "string", "description": "optional word to narrow it down, e.g. 'song', 'Terraria', 'Discord'"}})
def recall_activity(when="today", about=""):
    import activity
    return activity.recall(when, about)


@tool("Pause or resume THOMAS's memory of what the user does on the PC, or say whether it's on ('stop remembering "
      "what I do', 'you can remember again').",
      {"action": {"type": "string", "enum": ["status", "pause", "resume"]}}, ["action"])
def activity_memory(action="status"):
    import activity
    if action == "pause":
        activity.set_enabled(False)
    elif action == "resume":
        activity.set_enabled(True)
    return {"status": "ok", "remembering": activity.enabled(), "keeps_days": getattr(config, "ACTIVITY_DAYS", 7)}


@tool("DELETE THOMAS's memory of what the user did on the PC: 'today' or 'all'. He confirms first.",
      {"when": {"type": "string", "enum": ["today", "all"]}}, ["when"], risky=True)
def forget_activity(when="all"):
    import activity
    return activity.forget(when)
