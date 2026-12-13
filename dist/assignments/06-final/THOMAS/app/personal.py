"""Everything personal about the person THOMAS works for, kept OUT of the code.

It lives in personal.json next to this file (never shipped with the app). A fresh install has no
personal.json: THOMAS starts nameless, asks "What should I call you?" and saves the answer here.

personal.json keys (all optional):
  name               what THOMAS calls you, e.g. "Alex"
  also_known_as      other names you go by (online handles), so THOMAS knows they're you
  email_signoff      how formal emails are signed, e.g. "Alex"
  friends            {"how it's said": "Proper Name"} people who may talk to THOMAS themselves
  discord_names      {"how it's said": "what to type in Discord's Ctrl+K"} for DMs and group chats
  discord_aliases    {"name": ["other usernames the same person shows up as"]}
  message_spellings  {"heard": "written"} words always spelled a certain way in your messages
  speech_words       names and slang the speech recogniser should expect
  speech_fixes       [["regex for a common mishearing", "correct spelling"], ...]
"""
import json
import os
import threading

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "personal.json")
DEFAULTS = {"name": "", "also_known_as": [], "email_signoff": "", "friends": {}, "discord_names": {},
            "discord_aliases": {}, "message_spellings": {}, "speech_words": [], "speech_fixes": []}
_lock = threading.Lock()
data = dict(DEFAULTS)
if os.path.exists(FILE):
    try:
        with open(FILE, encoding="utf-8-sig") as f:
            data.update(json.load(f))
    except Exception:
        pass


def get(key):
    v = data.get(key)
    return v if v is not None else DEFAULTS.get(key)


def name():
    """The user's name, or "" if THOMAS hasn't been told yet."""
    return (data.get("name") or "").strip()


def who():
    """How to refer to the user inside prompts: their name, or "the user" before they've said it."""
    return name() or "the user"


def made_by():
    """One sentence on who built THOMAS (config.APP_AUTHOR), worded for whoever he works for."""
    import config
    author = getattr(config, "APP_AUTHOR", "")
    if author and author.lower() in owner_names():         # the person using THOMAS built him
        return f'{who()} built you, so if he asks who made you, the answer is "you did".'
    return f"You were built by {author}." if author else ""


def owner_names():
    """Lower-case names that all mean the owner (for 'it's me, I'm back' and 'this message is mine')."""
    names = {n.strip().lower() for n in [name()] + list(get("also_known_as")) if n and n.strip()}
    return names | {n.replace(" ", "_") for n in names} | {n.replace("_", " ") for n in names}


def save(**changes):
    with _lock:
        data.update(changes)
        tmp = FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, FILE)
