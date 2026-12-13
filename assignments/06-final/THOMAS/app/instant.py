"""Instant commands: the frequent, unambiguous requests handled in code, with no Qwen at all (under half a second).

Only exact, clear phrasings are caught here ("pause", "skip 3 songs", "volume up", "what time is it", "full screen
the video", "keep my PC awake", "next desktop", "open Steam"...). Anything even slightly unusual returns None and
goes to Qwen as before, so a wrong instant answer can't happen. The listener also uses match() to answer these
after a shorter pause (see voice.py)."""
import datetime as dt
import difflib
import re

import tools

# polite wrapping around a command: "hey thomas, could you please ... for me real quick"
_PRE = re.compile(r"^\W*(?:(?:hey|yo|ok|okay|alright|um|uh)\W+)*(?:thomas\W+)?(?:(?:can|could|would|will) you\s+|"
                  r"(?:please|just|go ahead and|real quick)\s+)*", re.I)
_POST = re.compile(r"(?:\W+(?:please|for me|thomas|real quick|right now|now|thanks|thank you|bro|sir))*\W*$", re.I)

NUM = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
       "ten": 10, "a couple": 2, "a couple of": 2, "a few": 3, "couple": 2, "few": 3}
_N = r"(\d+|a couple(?: of)?|a few|couple|few|one|two|three|four|five|six|seven|eight|nine|ten)"


def _num(s, default=1):
    s = (s or "").strip().lower()
    return int(s) if s.isdigit() else NUM.get(s, default)


def clean(text):
    t = _PRE.sub("", text.strip())
    return _POST.sub("", t).strip().lower()


def _media(action, count=1):
    args = {"action": action} if count == 1 else {"action": action, "count": count}
    return "media_control", args


# (pattern on the cleaned text, function(match) -> (tool, args), reply(result, match) -> text or None)
RULES = [
    (r"pause(?: (?:the|my|this))?(?: (?:music|song|track|video|it|playback|that))?|"
     r"stop (?:the |my |this )?(?:music|song|track|video|playback)",
     lambda m: _media("pause"),
     lambda r, m: say("already_paused") if r.get("status") == "already_paused" else say("pause")),
    (r"(resume|unpause|continue|keep playing|play)(?: (?:the|my))?(?: (?:music|song|track|video|it|playback))?",
     lambda m: _media("resume"),
     lambda r, m: say("already_playing") if r.get("status") == "already_playing" else say("resume")),
    (r"(?:skip|next)(?: (?:the |this )?(?:song|track|video|one))?|(?:play )?(?:the )?next (?:song|track|video)",
     lambda m: _media("next"), lambda r, m: say("next")),
    (rf"skip {_N} (?:songs?|tracks?|videos?)", lambda m: _media("next", _num(m.group(1))),
     lambda r, m: say("skip_n", n=_num(m.group(1)))),
    (r"(?:previous|last|go back(?: to the| a)?)(?: song| track| video)|(?:play )?(?:the )?previous(?: song| track| video)?",
     lambda m: _media("previous"), lambda r, m: say("previous")),
    (r"(?:turn (?:it|the volume|the music|the sound) up|volume up|louder|raise the volume|turn up the volume)",
     lambda m: ("_volume_step", {"up": True}), lambda r, m: say("louder")),
    (r"(?:turn (?:it|the volume|the music|the sound) down|volume down|quieter|lower the volume|turn down the volume)",
     lambda m: ("_volume_step", {"up": False}), lambda r, m: say("quieter")),
    (r"(?:set |put |turn )?(?:the )?volume (?:to |at )?(\d{1,3})(?: ?%| percent)?",
     lambda m: ("set_volume", {"level": int(m.group(1))}), lambda r, m: say("volume", v=r.get("volume", m.group(1)))),
    (r"what(?:'s| is) the time|what time is it|time check",
     lambda m: ("_time", {}), None),
    (r"what(?:'s| is) (?:the )?(?:date|today'?s date)(?: today)?|what day is (?:it|today)|what(?:'s| is) today",
     lambda m: ("_date", {}), None),
    (r"(?:make )?(?:the |this )?video full ?screen|full ?screen (?:the |this )?video|(?:go )?full ?screen on (?:the |this )?video",
     lambda m: ("video_control", {"action": "fullscreen"}), lambda r, m: say("fullscreen")),
    (r"(?:exit|leave|get out of|close) full ?screen|(?:make (?:the |this )?video )?(?:normal size|small again)",
     lambda m: ("video_control", {"action": "exit_fullscreen"}), lambda r, m: say("exit_fullscreen")),
    (r"(?:turn (?:on|off) |toggle |show |hide )?(?:the )?(?:captions|subtitles|closed captions)(?: on| off)?",
     lambda m: ("video_control", {"action": "captions"}), lambda r, m: say("captions")),
    (r"theat(?:er|re) mode", lambda m: ("video_control", {"action": "theater"}), lambda r, m: say("theater")),
    (r"skip to the middle(?: of (?:the|this) (?:video|song|track))?|go to the middle(?: of (?:the|this) (?:video|song|track))?",
     lambda m: ("seek_video", {"position": "middle"}), lambda r, m: say("middle")),
    (r"(?:restart|start over)(?: (?:the|this) (?:song|video|track))?|start (?:the |this )?(?:song|video|track) over|"
     r"(?:play|start) (?:it|this) from the (?:start|beginning)",
     lambda m: ("seek_video", {"position": "start"}), lambda r, m: say("restart")),
    (rf"(?:skip|go|jump|fast forward)(?: ahead| forward)? {_N} (seconds?|minutes?)",
     lambda m: ("seek_video", {"position": f"forward {_num(m.group(1))} {m.group(2)}"}),
     lambda r, m: say("forward")),
    (rf"(?:go|skip|jump|rewind)(?: back)? {_N} (seconds?|minutes?)(?: back)?|rewind {_N} (seconds?|minutes?)",
     lambda m: ("seek_video", {"position": f"back {_num(m.group(1) or m.group(3))} {m.group(2) or m.group(4)}"}),
     lambda r, m: say("back")),
    (r"what song is (?:this|playing)|what(?:'s| is) playing(?: right now)?|is anything playing",
     lambda m: ("media_status", {}), None),
    (r"keep (?:my |the )?(?:pc|computer|laptop) (?:awake|on)|don'?t let (?:my |the )?(?:pc|computer|laptop) "
     r"(?:go to )?sleep",
     lambda m: ("keep_awake", {"on": True}), lambda r, m: say("awake_on")),
    (r"(?:you can )?let (?:my |the )?(?:pc|computer|laptop) sleep(?: again)?|stop keeping (?:my |the )?(?:pc|computer|laptop) awake",
     lambda m: ("keep_awake", {"on": False}), lambda r, m: say("awake_off")),
    (r"(?:switch|go|move) to desktop (\d)|desktop (\d)",
     lambda m: ("switch_desktop", {"to": m.group(1) or m.group(2)}),
     lambda r, m: say("desktop", n=r.get("now_on_desktop", ""))),
    (r"(?:switch to (?:the )?)?next desktop|(?:switch|go) to the (?:next|other) desktop|switch desktops?",
     lambda m: ("switch_desktop", {"to": "next"}), lambda r, m: say("desktop", n=r.get("now_on_desktop", ""))),
    (r"(?:switch to (?:the )?)?previous desktop|(?:switch|go) (?:back )?to the previous desktop",
     lambda m: ("switch_desktop", {"to": "previous"}), lambda r, m: say("desktop", n=r.get("now_on_desktop", ""))),
    (r"(?:open|launch|start|pull up|bring up) (?:up )?(?:the )?([a-z0-9][\w .+'-]{1,30}?)(?: app)?",
     lambda m: _open(m.group(1)), lambda r, m: say("open", app=_app_name(r, m))),
]
_COMPILED = [(re.compile(rf"^(?:{p})$", re.I), f, reply) for p, f, reply in RULES]


