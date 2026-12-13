"""Plays music/videos in YOUR browser (Chrome/Edge/Brave), reusing the existing YouTube Music or YouTube tab
instead of opening a new one each time, and can open playlists from your YouTube Music library.
Works through Windows accessibility (like a screen reader) plus normal keyboard shortcuts."""
import ctypes
import ctypes.wintypes as wt
import difflib
import re
import time
import webbrowser

import discord_desktop as dd          # reuse the keyboard / clipboard / focus helpers
import log

user32 = ctypes.windll.user32
BROWSER_TITLE = re.compile(r" - (Google Chrome|Microsoft​? Edge|Microsoft Edge|Brave|Opera)$")
LIBRARY_URL = "https://music.youtube.com/library/playlists"
PLAY_URL = "https://music.youtube.com/watch?list={}"


def _auto():
    import uiautomation as auto
    return auto


def _browser_windows():
    out = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def cb(h, _):
        if user32.IsWindowVisible(h) and BROWSER_TITLE.search(dd._title(h)):
            out.append(h)
        return True

    user32.EnumWindows(proc(cb), 0)
    # windows on the desktop you're on come first, so THOMAS uses the browser in front of you
    return sorted(out, key=_cloaked)


def _windows_here_first(only_here=False):
    """Browser windows, the ones on the desktop you're looking at first.
    only_here: if any browser window is on this desktop, ignore the others (switching desktops on you is jarring)."""
    wins = _browser_windows()
    here = [h for h in wins if not _cloaked(h)]
    return here if (only_here and here) else wins


def _cloaked(h):
    """True for windows on another virtual desktop."""
    v = ctypes.c_int(0)
    try:
        ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:
        return False
    return v.value != 0


def _find_all(auto, hwnd, control_type):
    ia = auto.uiautomation._AutomationClient.instance().IUIAutomation
    cond = ia.CreatePropertyCondition(auto.PropertyId.ControlTypeProperty, control_type)
    arr = ia.ElementFromHandle(hwnd).FindAll(4, cond)
    return [arr.GetElement(i) for i in range(arr.Length)]


def _is_music_tab(name):
    return "YouTube Music" in name


def _is_video_tab(name):
    # Chrome may add notes after the title: "... - YouTube - High memory usage - 844 MB", "... - YouTube - Audio playing"
    # a tab on the YouTube home page is titled just "YouTube"
    return bool(re.search(r"(?: - |^)YouTube(?: - |\s*$)", name)) and "YouTube Music" not in name


def _find_tab(auto, which):
    """(window, tab element) of an existing YouTube Music / YouTube tab, or (None, None)."""
    test = _is_music_tab if which == "music" else _is_video_tab
    for hwnd in _windows_here_first(only_here=True):
        for el in _find_all(auto, hwnd, auto.ControlType.TabItemControl):
            if test(el.CurrentName or ""):
                return hwnd, el
    return None, None


def _fullscreen_video_window():
    """A browser window on THIS desktop showing a YouTube video full screen (its tabs are hidden then), or None."""
    import ctypes.wintypes as wt
    u = ctypes.windll.user32
    for h in _browser_windows():
        if _cloaked(h):
            continue
        title = re.sub(r" - (Google Chrome|Microsoft.*Edge|Brave)$", "", dd._title(h))
        if not _is_video_tab(title):
            continue
        r = wt.RECT()
        u.GetWindowRect(h, ctypes.byref(r))
        if -2 <= r.left <= 0 and -2 <= r.top <= 0 and r.right >= u.GetSystemMetrics(0) - 2 and \
                r.bottom >= u.GetSystemMetrics(1) - 2 and not _find_all(_auto(), h, _auto().ControlType.TabItemControl):
            return h
    return None


def _select_tab(auto, hwnd, el):
    ctrl = auto.Control.CreateControlFromElement(el)
    dd._focus(hwnd)
    try:
        ctrl.GetSelectionItemPattern().Select()
    except Exception:
        ctrl.Click(simulateMove=False)
    time.sleep(0.3)


