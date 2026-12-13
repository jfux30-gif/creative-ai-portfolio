"""THOMAS settings. Change these freely, then restart THOMAS."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))

NAME = "THOMAS"
DEFAULT_TITLE = ""               # how THOMAS addresses you before you've told him ("" = "friend", then your name;
                                 #   say "call me sir / boss / <name>" any time to change it; he remembers)
APP_AUTHOR = "Justin"           # who made THOMAS (only used when someone asks who built him)
# Your name, friends, Discord names and speech words live in personal.json (see personal.py), not here.

# ---- Brain (Ollama) ----
OLLAMA_URL = "http://127.0.0.1:11434"
MODEL = "qwen3:8b"               # needs ~8 GB of graphics memory. Lighter/faster: "qwen3:4b" (setup picks for you)
TEMPERATURE = 0.3               # lower = more consistent tool use (0.6 made him erratic)
THINKING = "on_failure"          # "on_failure": Qwen reasons when something goes wrong or he dodges a request
                                 # "always": reasons before every answer (tested: 3-6x slower, not more accurate on 8B)
THINK_BUDGET = 900               # max tokens for reasoning + answer on a thinking turn
LOCATION_AUTO = True             # find the user's city automatically (Windows location, else the internet connection); a city he tells THOMAS always wins
INSTANT_COMMANDS = True          # frequent clear commands (pause, skip 3, volume up, what time...) done in code, no Qwen
QUICK_SORT = True                # clear one-step requests are sorted by the small embedding model (~0.05 s) instead of Qwen (~1 s)
PROACTIVE = True                 # he notices things on his own and speaks up, sparingly ('stop commenting' turns it off)
NOTICE_BUDGET_PER_HOUR = 4       # most non-urgent comments per hour
NOTICE_GAP_MINUTES = 8           # ...at least this far apart
AWAY_MINUTES = 10                # no keyboard/mouse this long = away (things are saved for 'welcome back')
GAME_NUDGE_HOURS = 2             # first 'you've been playing' comment after this many hours
LATE_NIGHT_NOTES = True          # one dry remark per night if you're up between 2 and 5 am
ACTIVITY_MEMORY = True           # remember what you do on the PC (apps, songs, games) for 'what was that song last night?'
ACTIVITY_DAYS = 7                # rolling: each day only the oldest day is deleted
ACTIVITY_EXCLUDE_APPS = []       # apps never to remember, e.g. ["Signal", "Banking"]
FOCUSED = True                   # two-step commands: a quick sort, then only that category's rules and tools
CHAT_MODE = True                 # normal conversation goes to plain Qwen (thinking on, no tools)
CHAT_BUDGET = 1600               # max tokens for reasoning + answer in chat mode
GAME_MODE = True                 # switch to a lighter brain while a game is running
GAME_MODEL = "qwen3:4b-instruct-2507-q4_K_M"   # lighter brain (~2.5 GB) that answers directly
GAME_MODE_ANNOUNCE = True        # say when game mode turns on/off
GAME_CHECK_SECONDS = 10          # how often to check for a running game
GPU_BUSY_MODE = True             # also use the lighter brain while something else keeps the GPU busy (60%+)
EXTRA_GAMES = []                 # add a game's .exe name here if it isn't detected, e.g. ["minecraft.exe"]
CONTEXT_TOKENS = 10240           # room for personality + knowledge + recent conversation (smaller = less GPU memory)
KEEP_ALIVE = "30m"               # the brain leaves the graphics card after 30 minutes without being used, freeing
                                 #   ~6 GB for games; it's pre-loaded again when you come back to the PC or say
                                 #   "Thomas". -1 = always keep it loaded (fastest, but holds the memory).

# ---- Voice (Kokoro) ----
VOICE = "bm_lewis"               # British male voices: bm_george, bm_lewis, bm_daniel, bm_fable
VOICE_SPEED = 0.94
REVERB = 0.05                    # 0 = dry, 0.25 = big room
KOKORO_MODEL = os.path.join(HERE, "models", "kokoro-v1.0.onnx")
KOKORO_VOICES = os.path.join(HERE, "models", "voices-v1.0.bin")

# ---- Ears (Whisper) ----
WHISPER_MODEL = "small.en"       # "base.en" is faster, "small.en" is more accurate
WHISPER_THREADS = max(2, min(8, (os.cpu_count() or 4) // 2))   # processor threads for Whisper (8 is the sweet spot;
                                 #   more is barely faster but much more work). Half the cores, capped at 8.
WHISPER_DEVICE = "cpu"           # the processor handles this; the graphics card stays free for the brain
WAKE_WORDS = ("thomas", "tomas", "tommas", "thomaz")
FOLLOWUP_SECONDS = 12            # after he speaks, you can reply without saying his name
QUESTION_FOLLOWUP_SECONDS = 20   # ...and longer when he has just asked you a question
BARGE_IN = True                  # talk over THOMAS to cut him off
BARGE_IN_FACTOR = 6.0            # how much louder than background you must be to interrupt
BARGE_IN_MIN = 0.03              # raise this if he keeps interrupting himself on speakers
MIC_ON_AT_START = True
END_OF_SPEECH_SILENCE = 0.6      # a pause this long ends a chunk of speech...
FINISHED_WAIT = 0.6              # ...then wait this long for more before answering a complete sentence
INSTANT_WAIT = 0.15              # ...or only this long when it's a clear instant command ('pause', 'move to the top right')
TRANSCRIBE_WHILE_TALKING = False # transcribe pieces mid-sentence (off: Whisper costs ~1.5 s per call however short, so it doesn't help)
MID_SENTENCE_PAUSE = 0.24         # how long a mid-sentence pause must be to start on what's been said
UNFINISHED_WAIT = 2.0            # ...or this long if it sounded unfinished ("just...", "and", "so")

# ---- Window ----
WINDOW_SIZE = (820, 760)
DOCKED_SIZE = 300
ALWAYS_ON_TOP = False
START_FULLSCREEN = True          # start full screen (F11 / double-click / "Thomas, go to the top right" = orb)
ORB_SPOT = "bottom_left"         # where the small orb sits: top_left, top, top_right, left, center, right,
                                 #   bottom_left, bottom, bottom_right
FOLLOW_DESKTOPS = True           # switch virtual desktops and the orb comes with you
ORB_SIZE = 300                   # orb size in pixels ("Thomas, get bigger / smaller")

# What to type into Discord's quick switcher (Ctrl+K) for each person/group, and words always spelled a
# certain way in your messages: both come from personal.json ("discord_names", "message_spellings").
import personal as _personal  # noqa: E402
DISCORD_NAMES = _personal.get("discord_names")
MESSAGE_SPELLINGS = _personal.get("message_spellings")

DISCORD_CALLS = True             # announce incoming Discord calls and let THOMAS answer them

# ---- Proactive & abilities ----
MORNING_BRIEFING = True          # weather + today's reminders + PC issues, once a day
BRIEFING_TIME = "8am"            # (or at the first start after this time)
HEALTH_WARNINGS = True           # speak up about low battery, a hot GPU, full memory or disk
WATCH_FOLDERS = ["Downloads"]    # announce new files here ("New in Downloads: ...")
FILE_INDEX = True                # index Documents/Desktop/Downloads so "find my..." works by meaning
FILE_FOLDERS = ["Documents", "Desktop", "Downloads"]
EMBED_MODEL = "nomic-embed-text" # small search-by-meaning model (runs on the CPU)

LOGGING = True                   # keep a local log of conversations in the logs folder
SEARCH_URL ="https://www.google.com/search?q={}"
MEMORY_FILE = os.path.join(HERE, "memory.json")
CONVERSATION_FILE = os.path.join(HERE, "conversation.json")   # recent turns, survives restarts
RECENT_TURNS = 10                # exchanges kept word-for-word; older ones get summarised

# ---- Gmail + Google Calendar (setup steps in README: "Email and calendar")
EMAIL_ALERTS = True              # say when a new email lands in the Primary inbox
EMAIL_ALERTS_IMPORTANT_ONLY = True   # only ones Gmail marks Important (about 4 a day instead of 13)
EVENT_HEADS_UP_MINUTES = 10      # heads-up this many minutes before a calendar event
EMAIL_CONTACTS = {}              # optional: {"mom": "her@address.com"} for people he hasn't emailed before

# ---- This PC: setup.ps1 writes machine.json from the graphics card it finds (which brain fits, how much room).
# Anything in it (MODEL, GAME_MODEL, CONTEXT_TOKENS, ...) overrides the values above. Delete it to go back.
import json as _json  # noqa: E402
_MACHINE = os.path.join(HERE, "machine.json")
if os.path.exists(_MACHINE):
    try:
        with open(_MACHINE, encoding="utf-8-sig") as _f:
            globals().update({_k: _v for _k, _v in _json.load(_f).items() if _k.isupper()})
    except Exception:
        pass


def brain_name(model=None):
    """'qwen3:8b' -> 'Qwen3 8B' (how THOMAS describes his own brain)."""
    m = (model or MODEL).split(":")
    size = m[1].split("-")[0].upper() if len(m) > 1 else ""
    return (m[0][:1].upper() + m[0][1:] + (" " + size if size else "")).replace("Qwen", "Qwen")