# ------------------------------------------------------------------ what he says
# Several short, dry lines per action, picked at random (never the same one twice in a row), so the instant path
# still sounds like THOMAS rather than a recording. {t} is how he addresses the user ("sir").
LINES = {
    "pause": ["Paused, {t}.", "Holding it right there for you.", "Paused. Ready when you are, {t}.", "On hold, {t}."],
    "already_paused": ["It's already paused for you, {t}.", "Already paused, {t}."],
    "resume": ["Back on, {t}.", "And we're back. Excellent choice, {t}.", "Resuming for you.", "Playing again, {t}."],
    "already_playing": ["It's already playing, {t}.", "Still going strong, {t}."],
    "next": ["Next one coming right up.", "Skipped, {t}.", "Onward, {t}.", "Moving on. You know what you like."],
    "skip_n": ["Skipped {n}, {t}.", "{n} down. Only the best for you, {t}.", "Jumped ahead {n} for you."],
    "previous": ["Back one, {t}.", "Going back for you.", "One more time, coming up."],
    "louder": ["Louder, {t}.", "Turned up for you.", "Louder it is. Enjoy, {t}."],
    "quieter": ["Quieter, {t}.", "Turned down for you.", "Bringing it down a touch, {t}."],
    "volume": ["Volume at {v}, {t}.", "{v} percent, as you like it.", "Set to {v} for you."],
    "time": ["It's {time}, {t}.", "{time}, {t}.", "It's {time}."],
    "date": ["It's {date}, {t}.", "Today is {date}."],
    "fullscreen": ["Full screen, {t}. Enjoy.", "Going big for you.", "Full screen. Best seat in the house, {t}."],
    "exit_fullscreen": ["Out of full screen, {t}.", "Back to normal size for you."],
    "captions": ["Captions switched for you.", "Subtitles toggled, {t}."],
    "theater": ["Theater mode, {t}.", "Theater mode. Enjoy the show."],
    "middle": ["Jumped to the middle for you.", "Halfway in, {t}."],
    "restart": ["From the top, {t}.", "Starting it over for you."],
    "forward": ["Skipped ahead for you.", "Forward a bit, {t}."],
    "back": ["Back a bit, {t}.", "Rewound for you."],
    "awake_on": ["I'll keep it awake for you, {t}.", "It stays awake. I've got you, {t}."],
    "awake_off": ["It can sleep again, {t}.", "Normal sleep restored for you."],
    "desktop": ["Desktop {n}, {t}.", "Over to desktop {n} for you."],
    "open": ["{app} is up for you, {t}.", "Opening {app}.", "{app}, right away.", "{app} is ready, {t}."],
}
_last = {}
_title = {"t": "sir"}