def _navigate(hwnd, url):
    dd._focus(hwnd)
    dd._press(dd.VK_CONTROL, ord("L"))          # address bar
    time.sleep(0.15)
    dd._paste(url)
    time.sleep(0.1)
    before = dd._title(hwnd)
    dd._press(dd.VK_RETURN)
    _leave_if_asked(hwnd, before=before)


LEAVE_BUTTONS = ("leave", "leave page", "leave site")


def _chrome_windows_of(hwnd):
    """The browser window plus any other top-level windows of the same program (Chrome can show its
    'Leave site?' box as a separate little window)."""
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    out = [hwnd]
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def cb(h, _):
        p = wt.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid.value and h != hwnd and user32.IsWindowVisible(h):
            out.append(h)
        return True
    user32.EnumWindows(proc(cb), 0)
    return out


def _leave_if_asked(hwnd, wait=1.5, before=None):
    """YouTube (Music) asks 'Leave site?' when THOMAS changes the page while something plays. This is THOMAS's own
    navigation in his own music/video tab, so he answers it: Leave. Only runs right after he navigated that tab.
    Chrome shows the question as its own small window; the copy of the button inside the main window does nothing,
    so the real box is pressed first, and he checks that it really closed."""
    auto = _auto()
    t_end = time.time() + wait
    pressed = False
    if before is None:
        before = None
    while time.time() < t_end:
        wins = _chrome_windows_of(hwnd)
        boxes = [w for w in wins if re.search(r"leave (site|page)", dd._title(w), re.I)]
        if not pressed and not boxes and before is not None and dd._title(hwnd) != before:
            return False                              # the page is already changing: no question is coming
        if pressed and not boxes:
            log.event("browser", note="answered 'Leave site?' after changing the music/video page")
            return True
        for h in boxes + [w for w in wins if w not in boxes]:
            try:
                for el in _find_all(auto, h, auto.ControlType.ButtonControl):
                    if (el.CurrentName or "").strip().lower() in LEAVE_BUTTONS:
                        c = auto.Control.CreateControlFromElement(el)
                        try:
                            c.GetInvokePattern().Invoke()
                        except Exception:
                            c.Click(simulateMove=False)
                        pressed = True
                        break
                if pressed and h in boxes:
                    break
            except Exception:
                pass
        if pressed and not boxes:
            # pressed a button but no separate box was ever shown: give the tab a moment, then we're done
            time.sleep(0.4)
            if not [w for w in _chrome_windows_of(hwnd) if re.search(r"leave (site|page)", dd._title(w), re.I)]:
                log.event("browser", note="answered 'Leave site?' after changing the music/video page")
                return True
        time.sleep(0.2)
    if pressed:
        log.event("browser", note="tried to answer 'Leave site?' but it stayed open")
    return False


def open_url(url, which):
    """Open `url` in the existing music/video tab if there is one, otherwise in a new tab (first time only)."""
    auto = _auto()
    with auto.UIAutomationInitializerInThread():
        full = _fullscreen_video_window() if which == "video" else None
        if full:
            # the video in front of you is full screen: leave full screen, then reuse that same tab
            dd._focus(full)
            dd._press(0x1B)                     # Esc leaves full screen
            time.sleep(0.6)
            _navigate(full, url)
            return "reused tab"
        hwnd, tab = _find_tab(auto, which)
        if tab is not None:
            _select_tab(auto, hwnd, tab)
            _navigate(hwnd, url)
            return "reused tab"
        here = [h for h in _browser_windows() if not _cloaked(h)]
        if here:
            dd._focus(here[0])
            dd._press(dd.VK_CONTROL, ord("T"))
            time.sleep(0.4)
            dd._paste(url)
            time.sleep(0.1)
            dd._press(dd.VK_RETURN)
            return "new tab"
    webbrowser.open(url)
    return "new tab"


