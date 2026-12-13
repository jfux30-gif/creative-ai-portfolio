"""Send THOMAS a command from outside, as if you'd typed it into his box.

    pythonw main.py --ask "move to the top right"

Handy for desktop shortcuts, a Stream Deck button or a script. It only works on this PC, for programs
running as you: the running THOMAS listens on a local named pipe, and every sender must know the secret
key in command_key.bin (created on first run, inside the THOMAS folder).
"""
import os
import secrets
import threading

import config

ADDRESS = r"\\.\pipe\THOMAS_AI_commands"
KEY_FILE = os.path.join(config.HERE, "command_key.bin")


def _key():
    if not os.path.exists(KEY_FILE):
        with open(KEY_FILE, "wb") as f:
            f.write(secrets.token_bytes(32))
    with open(KEY_FILE, "rb") as f:
        return f.read()


def serve(on_command):
    """Run in the background inside THOMAS: each message received is handed to on_command(text)."""
    from multiprocessing.connection import Listener

    def loop():
        try:
            listener = Listener(ADDRESS, family="AF_PIPE", authkey=_key())
        except Exception:
            return
        while True:
            try:
                with listener.accept() as conn:
                    text = conn.recv()
                    if isinstance(text, str) and text.strip():
                        on_command(text.strip()[:500])
                        conn.send("ok")
            except Exception:
                continue          # a sender without the right key, or one that hung up: ignore it

    threading.Thread(target=loop, daemon=True).start()


def send(text, timeout=5):
    """From another process: hand `text` to the running THOMAS. True if he got it."""
    from multiprocessing.connection import Client
    try:
        with Client(ADDRESS, family="AF_PIPE", authkey=_key()) as conn:
            conn.send(text)
            return conn.poll(timeout) and conn.recv() == "ok"
    except Exception:
        return False
