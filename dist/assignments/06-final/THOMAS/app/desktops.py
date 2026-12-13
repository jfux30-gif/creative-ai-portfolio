"""Virtual desktops (Win+Ctrl+Left/Right): let THOMAS follow you from desktop to desktop.

While he's the small orb, his window is pinned to every desktop. If you switch desktops while he's
full screen, he shrinks into the orb and comes with you; "go full screen" brings him back on the
desktop you're on."""
import threading
import time

import log

try:
    import comtypes
    from pyvda import AppView, VirtualDesktop
except Exception:                       # pyvda missing or this Windows build isn't supported
    AppView = VirtualDesktop = None


def _com():
    try:
        comtypes.CoInitialize()        # each thread needs COM; harmless if already done
    except OSError:
        pass


def available():
    if not AppView:
        return False
    try:
        _com()
        VirtualDesktop.current()
        return True
    except Exception:
        return False


def current():
    _com()
    return VirtualDesktop.current().number


def pin(hwnd, on):
    """on=True: show on every desktop. on=False: live only on the desktop you're looking at now."""
    try:
        _com()
        view = AppView(hwnd=hwnd)
        if on:
            if not view.is_pinned():
                view.pin()
        else:
            if view.is_pinned():
                view.unpin()
            view.move(VirtualDesktop.current())
    except Exception:
        log.error("virtual desktop pin")


class DesktopWatcher:
    def __init__(self, on_switch, interval=0.75):
        self.on_switch = on_switch
        self.interval = interval
        threading.Thread(target=self._run, daemon=True, name="desktops").start()

    def _run(self):
        _com()
        last = None
        while True:
            try:
                now = VirtualDesktop.current().number
                if last is not None and now != last:
                    self.on_switch(now)
                last = now
            except Exception:
                log.error("desktop watcher")
                time.sleep(5)
            time.sleep(self.interval)
