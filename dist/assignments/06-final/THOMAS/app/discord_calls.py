"""Discord calls through YOUR Discord app, using Windows accessibility (no mouse, no bot):
notices incoming calls, answers/declines them, mutes, hangs up and starts calls."""
import re
import threading
import time

import config
import log
import discord_desktop as dd

# Button labels Discord uses (several variants, since Discord changes them now and then)
ACCEPT = re.compile(r"^(accept|accept call|answer|join call|join voice)$", re.I)
DECLINE = re.compile(r"^(decline|decline call|ignore|reject)$", re.I)
DISCONNECT = re.compile(r"^(disconnect|leave call|hang up|end call)$", re.I)
MUTE = re.compile(r"^(mute|unmute)$", re.I)
START_CALL = re.compile(r"^(start voice call|start call|call)$", re.I)
GENERIC = re.compile(r"incoming|is calling|calling|ringing|call|accept|decline|ignore|join|video|voice", re.I)


def _auto():
    import uiautomation as auto
    return auto


def _discord_windows():
    import ctypes
    import ctypes.wintypes as wt
    user32 = ctypes.windll.user32
    out = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and "Discord" in dd._title(hwnd):
            out.append(hwnd)
        return True

    user32.EnumWindows(proc(cb), 0)
    return out


class _Btn:
    """Lightweight button handle: label now, full control only when we need to press it."""
    def __init__(self, auto, el):
        self._auto, self.el, self.Name = auto, el, el.CurrentName or ""

    def control(self):
        return self._auto.Control.CreateControlFromElement(self.el)


def _all_buttons(auto, depth=30):
    """Every labelled button in Discord's windows, in one fast accessibility query (~0.03 s)."""
    ia = auto.uiautomation._AutomationClient.instance().IUIAutomation
    cond = ia.CreatePropertyCondition(auto.PropertyId.ControlTypeProperty, auto.ControlType.ButtonControl)
    found = []
    for hwnd in _discord_windows():
        arr = ia.ElementFromHandle(hwnd).FindAll(4, cond)          # 4 = all descendants
        for i in range(arr.Length):
            b = _Btn(auto, arr.GetElement(i))
            if b.Name:
                found.append(b)
    return found


def _buttons(auto, pattern, depth=30, pool=None):
    """Buttons whose label matches `pattern` (from `pool` if a scan was already done)."""
    pool = pool if pool is not None else _all_buttons(auto, depth)
    return [c for c in pool if pattern.match(c.Name.strip())]


def _invoke(btn):
    ctrl = btn.control() if isinstance(btn, _Btn) else btn
    try:
        ctrl.GetInvokePattern().Invoke()
    except Exception:
        ctrl.Click(simulateMove=False)


def _caller_near(auto, button):
    """Best guess at who is calling: text next to the Accept button that isn't a button label."""
    node = button.control() if isinstance(button, _Btn) else button
    for _ in range(4):
        node = node.GetParentControl()
        if not node:
            break
        texts = []
        for c, _ in auto.WalkControl(node, maxDepth=6):
            n = (c.Name or "").strip()
            if c.ControlTypeName in ("TextControl", "ImageControl") and n and not GENERIC.search(n) and len(n) < 40:
                texts.append(n)
        if texts:
            m = re.match(r"(.+?) is calling", " ".join(texts), re.I)
            return (m.group(1) if m else texts[0]).lstrip("@")
    return "Someone"


