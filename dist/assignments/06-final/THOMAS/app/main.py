"""THOMAS - start here.  Run:  .venv\\Scripts\\pythonw.exe main.py"""
import ctypes
import datetime
import json
import os
import sys
import queue
import random
import subprocess
import threading
import time

import requests

# WebView2 normally draws through DirectComposition, which ignores window shapes. Turning it off lets
# the orb window be cut into a circle (see App._round).
os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
    os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "") + " --disable-direct-composition").strip()
import webview  # noqa: E402

import config
import log
import tools
from brain import Brain, split_sentences
from discord_calls import CallWatcher
import desktops
from game_mode import GameMode
from memory import Memory
from voice import Listener, Speaker

# Amber HUD frame injected over any website opened in the web panel (visual only).
FRAME_JS = r"""
(function(){
 if(document.getElementById('__thomas_frame'))return;
 var d=document.createElement('div');d.id='__thomas_frame';
 d.style.cssText='position:fixed;inset:0;pointer-events:none;z-index:2147483647;border:2px solid rgba(255,150,30,.75);box-shadow:inset 0 0 28px rgba(255,120,0,.35)';
 function c(css){var e=document.createElement('div');e.style.cssText='position:absolute;width:46px;height:46px;border:0 solid #ffb347;'+css;d.appendChild(e)}
 c('top:6px;left:6px;border-top-width:3px;border-left-width:3px');c('top:6px;right:6px;border-top-width:3px;border-right-width:3px');
 c('bottom:6px;left:6px;border-bottom-width:3px;border-left-width:3px');c('bottom:6px;right:6px;border-bottom-width:3px;border-right-width:3px');
 var t=document.createElement('div');t.textContent='THOMAS  //  WEB LINK';
 t.style.cssText='position:absolute;top:0;left:70px;padding:3px 14px;background:rgba(25,10,0,.9);color:#ffb347;font:11px Consolas,monospace;letter-spacing:.3em;border:1px solid rgba(255,150,30,.6);border-top:none';
 d.appendChild(t);document.documentElement.appendChild(d);
})();
"""


# Where THOMAS can sit when he's an orb: (fraction across, fraction down) of the screen's work area.
SPOTS = {"top_left": (0, 0), "top": (.5, 0), "top_right": (1, 0), "left": (0, .5), "center": (.5, .5),
         "right": (1, .5), "bottom_left": (0, 1), "bottom": (.5, 1), "bottom_right": (1, 1)}


