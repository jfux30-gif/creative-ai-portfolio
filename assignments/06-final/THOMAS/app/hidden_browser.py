"""A hidden WebView2 window THOMAS uses to read web pages like a normal browser would (search engines block
plain scripted requests). It's never shown, and it's reused, so each search only costs a page load."""
import threading
import time

import webview


class HiddenBrowser:
    def __init__(self):
        self.win = None
        self.lock = threading.Lock()

    def eval(self, url, js, timeout=15):
        """Open `url`, then return the result of `js` once the page has content (or None)."""
        with self.lock:
            deadline = time.time() + timeout
            if self.win is None:
                self.win = webview.create_window("THOMAS research", url, hidden=True, width=1280, height=900)
                self.win.events.loaded.wait(timeout)
            else:
                try:
                    self.win.evaluate_js("window.__thomas_old = 1")     # marks the previous page
                except Exception:
                    pass
                self.win.load_url(url)
            check = f"(window.__thomas_old ? '' : ({js}))"
            while time.time() < deadline:
                time.sleep(0.6)
                try:
                    out = self.win.evaluate_js(check)
                except Exception:
                    continue
                if out and '"results":[]' not in str(out).replace(" ", ""):
                    return out
            return None