class CallWatcher:
    """Checks Discord about once a second for a ringing call and whether you're in a call."""

    def __init__(self, on_ring, on_ring_stopped, on_call_state):
        self.on_ring, self.on_ring_stopped, self.on_call_state = on_ring, on_ring_stopped, on_call_state
        self.ringing = False
        self.in_call = False
        self.caller = None
        self._logged_labels = False
        threading.Thread(target=self._run, daemon=True, name="discord-calls").start()

    def _run(self):
        auto = _auto()
        with auto.UIAutomationInitializerInThread():
            while True:
                try:
                    self._check(auto)
                except Exception:
                    pass                      # Discord closed / mid-redraw: just try again
                time.sleep(getattr(config, "CALL_CHECK_SECONDS", 1.5))

    def _check(self, auto):
        if not _discord_windows():
            if self.ringing:
                self.ringing = False
                self.on_ring_stopped()
            return
        pool = _all_buttons(auto)
        accept = _buttons(auto, ACCEPT, pool=pool)
        decline = _buttons(auto, DECLINE, pool=pool)
        ringing = bool(accept and decline)   # a real ring shows both buttons together
        if ringing and not self.ringing:
            self.caller = _caller_near(auto, accept[0])
            if not self._logged_labels:      # first ring: record the labels Discord used, for fixing later
                # only short, call-related labels: never chat text
                labels = sorted({c.Name.strip() for c in pool if len(c.Name) <= 30 and re.search(
                    r"call|accept|decline|ignore|answer|join|video|voice|mute|deafen|ring", c.Name, re.I)})
                log.event("discord_call_ui", note="button labels seen while ringing", labels=labels)
                self._logged_labels = True
            log.event("discord_call", status="ringing", caller=self.caller)
            self.on_ring(self.caller)
        elif not ringing and self.ringing:
            log.event("discord_call", status="ringing stopped")
            self.on_ring_stopped()
        self.ringing = ringing
        in_call = bool(_buttons(auto, DISCONNECT, pool=pool))
        if in_call != self.in_call:
            self.in_call = in_call
            log.event("discord_call", status="in call" if in_call else "call ended")
            self.on_call_state(in_call)


# ---------------------------------------------------------------- actions (called from THOMAS's thread)
def _with_auto(fn):
    auto = _auto()
    with auto.UIAutomationInitializerInThread():
        return fn(auto)


def answer():
    def go(auto):
        b = _buttons(auto, ACCEPT)
        if not b:
            return {"status": "error", "reason": "No call is ringing right now."}
        _invoke(b[0])
        return {"status": "answered"}
    return _with_auto(go)


def decline():
    def go(auto):
        b = _buttons(auto, DECLINE)
        if not b:
            return {"status": "error", "reason": "No call is ringing right now."}
        _invoke(b[0])
        return {"status": "declined"}
    return _with_auto(go)


def hang_up():
    def go(auto):
        b = _buttons(auto, DISCONNECT)
        if not b:
            return {"status": "error", "reason": "You're not in a call."}
        _invoke(b[0])
        return {"status": "hung up"}
    return _with_auto(go)


def set_mute(action="toggle"):
    def go(auto):
        b = _buttons(auto, MUTE)
        if not b:
            return {"status": "error", "reason": "Couldn't find Discord's mute button."}
        btn = b[0]
        try:
            muted = btn.control().GetTogglePattern().ToggleState == 1   # 1 = currently muted
        except Exception:
            muted = btn.Name.strip().lower() == "unmute"
        want = {"mute": True, "unmute": False}.get(action, not muted)
        if want != muted:
            _invoke(btn)
        return {"status": "ok", "muted": want}
    return _with_auto(go)


_pending_call = {"to": None}


def prepare_call(to):
    """Open the DM / group chat (nothing is dialled yet) so the user can confirm."""
    r = dd.read_chat(to, 1)                          # opens / reuses the chat
    if r.get("status") != "ok":
        return r
    _pending_call["to"] = r.get("chat")
    return {"status": "drafted_not_sent", "chat_opened": r.get("chat"),
            "note": "Not calling yet. Ask briefly, like: Call Sam?"}


def start_call():
    def go(auto):
        b = _buttons(auto, START_CALL)
        if not b:
            return {"status": "error", "reason": "Couldn't find the call button in that chat."}
        _invoke(b[0])
        return {"status": "calling", "chat": _pending_call.get("to")}
    return _with_auto(go)