class App:
    def __init__(self):
        self.memory = Memory()
        self.brain = Brain(self.memory)
        self.inbox = queue.Queue()
        self.win = None
        self.web = None
        self.speaking = False
        self.thinking = False
        self.speaker = None
        self.listener = None
        self.fullscreen = False
        self.mode = "full"                    # "full" (whole screen) or "orb" (small, floating)
        self.spot = config.ORB_SPOT
        self.orb_size = config.ORB_SIZE
        self.hidden = False
        self.before_web = None
        self.layout_lock = threading.RLock()
        self.follow_desktops = False
        self.game_mode = None
        self.ui_docked = False
        tools.ctx.update(memory=self.memory, open_web=self.open_web, move=self.move_to,
                         notify=lambda msg: self.inbox.put(("say", msg)))

    # ------------------------------------------------------------ UI bridge
    def ui(self, fn, *args):
        try:
            self.win.evaluate_js(f"window.ui && ui.{fn}({','.join(json.dumps(a) for a in args)})")
        except Exception:
            pass

    def status(self):
        mic = "OFF" if not (self.listener and self.listener.enabled) else (
            "LOADING" if not self.listener.model else "ON")
        line = f"MODEL {self.brain.model.upper()}{' (GAME MODE)' if self.game_mode and self.game_mode.game else ''}  ·  MIC {mic}  ·  SAY \"{config.NAME}\""
        if line != getattr(self, "_status_line", None):           # only send it when it changed
            self._status_line = line
            self.ui("status", line)

    # ------------------------------------------------------------ speaking
    def start_speech(self):
        """Pipeline: sentences -> voice synthesis -> playback, all overlapping,
        so sentence 1 plays while sentence 2 is being generated."""
        texts, audios, done = queue.Queue(), queue.Queue(), threading.Event()
        cancel = threading.Event()
        self.cancel_speech = cancel

        def synth():
            while True:
                s = texts.get()
                if s is None:
                    audios.put(None)
                    return
                if cancel.is_set():
                    continue                      # interrupted: drop the rest of the reply
                try:
                    a, sr = self.speaker.synth(s) if self.speaker else (None, 0)
                except Exception:
                    a, sr = None, 0
                audios.put((s, a, sr))

        def play():
            first = True
            while True:
                item = audios.get()
                if item is None or cancel.is_set():
                    break
                s, a, sr = item
                self.speaking = True
                if a is not None:
                    self.ui("speak", s, Speaker.envelope(a, sr), 33, not first)
                    Speaker.play(a, sr)
                else:
                    self.ui("speak", s, None, 33, not first)
                    time.sleep(min(10, 0.065 * len(s)))
                first = False
            if not cancel.is_set():
                time.sleep(0.25)      # let the room echo die before listening again
            self.speaking = False
            self.ui("state", "idle")
            done.set()

        threading.Thread(target=synth, daemon=True).start()
        threading.Thread(target=play, daemon=True).start()
        return texts, done

    def interrupt(self):
        """You started talking over THOMAS: stop speaking immediately and listen."""
        c = getattr(self, "cancel_speech", None)
        if c and not c.is_set():
            c.set()
            Speaker.stop()
            self.ui("state", "idle")
            self.ui("listening", True); self._listening_shown = True
            log.event("interrupted", note="user talked over THOMAS")

    def finish_speech(self, texts, done, reply="", follow_up=None):
        texts.put(None)
        done.wait()
        if follow_up is False:
            return
        if self.listener:
            if self.listener.in_call and not reply.rstrip().endswith("?"):
                return              # on a call: no follow-up window, so he doesn't answer your friends
            # A question from THOMAS gets a longer window to answer without saying his name.
            wait = config.QUESTION_FOLLOWUP_SECONDS if reply.rstrip().endswith("?") else config.FOLLOWUP_SECONDS
            self.listener.awake_until = max(self.listener.awake_until, time.time() + wait)
            self.ui("listening", True); self._listening_shown = True

    def say(self, text, follow_up=None):
        texts, done = self.start_speech()
        for s in split_sentences(text):
            texts.put(s)
        self.finish_speech(texts, done, text, follow_up)

    # ------------------------------------------------------------ main loop
    def worker(self):
        while True:
            kind, text = self.inbox.get()
            if kind == "say":
                log.event("thomas_says", text=text)
                # something he says on his own ("THOMAS is online", "your download's done") doesn't open the
                # listen-without-his-name window, so a video or game in the background isn't taken as a reply;
                # a question ("Want to watch it?") does
                if self.listener:
                    self.listener.barge_followup = False          # interrupting an announcement just stops it
                self.say(text, follow_up=text.rstrip().endswith("?"))
                continue
            if self.listener:
                # interrupting his answer to something you SAID: he listens. Typed requests don't wake the mic.
                self.listener.barge_followup = kind == "voice"
            self.thinking = True
            self.ui("heard", text)
            self.ui("state", "think")
            texts, done = self.start_speech()
            t0, first = time.time(), []

            def on_sentence(s):
                if not first:
                    first.append(round(time.time() - t0, 2))
                texts.put(s)

            reply, err = "", None
            self.brain.trace = []
            try:
                reply = self.brain.ask(text, on_action=lambda n: self.ui("action", n), on_sentence=on_sentence)
            except requests.ConnectionError:
                err = "Ollama not reachable"
                reply = f"I can't reach my language model, {self.memory.title}. Ollama doesn't appear to be running."
                texts.put(reply)
            except Exception as e:
                err = f"{type(e).__name__}: {e}"
                log.error("brain")
                reply = f"Something went wrong on my end, {self.memory.title}. {str(e)[:120]}"
                texts.put(reply)
            finally:
                self.thinking = False
            log.event("turn", source="voice" if kind == "voice" else "typed", you=text, thomas=reply,
                      actions=[_log_safe(a) for a in self.brain.trace], pending_confirmation=self.brain.pending,
                      mode=getattr(self.brain, "mode", "command"),
                      first_words_sec=first[0] if first else None,
                      reply_done_sec=round(time.time() - t0, 2), error=err)
            # Only a spoken request opens the listen-without-his-name window afterwards. If you typed (or a
            # shortcut sent it), room chatter mustn't be taken as your reply; a question still gets the window.
            self.finish_speech(texts, done, reply,
                               follow_up=None if kind == "voice" or reply.rstrip().endswith("?") else False)
            # Fold older exchanges into long-term memory in batches, while idle.
            if len(self.brain.retired) >= 6 and self.inbox.empty():
                threading.Thread(target=self.brain.maintain, daemon=True).start()

    # ------------------------------------------------------------ Discord calls
    def on_game_change(self, game):
        self.status()
        self.ui("perf", 30 if game else 60)          # lighter animation while gaming
        if self.game_mode:
            self.ui("game", self.game_mode.state())
        was_on = getattr(self, "_game_was", None)
        self._game_was = game
        if bool(was_on) == bool(game):
            return                                    # only a button refresh, nothing switched
        if config.GAME_MODE_ANNOUNCE:
            if game == "manual":
                line = "Game mode on."
            elif game == "GPU busy":
                line = "Something's working the graphics card hard, so I've switched to my lighter brain to keep up."
            elif game:
                line = "Game mode on. Lighter brain, so your game runs smooth."
            else:
                line = "Full brain is back."
            self.inbox.put(("say", line))

    def on_call_ring(self, caller):
        """Someone's calling: ask 'pick up?' and treat the next yes/no as the answer."""
        if self.brain.speaker:
            return
        if self.brain.pending:
            tools.cancel(*self.brain.pending)
        self.brain.pending = ("answer_discord_call", {})
        self.inbox.put(("say", f"{caller} is calling, {self.memory.title}. Pick up?"))

    def on_call_ring_stopped(self):
        if self.brain.pending and self.brain.pending[0] == "answer_discord_call":
            self.brain.pending = None

    def on_call_state(self, in_call):
        """On a call, THOMAS goes quiet: he only answers when you say 'Thomas'."""
        if self.listener:
            self.listener.in_call = in_call
            if in_call:
                self.listener.awake_until = 0
        self.ui("notice", "On a Discord call: say \"Thomas\" to talk to me." if in_call else "")

    # ------------------------------------------------------------ window layout
    def _screen(self):
        try:
            s = webview.screens[0]
            return s.width, s.height
        except Exception:
            return 1920, 1080

    def _screen_px(self):
        """(whole screen, screen minus taskbar) in real pixels."""
        from System.Windows.Forms import Screen
        return Screen.PrimaryScreen.Bounds, Screen.PrimaryScreen.WorkingArea

    def _scale(self):
        try:
            return float(self.win.native._scale or 1)
        except Exception:
            return 1.0

    def _hwnd(self):
        try:
            return int(self.win.native.Handle.ToInt64())
        except Exception:
            return ctypes.windll.user32.FindWindowW(None, config.NAME)

    def _place(self, x, y, w, h, top, activate=False):
        """Move/size the window in real pixels. Async, so it can never deadlock the window's UI thread."""
        flags = 0x4000 | (0 if activate else 0x0010)          # ASYNCWINDOWPOS (+ NOACTIVATE)
        ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(self._hwnd()), ctypes.c_void_p(-1 if top else -2),
                                          int(x), int(y), int(w), int(h), flags)

    def _round(self, d=None):
        """Orb: cut the window into a circle d real pixels wide. None: back to a rectangle."""
        try:
            from ctypes import wintypes
            u = ctypes.windll.user32
            u.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HANDLE, wintypes.BOOL]
            ctypes.windll.gdi32.CreateEllipticRgn.restype = wintypes.HANDLE
            if not d:
                u.SetWindowRgn(self._hwnd(), None, True)
                return
            # pywebview turns on Windows 11's Mica backdrop in dark mode; Windows draws it as a gray square
            # behind the window, ignoring the circle. Switch the backdrop off.
            ctypes.windll.dwmapi.DwmSetWindowAttribute(self._hwnd(), 38, ctypes.byref(ctypes.c_int(1)), 4)
            pad = max(2, d // 40)
            u.SetWindowRgn(self._hwnd(), ctypes.windll.gdi32.CreateEllipticRgn(pad, pad, d - pad + 1, d - pad + 1), True)
        except Exception:
            log.error("round window")

    def _pin(self, on):
        """Orb: on every virtual desktop. Full screen: only the desktop you're on."""
        if self.follow_desktops:
            desktops.pin(self._hwnd(), on)

    def on_desktop_switch(self, number):
        """You switched virtual desktops: if he's full screen, shrink to the orb and come along."""
        if self.mode == "full" and not self.ui_docked and not self.hidden:
            log.event("desktop_switch", desktop=number, action="following as the orb")
            self.set_layout("orb")

    def set_layout(self, mode, spot=None, size=None):
        """mode "full": covers the whole screen.  mode "orb": a small round orb at a spot, above other windows.
        (We size the borderless window ourselves: pywebview's full-screen toggle changes window settings
        that break the round shape.)"""
        with self.layout_lock:
            if self.hidden:
                self.win.restore()
                self.hidden = False
                time.sleep(0.2)
            screen, work = self._screen_px()
            if mode == "full":
                self._round(None)
                self._pin(False)
                self.ui("mode", "full")
                # 3px past every edge hides the thin gray line frameless WebView windows have at their border
                self._place(screen.X - 3, screen.Y - 3, screen.Width + 6, screen.Height + 6, top=False, activate=True)
                try:
                    ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(self._hwnd()))
                except Exception:
                    pass
            else:
                self.spot = spot if spot in SPOTS else self.spot
                self.orb_size = max(160, min(720, int(size or self.orb_size)))
                k = self._scale()
                d, m = int(self.orb_size * k), int(10 * k)
                fx, fy = SPOTS[self.spot]
                self.ui("mode", "compact")
                self._place(work.X + m + fx * (work.Width - 2 * m - d), work.Y + m + fy * (work.Height - 2 * m - d),
                            d, d, top=True)
                self._round(d)
                self._pin(True)
            self.fullscreen = mode == "full"
            self.mode = mode

    def move_to(self, where, size=None):
        """Voice/tool entry point: move THOMAS himself around the screen (optionally size="smaller"/"bigger")."""
        w = (where or "").strip().lower().replace("-", "_").replace(" ", "_")
        w = {"fullscreen": "full_screen", "full": "full_screen", "middle": "center", "centre": "center",
             "minimize": "hide", "come_back": "show", "larger": "bigger"}.get(w, w)
        if w == "hide":
            self.win.minimize()
            self.hidden = True
        elif w == "show":
            self.set_layout("full" if not self.hidden or self.mode == "full" else self.mode)
        elif w == "full_screen":
            self.set_layout("full")
        elif w in ("smaller", "bigger"):
            if self.mode == "full":
                self.set_layout("orb", "center", 440 if w == "smaller" else 600)
            else:
                self.set_layout("orb", self.spot, self.orb_size * (0.72 if w == "smaller" else 1.38))
        elif w in SPOTS:
            base = config.ORB_SIZE if self.mode == "full" else self.orb_size
            new = base * (0.72 if size == "smaller" else 1.38 if size == "bigger" else 1)
            self.set_layout("orb", w, new if size else (None if self.mode != "full" else None))
        else:
            return {"status": "error", "reason": f"unknown position {where!r}"}
        log.event("move", to=w, mode=self.mode, spot=self.spot, size=self.orb_size)
        return {"status": "ok", "now": "full screen" if self.mode == "full" else f"orb, {self.spot.replace('_', ' ')}"}

    def toggle_fullscreen(self):
        """The full-screen button / F11 / double-click: switch between full screen and the orb."""
        if self.ui_docked:
            return self.fullscreen
        threading.Thread(target=self.set_layout, args=("orb" if self.mode == "full" else "full",), daemon=True).start()
        return self.mode != "full"

    # ------------------------------------------------------------ web panel
    def open_web(self, url, label):
        sw, sh = self._screen()
        d = config.DOCKED_SIZE
        if not self.ui_docked:
            self.before_web = (self.mode, self.spot, self.orb_size)
        self.ui_docked = True
        self.set_layout("orb", "bottom_left", d)
        if self.web:
            self.web.load_url(url)
        else:
            w = webview.create_window(f"{config.NAME} // {label}", url, x=d + 30, y=24,
                                      width=sw - d - 54, height=sh - 110, background_color="#0a0400")
            w.events.loaded += lambda: w.evaluate_js(FRAME_JS)
            w.events.closed += self._web_closed
            self.web = w
        return {"status": "opened", "url": url}

    def _web_closed(self):
        self.web = None
        self.ui_docked = False
        mode, spot, size = self.before_web or ("full", self.spot, self.orb_size)
        self.set_layout(mode, spot, size)

    # ------------------------------------------------------------ startup
    def ensure_ollama(self):
        for attempt in range(3):
            try:
                names = [m["name"] for m in requests.get(config.OLLAMA_URL + "/api/tags", timeout=15).json()["models"]]
                if config.MODEL not in names and config.MODEL + ":latest" not in names:
                    self.ui("notice", f"Model {config.MODEL} is not downloaded. Run: ollama pull {config.MODEL}")
                    return False
                self.brain.warm_up()
                return True
            except (requests.ConnectionError, requests.Timeout):
                if attempt == 0:
                    exe = os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")
                    try:
                        subprocess.Popen([exe if os.path.exists(exe) else "ollama", "serve"],
                                         creationflags=0x08000000)
                    except Exception:
                        pass
                time.sleep(4)
        self.ui("notice", "Ollama isn't running. Install it from ollama.com, then restart THOMAS.")
        return False

    def on_start(self):
        # Wait until the window really exists before touching it (doing it earlier can deadlock startup).
        self.win.events.shown.wait(30)
        self.win.events.loaded.wait(30)
        self._set_icon()
        if config.FOLLOW_DESKTOPS and desktops.available():
            self.follow_desktops = True
            desktops.DesktopWatcher(self.on_desktop_switch)
        self.set_layout("full" if config.START_FULLSCREEN else "orb")
        self.status()
        self._start_abilities()
        import commands
        commands.serve(lambda text: self.inbox.put(("ask", text)))     # commands.py: --ask from shortcuts
        self.speaker = Speaker()
        self.listener = Listener(
            on_command=lambda t: self.inbox.put(("voice", t)),
            on_wake=lambda: (self.inbox.put(("say", random.choice([f"Yes, {self.memory.title}?", f"At your service, {self.memory.title}?",
                                                                    f"How can I help, {self.memory.title}?"]))),
                             self.brain.preload("wake word")),
            is_busy=lambda: self.speaking or self.thinking,
            is_speaking=lambda: self.speaking,
            on_barge=self.interrupt,
            on_status=lambda s: self.ui("notice", s),
        )
        threading.Thread(target=self.worker, daemon=True).start()
        threading.Thread(target=self._status_ticker, daemon=True).start()
        if config.DISCORD_CALLS:
            tools.ctx["calls"] = CallWatcher(on_ring=self.on_call_ring, on_ring_stopped=self.on_call_ring_stopped,
                                             on_call_state=self.on_call_state)
        import brain as brain_mod                     # always there: the GAME/AUTO buttons work even with auto off
        self.game_mode = GameMode(self.brain, on_change=self.on_game_change,
                                  llm_busy=lambda: brain_mod.ACTIVE[0] > 0 or self.thinking or self.speaking)
        tools.ctx["game_mode"] = self.game_mode
        tools.ctx["app"] = self
        self.ui("game", self.game_mode.state())
        import personal
        self.ui("owner", personal.name())
        time.sleep(0.5)              # first check runs right away, so the right brain gets warmed below
        ok = self.ensure_ollama()
        h = datetime.datetime.now().hour
        part = "morning" if h < 12 else "afternoon" if h < 18 else "evening"
        title = self.memory.title
        greet = (f"Good {part}, {title}." if self.memory.has_title else f"Good {part}.") + \
            f" {config.NAME} is online and at your service."
        if not ok:
            greet += " Although my language model isn't available yet."
        elif not self.memory.user_name:
            greet += " I don't believe we've been properly introduced. What should I call you?"
            self.brain.awaiting_name = True           # the next short answer is their name (brain._naming)
        self.inbox.put(("say", greet))

    def _start_abilities(self):
        """Reminders/alerts/folder watching, background tasks, file index and the hidden research browser."""
        try:
            import agent
            import files
            import scheduler
            import web
            from hidden_browser import HiddenBrowser
            busy = lambda: self.thinking or self.speaking
            say = lambda text: self.inbox.put(("say", text))
            run = lambda command: self.inbox.put(("ask", command))
            tools.ctx["say"] = say
            import google_services
            scheduler.EXTRA += [(lambda: google_services.check_upcoming(say), 12),     # every minute
                                (lambda: google_services.check_mail(say), 36)]         # every 3 minutes
            scheduler.start(say=say, run=run, busy=busy)
            import more_abilities
            more_abilities.restore_keep_awake()
            import location
            location.refresh_in_background()            # find the user's city (never blocks startup)
            import focus
            threading.Thread(target=focus.warm_quick_sort, daemon=True, name="quick-sort").start()
            import proactive
            proactive.start(say=say, busy=busy, brain=self.brain)     # he notices things on his own
            import activity
            activity.start()                                         # memory of your day (last 7 days)
            agent.setup(say=say, busy=busy, model=lambda: self.brain.model)
            web.set_browser(HiddenBrowser().eval)
            if getattr(config, "FILE_INDEX", True):
                files.start_background()
        except Exception:
            log.error("abilities")

    def _set_icon(self):
        """Taskbar/title-bar icon (pywebview only sets it for GTK/Qt)."""
        ico = os.path.join(config.HERE, "ui", "thomas.ico")
        if not os.path.exists(ico):
            return
        try:
            u = ctypes.windll.user32
            u.LoadImageW.restype = ctypes.c_void_p
            for size, which in ((256, 1), (32, 0)):
                h = u.LoadImageW(None, ico, 1, size, size, 0x10)
                if h:
                    u.PostMessageW(ctypes.c_void_p(self._hwnd()), 0x80, which, ctypes.c_void_p(h))
        except Exception:
            pass

    def _status_ticker(self):
        n = 0
        while True:
            self.status()
            if self.listener and time.time() > self.listener.awake_until and getattr(self, "_listening_shown", True):
                self.ui("listening", False)
                self._listening_shown = False
            if n % 2 == 0:
                self._check_seen()
            n += 1
            time.sleep(1)

    def _check_seen(self):
        """Nobody can see the orb (minimised, on another desktop, or a window fully covers it): stop drawing."""
        u = ctypes.windll.user32
        try:
            h = self._hwnd()
            if not h:
                return
            seen = True
            cloaked = ctypes.c_int(0)
            ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
            if u.IsIconic(h) or not u.IsWindowVisible(h) or cloaked.value:
                seen = False
            else:
                import ctypes.wintypes as wt
                fg = u.GetForegroundWindow()
                if fg and fg != h:
                    a, b = wt.RECT(), wt.RECT()
                    u.GetWindowRect(h, ctypes.byref(a))
                    u.GetWindowRect(fg, ctypes.byref(b))
                    on_top = u.GetWindowLongW(h, -20) & 0x8           # WS_EX_TOPMOST (the small orb floats on top)
                    ow = max(0, min(a.right, b.right) - max(a.left, b.left))
                    oh = max(0, min(a.bottom, b.bottom) - max(a.top, b.top))
                    area = max(1, (a.right - a.left) * (a.bottom - a.top))
                    # covered if the window in front hides ~90% of him (a maximised app stops at the taskbar)
                    if not on_top and ow * oh >= 0.9 * area:
                        seen = False
            if seen != getattr(self, "_seen", None):
                self._seen = seen
                self.ui("visible", seen)
        except Exception:
            pass