def play_playlist(name):
    """Open the YouTube Music library, find the playlist called `name`, and press Play."""
    auto = _auto()
    with auto.UIAutomationInitializerInThread():
        hwnd, tab = _find_tab(auto, "music")
        if tab is not None:
            _select_tab(auto, hwnd, tab)
            _navigate(hwnd, LIBRARY_URL)
        else:
            webbrowser.open(LIBRARY_URL)
            for _ in range(20):
                time.sleep(0.5)
                hwnd, tab = _find_tab(auto, "music")
                if tab is not None:
                    break
            if tab is None:
                return {"status": "error", "reason": "Couldn't open YouTube Music in the browser."}
        # wait for the library to load, then find the playlist by its title
        titles, target = {}, None
        for _ in range(12):
            time.sleep(0.6)
            for el in _find_all(auto, hwnd, auto.ControlType.HyperlinkControl):
                n = (el.CurrentName or "").strip()
                if n and len(n) < 80:
                    titles.setdefault(n, el)
            if titles:
                key = name.lower().strip()
                exact = [t for t in titles if t.lower() == key]
                part = [t for t in titles if key in t.lower()]
                close = difflib.get_close_matches(key, [t.lower() for t in titles], n=1, cutoff=0.6)
                pick = exact or part or [t for t in titles if close and t.lower() == close[0]]
                if pick:
                    target = pick[0]
                    break
        if not target:
            if "Sign in" in titles:
                return {"status": "error", "reason": "YouTube Music isn't signed in in this browser."}
            return {"status": "not_found", "reason": f"No playlist called '{name}' in the library.",
                    "some_library_items": [t for t in titles][:25]}
        # Best: play the playlist by its ID (watch?list=...). That starts THIS playlist from the top, instead of
        # pressing a "Play" button, which can hit the player bar and just resume whatever was queued before.
        list_id = _list_id(_link_of(auto, titles[target]))
        if not list_id:
            ctrl = auto.Control.CreateControlFromElement(titles[target])
            try:
                ctrl.GetInvokePattern().Invoke()
            except Exception:
                ctrl.Click(simulateMove=False)
            for _ in range(12):                      # the playlist page's address holds its ID
                time.sleep(0.5)
                list_id = _list_id(_address(auto, hwnd))
                if list_id:
                    break
        if list_id:
            _navigate(hwnd, PLAY_URL.format(list_id))
            return {"status": "playing", "playlist": target}
        # Fallback: press Play/Shuffle in the playlist header, never the player bar at the bottom.
        for _ in range(12):
            time.sleep(0.6)
            for el in _header_buttons(auto, hwnd):
                b = auto.Control.CreateControlFromElement(el)
                try:
                    b.GetInvokePattern().Invoke()
                except Exception:
                    b.Click(simulateMove=False)
                return {"status": "playing", "playlist": target}
        return {"status": "opened_not_playing", "playlist": target,
                "note": "Opened the playlist but couldn't find its Play button."}


def _list_id(text):
    m = re.search(r"[?&]list=([\w-]+)", text or "") or re.search(r"/browse/VL([\w-]+)", text or "")
    return m.group(1) if m else None


def _link_of(auto, el):
    """The web address a hyperlink points to (Chrome exposes it as the link's value)."""
    try:
        return auto.Control.CreateControlFromElement(el).GetValuePattern().Value
    except Exception:
        return ""


def _address(auto, hwnd):
    """What's in the browser's address bar."""
    for el in _find_all(auto, hwnd, auto.ControlType.EditControl):
        if "address" in (el.CurrentName or "").lower():
            try:
                return auto.Control.CreateControlFromElement(el).GetValuePattern().Value
            except Exception:
                return ""
    return ""


def _header_buttons(auto, hwnd):
    """Play/Shuffle buttons in the page itself (upper part of the window), not the player bar at the bottom."""
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    cut = r.top + (r.bottom - r.top) * 0.72
    out = []
    for el in _find_all(auto, hwnd, auto.ControlType.ButtonControl):
        n = (el.CurrentName or "").strip().lower()
        if n in ("play", "shuffle", "play all"):
            try:
                if el.CurrentBoundingRectangle.bottom < cut:
                    out.append(el)
            except Exception:
                pass
    return out