def say(key, **kw):
    import random
    options = LINES.get(key) or ["Done."]
    pick = random.choice([o for o in options if o != _last.get(key)] or options)
    _last[key] = pick
    line = pick.format(t=_title["t"], **{k: v for k, v in kw.items()})
    return re.sub(r"\s+([.,])", r"\1", line).strip()


def _app_name(r, m):
    name = r.get("app") or (r.get("url") or "").replace("https://", "").replace("www.", "").split("/")[0] \
        or m.group(1)
    name = re.sub(r"\.(com|org|net|tv|gg)$", "", name)
    proper = {"youtube": "YouTube", "youtube music": "YouTube Music", "music.youtube": "YouTube Music",
              "github": "GitHub", "tiktok": "TikTok", "chatgpt": "ChatGPT", "x": "X", "netflix": "Netflix",
              "mail.google": "Gmail", "gmail": "Gmail", "calendar.google": "Google Calendar"}
    return proper.get(name.lower()) or (name if any(c.isupper() for c in name) else name.title())


def _open(name):
    """Only apps that are clearly installed (or a known website); anything else -> None (Qwen decides)."""
    n = name.strip().lower()
    if n in ("it", "that", "this", "them", "him", "her", "up", "the chat", "the video", "the song", "my email",
             "my calendar", "the door", "the lights"):
        return None
    if n in tools.BUILTIN_APPS:
        return "open_app", {"name": n}
    try:
        apps = tools._get_start_apps()
    except Exception:
        apps = {}
    if n in apps or difflib.get_close_matches(n, list(apps), n=1, cutoff=0.9):
        return "open_app", {"name": n}
    whole_word = [a for a in apps if re.search(rf"\b{re.escape(n)}\b", a)]
    if len(whole_word) == 1:                       # "chrome" -> the one app called "Google Chrome"
        return "open_app", {"name": whole_word[0]}
    try:                                           # not installed, but a website ("open youtube")
        import more_abilities
        if n in more_abilities.SITES:
            return "open_website", {"site": n}
    except Exception:
        pass
    return None


def match(text):
    """(tool, args, reply_fn, match) if this is an instant command, else None. Doesn't run anything."""
    t = clean(text)
    if not t or len(t) > 60:
        return None
    if " and " in t or " then " in t:
        return None                           # several steps: Qwen splits those
    for rx, fn, reply in _COMPILED:
        m = rx.match(t)
        if m:
            got = fn(m)
            if got:
                return got[0], got[1], reply, m
    return None


def _volume_step(up):
    tools._key(0xAF if up else 0xAE, 5)          # 5 presses = 10%
    return {"status": "ok"}


def run(text, title="sir", on_action=None, in_call=False):
    """Do it and return (reply, trace_entry), or None to let Qwen handle it."""
    hit = match(text)
    if not hit:
        return None
    tool, args, reply_fn, m = hit
    if tool == "media_control" and args.get("action") in ("mute",) and in_call:
        return None
    _title["t"] = title or "sir"
    now = dt.datetime.now()
    if tool == "_time":
        return say("time", time=now.strftime('%I:%M %p').lstrip('0')), None
    if tool == "_date":
        return say("date", date=f"{now:%A, %B} {now.day}"), None
    if on_action:
        on_action(tool)
    if tool == "_volume_step":
        result = _volume_step(**args)
    else:
        result = tools.run(tool, args)
    entry = {"tool": tool, "args": args, "result": result, "instant": True}
    if not isinstance(result, dict) or result.get("error") or str(result.get("status", "")).lower() in (
            "error", "failed", "not_found", "needs_yes", "refused"):
        return None, entry                     # didn't work: Qwen gets it, and can explain or try another way
    if tool == "media_status":
        title_now = result.get("youtube_music_tab") or result.get("youtube_tab")
        if result.get("sound_playing") is False:
            return "Nothing's playing right now.", entry
        if title_now and title_now.lower() not in ("youtube music", "youtube"):
            return f"That's {title_now}.", entry
        return "Something's playing, but I can't see the title.", entry
    return (reply_fn(result, m) if reply_fn else "Done."), entry