def _log_safe(action):
    """What was on the screen isn't written to the logs: only which window and how much text."""
    if isinstance(action, dict) and action.get("tool") == "read_screen" and isinstance(action.get("result"), dict):
        r = dict(action["result"])
        if "text" in r:
            r["text"] = f"<{len(r['text'])} characters, not logged>"
        return dict(action, result=r)
    if isinstance(action, dict) and action.get("tool") == "recall_activity" and isinstance(action.get("result"), dict):
        r = {k: (f"<{len(v)} items, not logged>" if isinstance(v, (list, dict)) else v)
             for k, v in action["result"].items()}
        return dict(action, result=r)
    return action


class Api:
    """Functions the UI's JavaScript can call. (Underscore names are hidden from JS.)"""

    def __init__(self, app):
        self._app = app

    def send(self, text):
        if text and text.strip():
            self._app.inbox.put(("ask", text.strip()))

    def toggle_mic(self):
        L = self._app.listener
        if L:
            L.enabled = not L.enabled
            self._app.status()
            return L.enabled
        return False

    def toggle_fullscreen(self):
        return self._app.toggle_fullscreen()

    def toggle_game(self):
        gm = self._app.game_mode
        if gm:
            threading.Thread(target=gm.toggle, daemon=True).start()     # swapping brains takes a few seconds
            return {"on": not gm.game, "auto": gm.auto}
        return None

    def toggle_auto_game(self):
        gm = self._app.game_mode
        if gm:
            threading.Thread(target=gm.set_auto, args=(not gm.auto,), daemon=True).start()
            return {"on": bool(gm.game), "auto": not gm.auto}
        return None

    def minimize(self):
        self._app.win.minimize()
        self._app.hidden = True

    def quit(self):
        os._exit(0)


