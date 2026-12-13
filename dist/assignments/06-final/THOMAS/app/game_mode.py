"""Game mode: when a game is running, or something else is keeping the graphics card busy (a Roblox Studio
play-test, a render, a video export), THOMAS swaps to a lighter brain so both stay fast, and swaps back after."""
import subprocess
import threading
import time

import psutil
import requests

import config
import log

# Folders games install into (Steam, Epic, Riot, EA, Ubisoft, Xbox, GOG, Battle.net, Roblox)
GAME_FOLDERS = ("\\steamapps\\common\\", "\\epic games\\", "\\riot games\\", "\\ea games\\",
                "\\ubisoft game launcher\\games\\", "\\xboxgames\\", "\\gog galaxy\\games\\", "\\battle.net\\",
                "\\roblox\\versions\\")
# Things in those folders that are NOT the game itself
NOT_GAMES = ("launcher", "riotclient", "crashhandler", "crashreport", "crashpad", "webhelper", "easyanticheat",
             "battleye", "unitycrash", "updater", "update", "installer", "setup", "redist", "vc_redist", "dxsetup",
             "steamservice", "epicwebhelper", "overlay", "anticheat", "bootstrap", "helper", "uninst", "robloxstudio")

BUSY_ON = 60        # % GPU use by ANOTHER program (THOMAS's own orb and brain don't count) that means "busy"
BUSY_OFF = 30       # ...and below this it's calm again


def running_game():
    """Name of a running game, or None."""
    extra = {g.lower() for g in getattr(config, "EXTRA_GAMES", [])}
    for p in psutil.process_iter(["name", "exe"]):
        name = (p.info.get("name") or "").lower()
        exe = (p.info.get("exe") or "").lower()
        if name in extra:
            return p.info["name"]
        if any(f in exe for f in GAME_FOLDERS) and not any(n in name for n in NOT_GAMES):
            return p.info["name"]
    return None


