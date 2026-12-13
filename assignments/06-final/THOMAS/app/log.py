"""Local logs (never leave this PC). One JSON line per event in logs/YYYY-MM-DD.jsonl,
plus logs/errors.log for crashes. Turn off with LOGGING = False in config.py."""
import datetime
import json
import os
import sys
import threading
import traceback

import config

DIR = os.path.join(config.HERE, "logs")
os.makedirs(DIR, exist_ok=True)
_lock = threading.Lock()
MAX_BYTES = 2_000_000             # safety cap per file (~2 MB) even within one day


def cleanup():
    """Keep only today's logs: older days are deleted at startup and at midnight."""
    today = str(datetime.date.today())
    for name in os.listdir(DIR):
        path = os.path.join(DIR, name)
        try:
            modified = datetime.date.fromtimestamp(os.path.getmtime(path))
            if (name.endswith(".jsonl") and not name.startswith(today)) or \
               (name == "errors.log" and str(modified) != today):
                if name.endswith(".jsonl"):
                    try:                                  # write the day's self-review before the log goes
                        import selfreview
                        selfreview.write_report(path)
                    except Exception:
                        pass
                os.remove(path)
        except OSError:
            pass


def _trim(path):
    """If a file passes the size cap, keep only its newest half."""
    try:
        if os.path.getsize(path) > MAX_BYTES:
            with open(path, "rb") as f:
                f.seek(-MAX_BYTES // 2, os.SEEK_END)
                tail = f.read().split(b"\n", 1)[-1]
            with open(path, "wb") as f:
                f.write(tail)
    except OSError:
        pass


cleanup()
_day = datetime.date.today()


def event(kind, **data):
    if not getattr(config, "LOGGING", True):
        return
    global _day
    rec = {"time": datetime.datetime.now().isoformat(timespec="seconds"), "event": kind, **data}
    path = os.path.join(DIR, f"{datetime.date.today()}.jsonl")
    with _lock:
        if datetime.date.today() != _day:      # THOMAS left running past midnight
            _day = datetime.date.today()
            cleanup()
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        _trim(path)


def error(where, exc=None):
    msg = traceback.format_exc() if exc is None else "".join(traceback.format_exception(exc))
    event("error", where=where, error=msg.strip().splitlines()[-1] if msg.strip() else str(exc))
    with _lock, open(os.path.join(DIR, "errors.log"), "a", encoding="utf-8") as f:
        f.write(f"\n=== {datetime.datetime.now():%Y-%m-%d %H:%M:%S}  {where}\n{msg}")


def capture_crashes():
    """Send uncaught errors (including from threads) to errors.log. With pythonw there is no console."""
    sys.excepthook = lambda t, e, tb: error("main thread", e)
    threading.excepthook = lambda args: error(f"thread {args.thread.name if args.thread else '?'}", args.exc_value)
    if sys.stderr is None or sys.executable.lower().endswith("pythonw.exe"):
        sys.stderr = open(os.path.join(DIR, "errors.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr
