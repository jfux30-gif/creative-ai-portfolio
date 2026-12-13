# THOMAS

A personal AI that runs entirely on your PC. It talks, listens, and controls your computer.

## Setup (one time)
Double-click **Install THOMAS.bat** (or run `powershell -ExecutionPolicy Bypass -File setup.ps1`). In the shared copy (built by `package.py`) all of this sits in an `app` folder, and **THOMAS.exe** next to it installs on first run and starts THOMAS after that.
This checks your graphics card and picks the brain that fits (saved in `machine.json`), installs Python 3.12 and Ollama (via winget), the Python packages, the voice, the brain model and Whisper, then puts a THOMAS shortcut on your desktop and starts him. Anything you already have is skipped.

## Using it
- Say **"Thomas, …"** ("Thomas, open Spotify", "Thomas, what's the weather?"). Saying just "Thomas" makes him answer "Yes?" and wait for you.
- For a few seconds after he answers something you **said**, you can reply without saying his name. (After a typed request he doesn't listen like that, unless he asked you a question, so room chatter isn't taken as your reply.)
- Or type in the box. The **MIC** button turns listening on and off.
- Launch him from the **THOMAS** icon on the desktop. He always opens full screen. Launching again just brings the running THOMAS to the front.
- **Moving him:** "Thomas, move to the top right" (or top left, top, left, right, center, bottom left, bottom, bottom right) shrinks him into a small round orb that floats above your other windows. "Go full screen" brings him back. You can also say "get smaller", "get bigger", "hide" or "come back".
- **Virtual desktops:** he hears you on every desktop. As the orb, he shows on every desktop too. If you switch desktops (Win+Ctrl+Left/Right) while he's full screen, he shrinks into the orb and comes with you. Say "go full screen" to bring him back big on the desktop you're on. Turn this off with `FOLLOW_DESKTOPS = False`.
- **Mouse and keys:** double-click the orb or press **F11** to switch between full screen and the orb. Hover over the orb to show its small full-screen and close buttons. The orb can be dragged.
- "Search for …" or "open youtube.com" docks the orb bottom-left and opens the amber web panel. Close the panel and he goes back to where he was.
- Closing apps, sleep, shutdown and restart always ask you to confirm first.
- **From a shortcut or script:** `.venv\Scripts\pythonw.exe main.py --ask "move to the top right"` sends the running THOMAS a command, as if you'd typed it. Good for desktop shortcuts or a Stream Deck button. It only works for programs running as you on this PC (they need the secret in `command_key.bin`; never share that file).
- **First start:** he asks "What should I call you?" Answer with your name and he saves it in `personal.json`.
- Tell him things ("remember that I play guitar", "call me boss", "I live in Chicago"). They're saved in `memory.json`.

## What he can do
Open and close apps, open folders, web search, open sites, weather, volume, play/pause/next/previous, system status, read the clipboard, lock/sleep/shutdown/restart, remember facts about you. Plus:

- **Reminders and schedules:** "remind me in 20 minutes to stretch", "every weekday at 9am tell me the weather", "in 10 minutes pause my music". These are saved in `schedule.json` and survive restarts.
- **Routines:** "when I say gaming time, open Steam, open Discord and play my playlist Chill Mix". After that, just say "gaming time".
- **Alerts:** "tell me when my GPU goes over 85 degrees", "let me know when Roblox Studio closes". He also warns you on his own about low battery, a hot GPU, or full memory or disk, and announces new files in Downloads.
- **Morning briefing:** once a day (from 8am, or the first start after that) you get the weather, today's reminders and anything wrong with the PC.
- **Diagnostics:** "why is my PC slow?" checks the CPU, the GPU (load, temperature, power, video memory), RAM, disk and the busiest programs.
- **Files:** "where's my resume?" searches by meaning across Documents, Desktop and Downloads. He can also read or summarise a document, open a file, write a note, add to a file, and "tidy my downloads" (he asks first).
- **Internet:** "research when ARC Raiders season 2 comes out" uses a hidden browser to read real search results. He can also give you news headlines and stock or crypto prices. When you're offline he says so, and everything local keeps working.
- **Background tasks:** "look into the best budget keyboards and write me a report in the background". He works on it while you do other things, saves the report in `THOMAS_AI\reports`, and tells you when it's done.
- **Memory:** "what do you remember about me?", "remember for this week that I'm at my mom's", "forget …", "open your memory file".
- **Self-checks:** after pausing, resuming or starting music he checks whether sound is really playing, and he fixes it (for example by pressing Play when Chrome blocks autoplay).
- **Light brain:** he uses it during games, and whenever something else keeps the GPU busy.

- **Email (Gmail):** "check my email", "read the second one", "did Sam email me?", "email Sam saying I'll be late", "reply to that saying sounds good", "draft an email to my teacher but don't send it". Every email is read back to you and is only sent when you say yes. He also tells you when a new email lands in your Primary inbox (`EMAIL_ALERTS`).
- **Calendar:** "what's on my calendar tomorrow?", "am I free Friday?", "put dentist on Friday at 3pm", "every Monday at 6pm gym", "cancel the dentist" (he asks first). He gives you a heads-up 10 minutes before each event (`EVENT_HEADS_UP_MINUTES`), and the daily briefing includes today's events and unread emails.

- **He notices things on his own (sparingly):** long game sessions ("Two hours of Terraria, sir"), game crashes (from Windows' crash log; after a second one he offers to check the graphics card), finished downloads, new uploads from YouTubers you follow ("tell me when Ken uploads"), your habits ("You usually have me play Chill Mix around now. Want me to?"), one dry remark if you're up between 2 and 5 am, plus the existing calendar heads-ups, new emails and PC health warnings. Everything goes through one judge (`proactive.py`):
  - **Urgent** things (overheating, low battery, an event in 10 minutes) are said right away, even mid-game, but held during Discord calls.
  - **Game-related** comments wait for calls to end.
  - **Everything else** waits until you're not gaming, on a call or watching something full screen, and stays within about 4 comments an hour, 8 minutes apart.
  - Anything that comes up while you're away (10 minutes without keyboard or mouse) or busy is saved for "Welcome back, sir. Meanwhile: ..." or "While you were playing Terraria: ...".
  - Say "yeah" to an offer and he does it.
  - **Voice controls:** "stop commenting" (reminders and urgent warnings still come through), "you can comment again", "less of that" (mutes the last kind of comment for good), "don't tell me about downloads", "you can tell me about downloads again", "what did I miss?".
  - **Settings:** `PROACTIVE`, `NOTICE_BUDGET_PER_HOUR`, `NOTICE_GAP_MINUTES`, `AWAY_MINUTES`, `GAME_NUDGE_HOURS`, `LATE_NIGHT_NOTES`.
- **Memory of your day (last 7 days):** "what was that song I played last night?", "how long did I game this week?", "what was I doing Tuesday afternoon?", "what did I watch yesterday?".
  - **How it records:** every 30 seconds he notes the app in front, and every minute what's playing (from Windows' media controls, which covers YouTube, YouTube Music and Spotify). He also logs game sessions and when you're away. Only changes are written, to `activity\YYYY-MM-DD.jsonl`, a few hundred KB a day. That's under 1% of one processor thread, and it never uses the graphics card or Qwen.
  - **Rolling window:** each day only the oldest day is deleted, so he always remembers the last 7 days (`ACTIVITY_DAYS`).
  - **Privacy:** no screenshots or keystrokes, and nothing leaves the PC. Windows that look private (passwords, banking, incognito, password managers) are noted by app name only. Apps listed in `ACTIVITY_EXCLUDE_APPS` are never recorded. His answers aren't copied into the logs.
  - **Voice controls:** "stop remembering what I do" / "you can remember again"; "forget today" / "forget my activity" (asks first).
- **Screen reading:** "what's this?", "explain this error", "summarise this page", "what does this say", "translate this", "what should I reply to this". He reads the window you're looking at (the one behind him, even while he's full screen): first the app's own text through Windows accessibility (exact, about 0.2 s, works for Notepad, Chrome, Discord, Word...), otherwise Windows' built-in OCR on a cleaned-up capture. Then Qwen answers your question about it. Everything stays on the PC: the capture is deleted straight away, and the text isn't written to the logs. "Read the Discord window" picks a specific window.
- **Location and time (automatic):** THOMAS uses the PC's own clock and time zone, and finds the city himself: first from Windows location (Settings, Privacy and security, Location must be on), otherwise from the internet connection's approximate city. It refreshes every few hours, so a travelling laptop stays right. Telling him "I live in Boston" overrides it; "use my real location" goes back to automatic. Turn off with `LOCATION_AUTO = False`.
- **Chat mode (automatic):** normal conversation ("tell me a story", "what do you think about…", "how's it going") goes to plain Qwen with thinking on and no tools, so he talks like the Qwen you chat with in Ollama. Commands still use the fast tool path. Turn off with `CHAT_MODE = False`. Say "thinking mode" to make him reason before every answer, and "normal mode" to go back.
- **More control:** "keep my PC awake" (and "you can let it sleep"), "switch desktop", "bring up the YouTube Music screen", "is anything playing?", "play it through my speakers / headphones", "click Leave", "skip 5 songs", "skip to the middle of this video", "add this song to my lounge playlist", "join the server Sam sent" (asks first), "open up the study group" (any Discord chat he's opened before), "take me to the video game dev server" (Discord servers), "full screen the video" / "exit full screen" / "turn on captions" / "play it at 1.5x" (the YouTube player; "go full screen" on its own still means THOMAS).
- **He checks himself:** before saying an action is done, a quick second look compares what you asked, what he actually did and what he's about to say. A skipped step gets done, and a false "done" gets corrected.
- **He learns from corrections:** when you correct him ("no, I meant within this video"), he writes a one-line lesson and follows it from then on. "What have you learned?" lists them; "forget lesson 2" removes one. They're saved in `lessons.json`.
- **Self-review:** before each day's log is deleted, he writes `THOMAS_AI\reports\self-review_<date>.md` (crashes, failed actions, your corrections, things he couldn't do, slow replies). Things he couldn't do also go on `reports\wishlist.md`. "What went wrong today?" runs it on demand. Hand those files over when something needs fixing.
- **Tests:** `.venv\Scripts\python.exe tests\run_tests.py` replays real requests through his brain with stand-ins for every tool (nothing on the PC is touched) and checks he picks the right action. Add a case whenever something goes wrong.

### Email and calendar: one-time setup (about 5 minutes)
**The easy way:** say **"Thomas, help me set up my email."** He opens each Google page in turn and tells you what to click (say "next" after each step, "go back" or "say that again" if you need to). When you download the key file at the end, he spots it in your Downloads folder, installs it and opens the sign-in by himself. It's free and uses your own Google account; nothing goes to anyone else.

**By hand,** if you prefer:
Google only lets an app read your mail after you create a free "OAuth client" for it in your own Google account. Nothing is shared with anyone: the sign-in is saved only on this PC, in `google_token.json`.
1. Go to https://console.cloud.google.com, sign in with the Gmail account you want THOMAS to use, and create a project called **THOMAS**.
2. Open **APIs & Services → Library**. Search for and **Enable** the **Gmail API**, then the **Google Calendar API**.
3. Open **Google Auth Platform** (or **OAuth consent screen**) → **Get started**. Use app name **THOMAS**, your email as the support and contact email, and audience **External**.
4. Under **Audience**, add the Gmail THOMAS should read under **Test users**. The app stays in "Testing" (publishing needs a website and privacy policy), so Google asks you to sign in again about once a week. THOMAS tells you when it expires; just say "connect Google" again.
5. Under **Clients** → **Create client**, pick application type **Desktop app**, name it THOMAS, and click **Create**. Then **Download JSON**.
6. Rename the downloaded file to `google_credentials.json` and put it in the THOMAS folder (next to `main.py`). (With the guided setup THOMAS does this for you.)
7. Say **"Thomas, connect Google"**. Your browser opens. Pick your account. When Google says it hasn't verified the app (it's your own app), click **Advanced → Go to THOMAS**, tick the boxes and **Continue**. THOMAS says when he's connected.

To disconnect, delete `google_token.json` (and optionally remove THOMAS at https://myaccount.google.com/permissions).

**Speed lanes:** the most common clear commands are done instantly in code with no Qwen (`instant.py`): pause/resume, skip, "skip 3 songs", previous, volume up/down/to 40, what time/day is it, full screen / exit full screen the video, captions, skip to the middle, forward/back N seconds, what song is this, keep the PC awake, switch desktop, open an installed app or a known website. Moving THOMAS was already instant. For these he also answers after a shorter pause (0.15 s instead of 0.6 s). Anything slightly unusual goes to Qwen. Clear one-step requests are sorted by the small embedding model in about 0.05 s instead of the 1-second Qwen sort (`QUICK_SORT`). Switches: `INSTANT_COMMANDS`, `QUICK_SORT`, `INSTANT_WAIT`, `WHISPER_THREADS`.

**Light on the PC:** the orb draws at 60 fps only while he's listening, thinking or speaking, at 30 fps when idle, and not at all when nobody can see it (minimised, on another desktop, or covered by another window). Background checks only run when they matter: the per-program GPU reading only when the card is busy, the crash log only around games, what's playing only when something makes sound. Whisper uses 8 processor threads (`WHISPER_THREADS`): 16 is only about 0.25 s faster but about 50% more work for every phrase the mic hears. Idle, with other windows in front, THOMAS uses about 5% of one processor thread.

**Game mode buttons:** **GAME** switches the light brain on/off by hand (lit = on). **AUTO** lets him switch by himself when a game is running or the graphics card is busy (dimmed = off; remembered across restarts). A manual choice holds until a game starts or closes, then auto takes over again. By voice: "game mode on/off", "turn off auto game mode".

**How he thinks (two steps):** every command first goes through a quick sorter (`focus.py`, about 1 second). It fixes misheard words ("Clafreale" becomes Clash Royale), splits "pause the music and open YouTube" into steps, and gives each step a category (music, video, discord, email, calendar, reminders, files, web, pc, thomas, chat). Then Qwen answers with a short core personality plus only that category's rules and tools: about 3,000 characters instead of 26,000. Conversation goes to chat mode. If sorting fails, the older all-in-one path takes over. Turn it off with `FOCUSED = False`.

To add a new ability, write one `@tool` function in `tools.py`, `abilities.py` or `more_abilities.py`. Then add its name to the right category's `tools` list in `focus.py` (and a rule line if it needs one), and to a group in `tool_router.py` for the fallback path. Add a test case to `tests\run_tests.py`.

## Files
| File | What it is |
|---|---|
| `config.py` | Settings: model, voice, wake words, window size |
| `personal.json` | Who you are: your name, other names you go by, friends, Discord names, words the speech recogniser should know. Stays on your PC; never share it or ship it with the app (see `personal.py` for every key) |
| `brain.py` | Personality, live awareness, tool use, confirmations |
| `tools.py` | Every action he can take |
| `voice.py` | Kokoro voice + room effect, Whisper listening + wake word |
| `ui/index.html` | The orb |
| `main.py` | Ties it together and opens the window |

## Tweaks
- Your name, friends and Discord contacts: edit `personal.json` (THOMAS creates it the first time you tell him your name). Nothing personal lives in the code, so the same THOMAS folder works for anyone.
- Different voice: `VOICE` in `config.py` (`bm_george`, `bm_lewis`, `bm_daniel`, `bm_fable`).
- Faster replies: `MODEL = "qwen3:4b"` (then `ollama pull qwen3:4b`).
- Default orb spot and size: `ORB_SPOT` and `ORB_SIZE`. To start as the orb instead of full screen, set `START_FULLSCREEN = False`.
- The animation runs at up to 60 FPS, and drops to 30 FPS in game mode. The current rate shows under the status line.