def gpu_use():
    """Graphics card use in % (NVIDIA), or None if it can't be read."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5, creationflags=0x08000000).stdout
        return int(out.strip().splitlines()[0])
    except Exception:
        return None


# never count these as "something else busy": Windows' compositor, the brain itself, THOMAS's own window
_OWN_NAMES = {"dwm.exe", "ollama.exe", "ollama app.exe", "ollama_llama_server.exe", "csrss.exe", "system", "idle"}


def others_gpu_use():
    """Highest graphics-card use (%) by any one program that isn't THOMAS, his brain or Windows' compositor.
    Per-program numbers come from Windows' GPU counters. None if they can't be read."""
    import os
    ps = ("$c=(Get-Counter '\\GPU Engine(*)\\Utilization Percentage' -ErrorAction SilentlyContinue).CounterSamples;"
          "foreach($x in $c){ if($x.CookedValue -gt 0.5 -and $x.InstanceName -match 'pid_(\\d+)_'){ "
          "'{0} {1}' -f $matches[1], [math]::Round($x.CookedValue,1) } }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             timeout=20, creationflags=0x08000000).stdout
    except Exception:
        return None
    use = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2:
            try:
                use[int(parts[0])] = use.get(int(parts[0]), 0.0) + float(parts[1])
            except ValueError:
                pass
    if not out.strip():
        return 0.0
    own = _own_pids()
    best, who = 0.0, None
    for pid, u in use.items():
        if pid in own:
            continue
        try:
            name = psutil.Process(pid).name().lower()
        except Exception:
            continue
        if name in _OWN_NAMES:
            continue
        if u > best:
            best, who = u, name
    LAST_BUSY["who"] = who
    return min(best, 100.0)


LAST_BUSY = {"who": None}


def _own_pids():
    """Every process that is THOMAS: this one, the launcher that started it, and everything they started
    (the orb's WebView2 processes)."""
    import os
    roots = {os.getpid()}
    try:
        me = psutil.Process(os.getpid())
        parent = me.parent()
        if parent and parent.name().lower().startswith("python"):
            roots.add(parent.pid)
    except Exception:
        pass
    main_py = os.path.join(config.HERE, "main.py").lower()
    for p in psutil.process_iter(["name", "cmdline"]):
        try:
            if (p.info["name"] or "").lower().startswith("python") and \
                    any(main_py == (c or "").lower().strip('"') for c in (p.info["cmdline"] or [])):
                roots.add(p.pid)
        except Exception:
            pass
    own = set(roots)
    for r in roots:
        try:
            own |= {c.pid for c in psutil.Process(r).children(recursive=True)}
        except Exception:
            pass
    return own


def _ollama(model, keep_alive):
    try:
        requests.post(config.OLLAMA_URL + "/api/generate",
                      json={"model": model, "prompt": "", "keep_alive": keep_alive}, timeout=300)
    except requests.RequestException:
        pass


def _saved_auto():
    try:
        import more_abilities
        v = more_abilities._state().get("auto_game_mode")
        return config.GAME_MODE if v is None else bool(v)
    except Exception:
        return config.GAME_MODE


class GameMode:
    """Automatic (a game or a busy GPU switches it on) and manual (the GAME button / "game mode on").
    A manual choice holds until the game situation changes (a game starts or closes); then auto takes over again.
    With auto off, only the button and voice switch it."""

    def __init__(self, brain, on_change, llm_busy=lambda: False):
        self.brain, self.on_change, self.llm_busy = brain, on_change, llm_busy
        self.game = None             # what triggered light mode (a game's name, "GPU busy" or "manual")
        self.auto = _saved_auto()
        self.manual = None           # None, "on" or "off": a choice made with the button / by voice
        self._manual_seen = None     # what auto-detection saw when that choice was made
        self._misses = 0
        self._busy_hits = 0
        self._lock = threading.Lock()
        threading.Thread(target=self._run, daemon=True, name="game-mode").start()

    # ---- the button / voice
    def set_manual(self, on):
        with self._lock:
            self.manual = "on" if on else "off"
            self._manual_seen = self._detect_quiet()
            if on and not self.game:
                self.game = "manual"
                self._switch(config.GAME_MODEL, config.MODEL, "manual")
            elif not on and self.game:
                was, self.game = self.game, None
                self._switch(config.MODEL, config.GAME_MODEL, None, was)
            else:
                self.on_change(self.game)
        return self.state()

    def toggle(self):
        return self.set_manual(not self.game)

    def set_auto(self, on):
        self.auto = bool(on)
        try:
            import more_abilities
            more_abilities._state(auto_game_mode=self.auto)
        except Exception:
            pass
        with self._lock:
            self.manual = None
            if not self.auto and self.game and self.game != "manual":
                was, self.game = self.game, None              # auto had switched it on: hand control back
                self._switch(config.MODEL, config.GAME_MODEL, None, was)
            else:
                self.on_change(self.game)
        return self.state()

    def state(self):
        return {"on": bool(self.game), "auto": self.auto, "why": self.game or ""}

    def _detect_quiet(self):
        try:
            return running_game() or ("GPU busy" if self.game == "GPU busy" else None)
        except Exception:
            return None

    def _run(self):
        while True:
            try:
                self._check()
            except Exception:
                log.error("game mode")
            time.sleep(config.GAME_CHECK_SECONDS)

    def _gpu_busy(self):
        """True after two checks in a row where something else keeps the GPU busy."""
        if not getattr(config, "GPU_BUSY_MODE", True) or self.llm_busy():
            return self.game == "GPU busy"           # can't tell while our own brain runs: keep the current state
        total = gpu_use()                            # quick whole-card reading first
        threshold = BUSY_OFF if self.game == "GPU busy" else BUSY_ON
        # the slower per-program reading only when the whole card is busy enough to matter
        use = total if total is not None and total < threshold else others_gpu_use()   # other programs only
        if use is None:
            # couldn't tell which program is using the card: don't guess (games are still found by name)
            return self.game == "GPU busy"
        if self.game == "GPU busy":
            self._busy_hits = self._busy_hits if use >= BUSY_OFF else 0
            return use >= BUSY_OFF
        self._busy_hits = self._busy_hits + 1 if use >= BUSY_ON else 0
        if self._busy_hits >= 3:                     # about 30 seconds of something else working the card hard
            log.event("gpu_busy", program=LAST_BUSY.get("who"), percent=round(use))
            return True
        return False

    def _check(self):
        with self._lock:
            self._check_locked()

    def _check_locked(self):
        game = running_game() or ("GPU busy" if self._gpu_busy() else None)
        if self.manual:
            if self.auto and bool(game) != bool(self._manual_seen):
                self.manual = None                   # the situation changed (a game started/closed): auto again
            else:
                return                               # respect the button
        if not self.auto:
            return
        if game and not self.game:
            self.game, self._misses = game, 0
            self._switch(config.GAME_MODEL, config.MODEL, game)
        elif not game and self.game:
            self._misses += 1                       # wait for 2 misses so a game restarting doesn't flip-flop
            if self._misses >= 2:
                was, self.game = self.game, None
                self._busy_hits = 0
                self._switch(config.MODEL, config.GAME_MODEL, None, was)
        elif game:
            self._misses = 0
            if game != self.game and self.game in ("GPU busy", "manual"):
                self.game = game                    # a real game started while "busy": name it

    def _switch(self, new, old, game, was=None):
        try:
            names = [m["name"] for m in requests.get(config.OLLAMA_URL + "/api/tags", timeout=5).json()["models"]]
        except Exception:
            names = []
        if new not in names and new + ":latest" not in names:
            log.event("game_mode", status="skipped", reason=f"{new} isn't downloaded (ollama pull {new})")
            if game:
                self.game = game                    # remember the game anyway, so we don't retry every check
            return
        log.event("game_mode", status="on" if game else "off", game=game or was, model=new)
        self.brain.model = new
        _ollama(old, 0)                             # unload the old brain: frees its graphics memory now
        try:
            self.brain.warm_up()                    # load the new one so the next reply is quick
        except Exception:
            _ollama(new, config.KEEP_ALIVE)
        self.on_change(game)