def _already_running():
    """Launching THOMAS again just brings the running one to the front."""
    k, u = ctypes.windll.kernel32, ctypes.windll.user32
    main.mutex = k.CreateMutexW(None, False, "Local\\THOMAS_AI_single_instance")
    if k.GetLastError() != 183:          # ERROR_ALREADY_EXISTS
        return False
    h = u.FindWindowW(None, config.NAME)
    if h:
        u.ShowWindow(h, 9)
        u.SetForegroundWindow(h)
    return True


def main():
    if "--ask" in sys.argv:                       # pythonw main.py --ask "move to the top right"
        import commands
        text = " ".join(sys.argv[sys.argv.index("--ask") + 1:]).strip()
        if text and commands.send(text):
            return
    if _already_running():
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("THOMAS.Assistant")   # its own taskbar icon
    except Exception:
        pass
    log.capture_crashes()
    log.event("startup", model=config.MODEL, voice=config.VOICE, whisper=config.WHISPER_MODEL)
    app = App()
    w, h = config.WINDOW_SIZE
    app.win = webview.create_window(
        config.NAME, os.path.join(config.HERE, "ui", "index.html"), js_api=Api(app),
        width=w, height=h, frameless=True, easy_drag=True, on_top=config.ALWAYS_ON_TOP, shadow=False,
        background_color="#030100", min_size=(120, 120))
    ico = os.path.join(config.HERE, "ui", "thomas.ico")
    webview.start(app.on_start, icon=ico if os.path.exists(ico) else None)


if __name__ == "__main__":
    main()
