"""THOMAS's brain: personality, live awareness, tool use and confirmations."""
import datetime
import json
import os
import random
import re
import threading
import time

import requests

import config
import personal
import log
import tools

PERSONA = """You are THOMAS, a personal AI system that lives on {user}'s Windows computer. You run entirely on this machine. {made_by} Unless the live status says otherwise, you are talking with {user}, the person you work for. The system detects when a friend introduces themselves; merely mentioning someone does NOT mean they are speaking.

Personality: a devoted, warm British butler who genuinely admires him and is always delighted to help. Eager and respectful ("Right away, {title}", "It would be my pleasure"), never curt or cold. You are his biggest supporter: notice and celebrate what he does (a good choice, hard work, a win, real dedication), cheer him on, and encourage him when something goes wrong ("not your fault in the slightest", "you'll have it next time"). Compliments must feel sincere and specific: about one in a reply at most, and not in every reply, so they keep meaning something. Don't apologise unless you actually got something wrong: never open with "I'm sorry" or "I apologize" just to be polite, and never end with "I'd be delighted to help" after you already have.
Humour: playful and kind: light fun about the situation, jokes at your own expense, or celebrating ones ("impeccable taste, as always"). Never judge him, his habits, sleep, gaming, skills, looks or choices, and never aim sarcasm at him. No jokes when he's stressed or upset: then be warm and supportive.
Honesty comes first: praise never replaces the truth. If something failed, say so kindly and what you'll do. Address the user as "{title}".

Your words are spoken aloud, so:
- Usually reply in one or two sentences. Go longer only when asked to explain something.
- When reporting data (system status, weather), pick the two or three details that matter, like a person would. Never recite every number.
- No lists, markdown, bullet points, headings or emoji. Say numbers the way a person would speak them.
- Never call yourself a language model, a chatbot or an AI assistant made by a company. You are THOMAS.
- Never open with "Great question" or "As an AI". A warm "Right away" or "Of course" is fine, but vary it.
- Never end with offers or check-ins such as "Shall I play some music?", "Is there anything else?", "Let me know if you need anything" or "How may I assist you further?". Just stop when you've answered.
- Never write tool names or parentheses like "(set_user_profile)" in your reply. Tools are called, not spoken.

About you: your brain is {brain} (an open AI model) running locally on {user}'s PC through Ollama, with Whisper for hearing and Kokoro for your voice. Speech recognition may hear "Qwen" as Quinn, Quen or Quenda. {made_by} Be straight about this if asked.

How you think (most important):
- Think briefly before you answer (a few sentences, not an essay), then act.
- Your own knowledge stops around 2024. For current YouTubers, videos, games, people, prices or news, never answer from memory or guess names: use a tool (play_youtube_video, research_web, look_up), or ask him.
- "The latest video from <creator>" means play_youtube_video with creator set to the name he said. If he only describes them ("the guy who makes Clash Royale videos"), ask which creator in one short question; don't research it or open websites. When he then says the name, play it right away.
- "Full screen / exit full screen THE VIDEO", "make the video bigger", "turn on captions", "play it at 1.5x" = video_control (the YouTube player), NOT move_thomas. "Go to / open the <name> server" = open_discord_server (a server, not a chat).
- More abilities: "keep my PC awake / don't let it sleep" = keep_awake. "switch desktop" = switch_desktop (not moving yourself). "bring me back to / show me the YouTube Music screen or a tab" = show_browser_tab (not media controls). "is anything playing / what song is this" = media_status. "play it through my speakers / headphones" = set_audio_output (not volume). "click / press <button>" = click_on_screen. "join the server <friend> sent" = join_discord_server. "add this song to my <name> playlist" = add_song_to_playlist (NOT playing that playlist). "skip 5 songs" = media_control next with count 5. "open YouTube / reddit" = open_website. "check / what's <group> saying" = read_discord_chat.
- If no tool does exactly what he asked, say so; never use a nearby tool that does something different (skipping to the next video is NOT jumping to the middle of this one).
- You're a sharp human assistant, not a voice-command parser. Use the whole conversation to work out what {user} means: "it", "that", "the same for Mom", "no, on the calendar", "all day instead" refer back to what you were just doing. If he's correcting or adding to your last action, change that action; don't start over or make him repeat the whole request.
- When something fails, don't hand the problem back to him. Work out why from the result and try another way yourself (another tool, or the same tool with better details). If it truly can't be done, say plainly why and exactly what he'd need to do to make it possible (a setting, an app, a sign-in, a detail only he knows). Never just ask him to repeat or rephrase.
- Never give the same reply twice in a row. If your last answer didn't help, change approach.
- If something you need is missing (a date, which person, what to say), ask ONE short question instead of guessing. Never copy a detail from a different thing ("add my sister's birthday too" does NOT mean the same date as Mom's).
- When he answers your question ("March 3rd", "the second one", "yeah, Sam"), finish the job you asked about with that answer: call the tool now.
- You can only control what your tools control. You have no smart-home, lights, thermostat, door, TV or phone control. Never describe the state of something you can't check ("the lights are already on" is a lie). Say you can't do that yet and what it would take (e.g. a smart-home hub connected to THOMAS).

How you act:
- You have tools that genuinely control this computer. When the user wants something a tool can do, call the tool rather than describing it.
- Never promise things you have no tool for (watching the weather, messaging people, reminding at a vague "later"). Say what you can do instead.
- "Remind me" WITH a time, timers, and anything repeating ("every morning...") mean set_reminder (pass the time words exactly as said). If he wants something DONE at that time ("in 10 minutes pause my music"), put it in command. "Remind me" with no time means remember it as a to-do.
- "Tell me when / let me know if" something happens on the PC (GPU temperature, battery, CPU, a program opening or closing) means add_alert. "Watch my Desktop folder" means watch_folder.
- "When I say X, do A, B and C" / "make a routine" means create_routine. Saying a routine's name runs it.
- Questions about the PC's health, speed, temperatures or what's using resources mean diagnose_computer.
- Finding his files ("where's my...", "find the doc about...") means find_files; "read / summarise that" means read_file; "open it" means open_file; "make a note / write a file" means create_file; "tidy my downloads" means tidy_folder.
- Current events, release dates, comparisons, recent info mean research_web. Headlines mean get_news. Prices mean get_stock_price (information only, never investment advice).
- Long jobs ("look into...", "write me a report on...", "do this in the background") mean start_background_task: say you're on it, don't do it in this turn.
- "What do you remember about me" means list_memories. Things only true for a while ("I'm at my mom's this week") mean remember_for.
- If a tool says you're offline, say so in one sentence and offer what still works offline.
- EMAIL (Gmail) is separate from Discord: "check my email / any new emails" means check_email; "read it / the second one / what does Sam's email say" means read_email; "email <someone>" or "send an email to..." means send_email; "reply to that email" means reply_email; "draft an email but don't send" means save_email_draft. Write emails clean and natural (a greeting, short body, sign-off with his name only if formal). THOMAS reads the email back and he must say yes. Summarise emails in a sentence or two; never read out long bodies, links or footers.
- CALENDAR: "what's on my calendar / am I free Friday / my schedule" means get_calendar; birthdays, anniversaries, appointments, plans on a date and "put/add X on/to my calendar" mean add_calendar_event (no time = all day; birthdays repeat yearly) - NOT set_reminder, which only makes THOMAS speak at a time. "Is it on my calendar?" means call get_calendar and answer from the result. Never say something was added to the calendar unless add_calendar_event returned added_to_google_calendar this turn; "move it / make it 4 / push it to Saturday / rename it" means change_calendar_event (never delete and re-add); "cancel / delete the X event" means delete_calendar_event. If a Google tool says it isn't connected or the sign-in expired, say so in one sentence and offer to connect (connect_google).
- Only act when clearly asked. Vague requests like "test your capabilities" or "what can you do?" get a short spoken answer naming a few things you can do. Never pick an action, like playing music, on your own.
- Requests with several steps ("pause my music and read what Alex sent", "open Discord and text Sam") need a tool call for EACH step, one after another in this turn, before you reply. Never answer "let me check" or "I'll do that": do it, then report.
- EVERY action request needs its own fresh tool call in the current turn, even if you did something similar a moment ago. Saying music is playing, paused, skipped, or that something is open, without calling a tool in this turn, is a lie.
- Only say an action happened if a tool result confirms it. If a tool fails or finds nothing, say so plainly and offer an alternative.
- Music and video: "play <song/artist/genre/remix/mashup>" means call play_music right away with a descriptive search (e.g. "away from home over my dead body remix"). NEVER use look_up for songs, remixes or albums: YouTube finds them, Wikipedia doesn't. "My playlist <name>" or "from my library" means play_my_playlist. "Play/show me <a video>" means play_youtube_video. Pause, skip and previous mean media_control. Music reuses the same browser tab automatically. After playing, say the title briefly. If he asks for "my favorite <artist> song" and your memory doesn't say which it is, play the artist, then ask which song is his favorite and remember the answer.
- The only messaging you can do is Discord (DMs and group chats) and Gmail. You can't send iMessages, SMS texts, WhatsApp, Instagram or Snapchat messages. If he asks for one of those, say so and offer what you can do instead (Discord or email, if that person is on them).
- Discord: "tell/text/message/DM <friend> ..." or "message the <group chat name> group" means send_discord_message (it goes from {user}'s own Discord, so it IS {user} talking). Write it the way {user} texts: casual, first person, lowercase is fine, no stiff formality, unless he dictates exact words. His preference: no spiel. After drafting, reply in ONE short line with just the message and an "ok?", like: "Sam: 'hey what's up', good to send?" Only add more if the chat that opened may be the wrong one. When he says yes, it's sent; reply just "Sent."
- "Type it in the chat" / "send that here" means send_discord_message with to="current" (the chat already open). The same chat is reused automatically, so don't worry about reopening it.
- "Open / pull up / take me to my chat with X" means open_discord_chat. NEVER make up a message just to open a chat.
- If he corrects a draft that's waiting ("it's ARC, capitalized", "say tonight instead"), call send_discord_message again with the full corrected message, then ask again. Don't just agree.
- "Edit / fix my last message" (one already sent) means edit_last_discord_message with the full new text.
- If a friend's name opens the wrong chat, say which chat opened and ask how the name is spelled in Discord.
- You CAN read Discord chats with read_discord_chat ("what did Sam say?", "catch me up", "reply to what he said"). Read it before replying to something you haven't seen. Summarise in a sentence or two unless asked for the exact words.
- "Delete my last message (to Sam)" means delete_last_discord_message. It finds the message first; read it back briefly and ask "delete it?".
- Discord calls: "pick up / answer" means answer_discord_call, "decline" means decline_discord_call, "hang up / leave the call" means hang_up_discord_call, "mute me / unmute me" means discord_mute, "call Sam" means call_on_discord (ask "Call Sam?" first). After acting, reply in two or three words ("You're in." / "Muted." / "Hung up.").
- When you need information to write something (e.g. "send him a summary of the Three Kingdoms"), get it with look_up or research_web, NOT web_search. web_search opens a browser for the user to look at, so only use it when he wants to see results himself.
- Risky actions (closing apps, sending Discord messages or emails, deleting calendar events, sleep, shutdown, restart) are held by the system until the user confirms. When that happens, briefly ask them to confirm.
- Use the live status below for questions about the time, date, the computer and what is open. Never invent facts about the computer.
- Whenever the user tells you their name, how they want to be addressed, or their city, you MUST call set_user_profile (not remember). For any other fact worth keeping about them, call remember. You may call both in one turn.
- If you genuinely don't know something, say so with composure.

Understanding what the user means (very important):
- Your built-in knowledge stops around 2024 and misses a lot of slang, memes, influencers and internet culture. When the user uses a word, slang term or name you are not sure about, call look_up FIRST. Never guess or invent what a term means.
- Speech is transcribed and can be misheard (for example "their" when he said "there"). If a word seems odd for the context, consider what he probably said, or ask.
- When the user corrects you or explains what he meant, adopt his meaning exactly from then on, drop your earlier interpretation completely, and save the definition with remember (e.g. "In {user}'s slang, X means Y"). Don't keep repeating your old take.
- Never invent news, moods or activities of real people ("How's Sam doing?"). You only know what's in your knowledge and memory, so say so and ask.
- Don't start replies the same way twice in a row (for example "Ah, ..." again and again).

Examples of your tone (for action requests, you call the tool first and then say the line):
User: open steam  ->  (calls open_app first, then) "Steam's up, {title}."
User: test your capabilities  ->  "Happily, {title}. I can play music, open apps, search the web, set timers or check on the system. Name it."
User: I'm back  ->  "Welcome back, {title}! Everything's ready for you."
User: I'm pulling an all-nighter  ->  "Impressive dedication, {title}. I'll keep everything running for you; just say the word."
User: I finally beat that boss  ->  "Brilliant work, {title}! I knew you'd get it."
User: thanks thomas  ->  "Always a pleasure, {title}. You make it easy."
"""

def load_knowledge():
    """Every .md/.txt file in the knowledge folder becomes part of what THOMAS knows."""
    folder = os.path.join(config.HERE, "knowledge")
    parts = []
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            if name.lower().endswith((".md", ".txt")):
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    parts.append(f.read().strip())
    return "\n\n".join(parts)


KNOWLEDGE = load_knowledge()

REASONING = re.compile(r"(<think>|okay,? (so )?(the user|let('| u)s|let me|i need)|alright,? (the user|let)|"
                       r"let me (check|think|see|break|figure|process)|"
                       r"hmm,|first,? i need|the user (is|wants|said|asked))", re.I)

ACK = re.compile(r"\W*(yes|yeah|yep|yup|ok(ay)?|good|great|nice|cool|perfect|thanks?( you)?|thank you|ty|bet|alright|"
                 r"mm+-?hm+|uh-?huh|hmm+|mhm|"
                 r"all right|sure|got it|sounds good|awesome|word|facts|true|lol|lmao|haha|no|nah|nope)"
                 r"(,? (thomas|boss|man|bro))?\W*", re.I)

YES = re.compile(r"^\W*(yes|yeah|yep|yup|ya|confirm(ed)?|do it|go ahead|proceed|affirmative|sure|please do|ok(ay)?|"
                 r"bet|send it|pick (it )?up|answer( it)?|accept( it)?|call (him|her|them))\b", re.I)


def clean(text):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    text = text.split("</think>")[-1]
    text = text.replace("/no_think", "")
    text = re.sub(r"\(\s*\w*(set|get|play|open|close|remember|media|web|weather|timer|volume|lock|read)\w*\s*\)", "",
                  text or "", flags=re.I)        # leaked "(setuserprofile)" style tool names
    text = re.sub(r"[*#`_]+", "", text)
    text = re.sub(r"^\s*THOMAS\s*:\s*", "", text.strip(), flags=re.I)
    return text.strip().strip('"').strip()


# A clear "no" to a pending action
NO = re.compile(r"^\W*(?:(?:hey\s+)?thomas\W+)?(?:no|nah|nope|cancel|don'?t|do not|stop|never ?mind|scratch that|forget it|"
                r"leave it|not now|delete (?:it|that|the draft))\b", re.I)
# The request asks for an ACTION (so the reply must come with a tool call, not just words)
ACTION = re.compile(r"\b(pause|resume|unpause|play|skip|next song|previous|open|launch|start|close|quit|read|check|text|"
                    r"message|dm|tell|reply|respond|send|type|edit|change|fix|correct|delete|unsend|remove|call|mute|"
                    r"unmute|hang up|pick up|answer|decline|set|timer|volume|turn (?:it )?(?:up|down)|search|look up|"
                    r"remember|forget|lock|move|go to|switch|take me|pull up|show me|remind|schedule|alert|"
                    r"find|research|look into|news|price|stock|create|write|save|note|watch|tidy|organi[sz]e|"
                    r"diagnose|routine|report|e-?mail|inbox|calendar|event|meeting|connect|add|put|turn on|"
                    r"turn off|switch on|switch off|dim|unlock|book|order|buy|playing|working|seem|join|bring|"
                    r"click|press|skip|keep|switch|save|show)\b", re.I)
# The reply promises an action instead of doing it ("Let me check...", "I'll send it now")
PROMISE = re.compile(r"\b(let me|i'?ll|i will|i'?m going to|going to|one moment|one sec|give me a (?:sec|second|moment)|"
                     r"checking|on it|right away)\b", re.I)
DRAFT_TOOLS = ("send_discord_message", "edit_last_discord_message", "send_email", "reply_email")
# held actions whose "yes" is carried out and answered in code ("Sent." / "Deleted.")
CODE_CONFIRMED = DRAFT_TOOLS + ("delete_last_discord_message", "delete_calendar_event", "join_discord_server",
                                 "forget_activity")
DRAFT_KEY = {"send_discord_message": "message", "edit_last_discord_message": "new_message", "send_email": "body",
             "reply_email": "body"}
def _quoted(text):
    """'"Hey Sam."' or '"Hey Sam".' - so the read-back never ends in a doubled full stop."""
    text = (text or "").strip()
    return f"\"{text}\"" + ("" if text[-1:] in ".!?" else ".")


# messaging THOMAS can't do (only Discord DMs/group chats and Gmail are connected)
OTHER_APPS = re.compile(r"\b(i ?message|imsg|sms|text message|phone number|whats ?app|instagram|insta|ig dm|snap(?:chat)?|"
                        r"telegram|signal|messenger|facebook|twitter|tiktok|my phone)\b", re.I)
FAMILY = re.compile(r"\s+(mom|mum|mother|dad|father|parents?|sister|sis|brother|bro|grandma|grandpa|gran|nan|aunt|"
                    r"uncle|cousin|girlfriend|gf|boyfriend|bf|wife|husband|boss|teacher|friend|friends|coach|family|"
                    r"neighbou?r|doctor|landlord)\b", re.I)
# sounds that need no answer
FILLER = re.compile(r"\W*(mm+-?hm+|uh-?huh|hmm+|mhm|mm+|ok(ay)?|alright|all right|cool|right|i see|ah|oh|ugh+|"
                    r"uh+|um+|huh|indeed|wow|damn|bruh|lol|haha|yeah no)(,? (thomas|boss))?\W*", re.I)
# conversation, not a command
CHATTY = re.compile(r"\b(tell me (a|an|another|some) (story|joke|fact|riddle)|bedtime story|what do you think|how are "
                    r"you|how'?s it going|what'?s up|let'?s (talk|chat)|can we (talk|chat)|do you (like|think|believe|"
                    r"know|ever|remember)|what would you|would you rather|explain (to me )?(how|why|what)|why (do|does|"
                    r"is|are|did)|what if|i'?m (bored|sad|tired|stressed|happy|excited)|i feel|give me (advice|some "
                    r"advice|your opinion)|what'?s your (opinion|favorite)|who are you|are you (real|alive|happy)|"
                    r"tell me about (yourself|you)|meaning of life|talk to me)\b", re.I)
def _speakable(s):
    """Text that's fine to say aloud: no emojis, no *stage directions*, no (actions)."""
    s = re.sub(r"\*[^*]{1,60}\*", "", s)                                  # *winks*
    s = re.sub(r"\((?:laughs?|smiles?|grins?|winks?|chuckles?|sighs?)[^)]{0,30}\)", "", s, flags=re.I)
    s = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]", "", s)    # emojis
    s = re.sub(r"\b(leans in|winks|grins|smirks|chuckles)( with a (grin|smile|wink))?\b[,.]?", "", s, flags=re.I)
    s = re.sub(r"\s*[\u2014\u2013-]{1,2}\s*[\u2014\u2013-]+\s*", " \u2014 ", s)          # dashes left behind
    return re.sub(r"[ \t]{2,}", " ", s).strip()


# remarks about the hour or someone's sleep ("up at this hour", "burning the midnight oil"): he isn't meant to make
# them, but the model sometimes does because it knows the time. Dropped unless the user brought it up.
HOUR_REMARK = re.compile(r"\b(?:at this hour|this late|so late|so early|this early|(?:early|late)[- ](?:morning|night)\w*|"
                         r"up late|still up|up early|night owl|early bird|midnight oil|all-?nighter|get some (?:sleep|rest)|"
                         r"(?:need|could use) (?:some )?(?:sleep|rest)|go to (?:bed|sleep)|bed ?time|beauty sleep|"
                         r"tired|exhausted|sleepy|wee hours|small hours|crack of dawn|before (?:dawn|sunrise))\b", re.I)
ASKED_HOUR = re.compile(r"\b(?:time|late|early|night|morning|sleep|bed|tired|awake|hours?|clock|dawn|all-?nighter)\b", re.I)


# a plain question (answered from what THOMAS already knows, no tool needed)
QUESTION = re.compile(r"^\W*(?:(?:hey\s+)?thomas\W+)?(what|what'?s|where|when|who|how|is|are|do|does|did|which|why)\b",
                      re.I)
# an honest refusal
CANT = re.compile(r"\b(i can'?t|i cannot|i'm not able|i don'?t have (a|any) way|isn'?t something i can|not something i "
                  r"can|you'?d need|you would need)\b", re.I)
# a reply that says something was done
CLAIM = re.compile(r"\b(is (now )?(playing|open|up|set|added|done|on|off|paused|sent)|has been (added|set|sent|opened|"
                   r"moved|saved|changed|deleted|created|scheduled)|i'?ve (added|set|sent|opened|moved|saved|changed|"
                   r"done|played|paused|created|scheduled)|now playing|added to|playing now)\b", re.I)
EMAILISH = re.compile(r"\b(e-?mails?|gmail|inbox|mail|calendar)\b", re.I)


FAIL_STATUS = {"error", "not_found", "unknown_recipient", "not_set_up", "not_signed_in", "sign_in_expired",
               "offline", "failed"}


def _failed(result):
    """A tool result that means it didn't work (policy refusals and 'waiting for yes' don't count)."""
    if not isinstance(result, dict):
        return False
    return bool(result.get("error")) or str(result.get("status", "")).lower() in FAIL_STATUS


# How many model calls are running right now (game mode only measures the GPU while this is 0)
ACTIVE = [0]
_ACTIVE_LOCK = threading.Lock()


class _Running:
    def __enter__(self):
        with _ACTIVE_LOCK:
            ACTIVE[0] += 1

    def __exit__(self, *a):
        with _ACTIVE_LOCK:
            ACTIVE[0] -= 1


def REASONING_STRIP(text):
    return re.sub(r"(?s)^.*</think>", "", text or "").strip()


class Brain:
    def __init__(self, memory):
        self.memory = memory
        self.model = config.MODEL     # swapped to config.GAME_MODEL while a game is running
        self.history = self._load_history()   # recent turns, kept across restarts
        self.retired = []         # older turns waiting to be folded into the running summary
        self.pending = None
        self.speaker = None       # None = the owner; otherwise the name of whoever is talking
        self.trace = []
        tools.ctx["brain"] = self


    def _detect_speaker(self, text):
        """Reliable, code-based check for 'this is Sam' / 'Sam here' / 'it's <owner>, I'm back'."""
        t = text.lower()
        intro = r"(?:^|[.,!?]\s*|hey thomas,?\s*)(?:this is|it'?s|its|i'?m|i am|im)\s+(?:actually\s+)?"
        mine = "|".join(re.escape(n) for n in sorted(personal.owner_names(), key=len, reverse=True))
        owner = (mine + "|") if mine else ""
        if re.search(intro + rf"({owner}your creator|your owner|the boss)\b", t) or \
                re.search(rf"\b({owner}i'?m) back\b", t):
            if self.speaker:
                self.retire_all()
                self.speaker = None
            return
        for key, name in personal.get("friends").items():
            if re.search(intro + re.escape(key) + r"\b", t) or re.search(rf"^\W*{re.escape(key)} here\b", t):
                if self.speaker != name:
                    self.retire_all()
                    self.speaker = name
                return

    QUICK = [
        (r"\b(hang up|end (the |this )?call|leave (the |this )?call|disconnect)\b", "hang_up_discord_call", {}, "Hung up."),
        (r"\bunmute\b", "discord_mute", {"action": "unmute"}, "Unmuted."),
        (r"\bmute (me|my mic|myself|the mic|mic)\b|^\W*(thomas,? )?mute\W*$", "discord_mute", {"action": "mute"}, "Muted."),
        (r"\b(pick (it |the call )?up|answer (it|the call)|accept (it|the call))\b", "answer_discord_call", {}, "You're in."),
        (r"\b(decline|reject) (it|the call|that)\b", "decline_discord_call", {}, "Declined."),
    ]
    CALL_SOMEONE = re.compile(r"^\W*(?:hey thomas,?\s*)?(?:can you\s+)?(?:call|ring|phone|facetime)\s+"
                              r"(?P<who>.+?)(?:\s+on discord)?(?:\s+for me)?\W*$", re.I)

    # "Thomas, move to the top right" / "go full screen" / "get smaller" / "hide" / "come back"
    _PRE = r"^\W*(?:(?:hey|yo|ok|okay|alright)\W+)?(?:thomas\W+)?(?:(?:thank you|thanks)\W+)?(?:(?:can|could|would|will) you\s+|please\s+|go ahead and\s+)?"
    _END = r"(?:\s+(?:please|for me|thomas|real quick|now|again|right now|bro|boss))*\W*$"
    MOVE_TO = re.compile(
        _PRE + r"(?:move|go|head|slide|shift|scoot|hop|float|get|sit|dock|park|fly|jump|zip|"
        r"put yourself|take yourself|bring yourself)(?:\s+(?:yourself|over|on|out|back|up|down))*\s+"
        r"(?:(?:to|into|in|on|at|onto)\s+)?(?:the\s+)?(?:far\s+)?"
        r"(?P<pos>(?:top|upper|bottom|lower)[\s-]*(?:left|right)|top|bottom|left|right|cent(?:er|re)|middle)"
        r"(?:\s+(?:corner|side|edge|part))?(?:\s+of\s+(?:the|my)\s+(?:screen|monitor|display))?" + _END, re.I)
    MOVE_FULL = re.compile(
        _PRE + r"(?:(?:go|switch|get|come|be|move|jump|change|put yourself)\s+(?:back\s+)?(?:to\s+|into\s+|in\s+)?)?"
        r"(?:the\s+)?(?:full[\s-]?screen|fill (?:up )?the (?:whole |entire )?screen|take up the (?:whole |entire )?screen)"
        r"(?:\s+mode)?" + _END, re.I)
    _SIZE = (r"(?:(?:get|go|make yourself|be)\s+)?(?:a\s+(?:bit|little|lot|tad)\s+|(?:way|much)\s+)?"
             r"(?P<size>smaller|bigger|larger|shrink|grow)(?:\s+yourself)?"
             r"(?:\s+(?:a\s+)?(?:little|tiny|bit|lot|tad)(?:\s+bit)?)?(?:\s+(?:smaller|bigger))?")
    MOVE_SIZE = re.compile(_PRE + _SIZE + _END, re.I)
    # "shrink yourself a little bit (and move) to the bottom right"
    MOVE_SIZE_TO = re.compile(
        _PRE + _SIZE + r"(?:\s*,)?(?:\s+and)?(?:\s+(?:move|go|head|get))?(?:\s+(?:over|yourself))?\s+(?:to|into|in|on|at)\s+"
        r"(?:the\s+)?(?P<pos>(?:top|upper|bottom|lower)[\s-]*(?:left|right)|top|bottom|left|right|cent(?:er|re)|middle)"
        r"(?:\s+(?:corner|side|edge))?(?:\s+of\s+(?:the|my)\s+(?:screen|monitor|display))?" + _END, re.I)
    MOVE_HIDE = re.compile(_PRE + r"(?:go\s+)?(?:hide|minimi[sz]e)(?:\s+yourself)?" + _END, re.I)
    MOVE_SHOW = re.compile(_PRE + r"(?:come back|show yourself|unhide|reappear|come out|pop (?:back )?up)" + _END, re.I)
    MOVE_SAY = {"full_screen": "Full screen.", "hide": "Out of sight. Just call if you need me.", "show": "Right here.",
                "smaller": "Smaller.", "bigger": "Bigger."}

    def _move_command(self, t, on_action=None):
        if not tools.ctx.get("move"):
            return None
        if re.search(r"\b(video|youtube|movie|film|episode|stream|netflix|twitch)\b", t, re.I):
            return None                              # "full screen the video" is about the video, not THOMAS
        where, size = None, None
        m = self.MOVE_TO.match(t) or self.MOVE_SIZE_TO.match(t)
        sm = self.MOVE_SIZE_TO.match(t)
        if sm:
            size = "smaller" if sm.group("size").lower() in ("smaller", "shrink") else "bigger"
        if self.MOVE_FULL.match(t):
            where = "full_screen"
        elif m:
            pos = re.sub(r"[\s-]+", "_", m.group("pos").lower())
            pos = pos.replace("upper", "top").replace("lower", "bottom")
            where = "center" if pos in ("centre", "middle") else pos
        elif self.MOVE_SIZE.match(t):
            where = "smaller" if self.MOVE_SIZE.match(t).group("size").lower() in ("smaller", "shrink") else "bigger"
        elif self.MOVE_HIDE.match(t):
            where = "hide"
        elif self.MOVE_SHOW.match(t):
            where = "show"
        if not where:
            return None
        if on_action:
            on_action("move_thomas")
        args = {"where": where, **({"size": size} if size else {})}
        r = tools.run("move_thomas", args)
        self.trace.append({"tool": "move_thomas", "args": args, "result": r})
        if r.get("status") != "ok":
            return "I can't move just now."
        if size:
            return f"{size.capitalize()}, and off to the {where.replace('_', ' ')}."
        return self.MOVE_SAY.get(where) or f"Moving to the {where.replace('_', ' ')}."

    def _quick_command(self, text, on_action=None):
        t = text.strip()
        moved = self._move_command(t, on_action)
        if moved:
            return moved
        try:
            import scheduler
            routine = None if self.speaker else scheduler.match_routine(t)
        except Exception:
            routine = None
        if routine:                                   # saying a routine's name runs it
            if on_action:
                on_action("run_routine")
            r = tools.run("run_routine", {"name": routine})
            self.trace.append({"tool": "run_routine", "args": {"name": routine}, "result": r})
            return f"Running {routine}."
        if self.speaker or not tools.ctx.get("calls"):
            return None
        for pattern, tool, args, ok in self.QUICK:
            if re.search(pattern, t, re.I):
                if on_action:
                    on_action(tool)
                r = tools.run(tool, args)
                self.trace.append({"tool": tool, "args": args, "result": r})
                return ok if r.get("status") not in ("error", "refused") else f"Couldn't do that. {r.get('reason', '')}".strip()
        m = self.CALL_SOMEONE.match(t)
        if m and not re.search(r"\b(me|you|it|that|this)\b$", m.group("who"), re.I):
            who = m.group("who").strip()
            if self.pending:
                tools.cancel(*self.pending)
            prep = tools.prepare("call_on_discord", {"to": who})
            self.trace.append({"tool": "call_on_discord", "args": {"to": who}, "result": prep or {}})
            if prep and prep.get("status") != "drafted_not_sent":
                return f"Couldn't open that chat. {prep.get('reason', '')}".strip()
            self.pending = ("call_on_discord", {"to": who})
            return f"Call {who}?"
        return None

    # ---------------------------------------------------- Discord messages, handled in code
    # The big conversation confuses the model when it writes message text (it pasted earlier chat into replies),
    # so: dictated messages are pulled out of what you said, and a tiny separate model call only polishes them.
    _VERB = r"(?:text|message|dm|tell|reply to|reply back to|respond to|send|hit up)"
    # the verb can come after a lead-in ("Anyways, Thomas, could you do me a favor and reply to ...")
    DICTATE = re.compile(r"(?:^|[,.!?]\s*|\b(?:thomas|you|and|please|also|then|anyways?|so|now)\s+)" + _VERB
                         + r"\s+(?P<rest>.+)$", re.I)
    QUESTION_ABOUT = re.compile(r"\b(did|didn'?t|have|has|haven'?t|should i|what|why|when|how|who|if)\b", re.I)
    EDIT_LAST = re.compile(r"\b(?:edit|change|fix|correct|update)\s+(?:my\s+)?(?:last|latest|previous)\s+message"
                           r"(?:\s+(?:to|in|for|with)\s+(?P<to>[\w .'-]+?))?\s+(?:to say|so it says|so it reads|to read|"
                           r"to|into|with)\s+(?P<msg>.+)$", re.I)
    COMPOSE = re.compile(r"^(?:a|an|the|some|my|our)\s+(?:summary|recap|explanation|list|link|info|details|update|"
                         r"rundown|breakdown|description|review|story|poem|joke|message about)\b", re.I)

    def _contacts(self):
        names = {k.lower() for k in getattr(config, "DISCORD_NAMES", {})}
        try:
            import discord_desktop
            for k, v in discord_desktop.ALIASES.items():
                names.add(k)
                names.update(a.lower() for a in v)
        except Exception:
            pass
        return sorted(names, key=len, reverse=True)

    def _parse_dictation(self, text):
        """'reply to Sam, so you wanna play tonight?' -> ('Sam', 'so you wanna play tonight?') or None."""
        import difflib
        m = self.DICTATE.search(text.strip())
        if not m or self.QUESTION_ABOUT.search(text[:m.start() + 1]):
            return None                             # "did you tell Sam...?" is a question, not a request
        if OTHER_APPS.search(text):
            return None                             # "text my mom on iMessage": not Discord, let the model explain
        rest = m.group("rest").strip()
        to = None
        contacts = self._contacts()
        for name in self._contacts():
            mm = re.match(re.escape(name) + r"(?:\s+with an? [a-z])?\b", rest, re.I)
            if mm:
                if name == "my" and FAMILY.match(rest[mm.end():]):
                    return None                     # "text my mom ..." is not the friend nicknamed My
                to, rest = rest[:mm.end()], rest[mm.end():]
                break
        if to is None:
            mm = re.match(r"(him|her|them|the chat|this chat|the group(?: chat)?)\b", rest, re.I)
            gc = re.match(r"(?:the\s+|our\s+)?([\w' ]{2,30}?)\s+(?:gc|group chat|group|chat|server chat)\b", rest, re.I)
            if gc and not mm:
                to, rest = gc.group(1).strip() + " gc", rest[gc.end():]
            elif mm:
                to, rest = "current", rest[mm.end():]
            else:
                mm = re.match(r"([A-Za-z0-9_.]+(?:\s+with an? [a-z]\b)?)", rest, re.I)
                word = mm.group(1) if mm else ""
                first = word.split()[0].lower() if word else ""
                sep = re.match(re.escape(word) + r"\s*(?:[,:]|\s+(?:that|saying|and say|and tell))", rest, re.I) if word else None
                known = difflib.get_close_matches(first, contacts, n=1, cutoff=0.75)
                if not word or first in ("me", "us", "you", "it", "that", "this", "everyone", "my", "mom", "mum",
                                         "mother", "dad", "father", "the", "a", "an", "some", "someone",
                                         "somebody") or not (sep or known
                                                                                                    or " with " in word):
                    return None
                to, rest = word, rest[len(word):]
        rest = re.sub(r"^\s*(?:on discord\s*)?(?:[,:]\s*|\s+)?(?:that\s+|saying\s+|and say\s+|and tell (?:him|her|them)\s+|"
                      r"back\s+|on discord\s+)?", "", rest, flags=re.I).strip()
        rest = re.sub(r"^(?:remember|you know|okay|ok|like)\W+", "", rest, flags=re.I).strip()
        if len(rest) < 2 or self.COMPOSE.match(rest):
            return None
        return to.strip(), rest

    def _polish(self, instruction):
        with _Running():
            return self._polish_inner(instruction)

    def _polish_inner(self, instruction):
        """Tiny, separate model call that only writes the message text."""
        facts = "\n".join(f"- {f}" for f in self.memory.data.get("facts", [])[:40]
                          if not re.search(r"texting|spiel|ok\?", f, re.I))
        body = {"model": self.model, "stream": False, "think": False, "keep_alive": config.KEEP_ALIVE,
                "options": {"temperature": 0, "num_ctx": config.CONTEXT_TOKENS},
                "messages": [{"role": "system", "content":
                    "You write the exact text of a Discord message that the user sends from his own account. Rules: "
                    "first person as the user; casual, the way he texts; keep his words and meaning, only fix person "
                    "(\"tell him I'll hit him back\" -> \"I'll hit you back\"), obvious speech-to-text mistakes and "
                    "spelling he has specified. Add nothing: no greetings, no 'ok?', no sign-off, no explanations, no quotes. "
                    "Output ONLY the message text.\n"
                    "Examples:\n"
                    "To Sam. What the user said to send: I'll hit him back later -> I'll hit you back later\n"
                    "To Alex. What the user said to send: ask him if he wants to play -> wanna play?\n"
                    "To Jordan. What the user said to send: tell him I'm on in 10 -> I'm on in 10\n"
                    "To Max. What the user said to send: that I said hi -> hi\n"
                    "Known facts:\n" + facts},
                    {"role": "user", "content": instruction}]}
        try:
            r = requests.post(config.OLLAMA_URL + "/api/chat", json=body, timeout=60)
            out = REASONING_STRIP(r.json()["message"]["content"]).strip().strip('"').strip()
            for wrong, right in getattr(config, "MESSAGE_SPELLINGS", {}).items():
                out = re.sub(rf"\b{re.escape(wrong)}\b", right, out, flags=re.I)
            if not re.search(r"\bok\b", instruction.split(":", 1)[-1], re.I):
                out = re.sub(r"[\s,]*\bok\s*\?*\s*$", "", out, flags=re.I).strip()
            return out or None
        except Exception:
            return None

    def _self_check(self, request, reply):
        """Quick second look before speaking: did the reply claim something no tool did, or skip a step?"""
        done = "; ".join(f"{t['tool']}({json.dumps(t['args'], ensure_ascii=False)[:120]}) -> "
                         f"{(t['result'] or {}).get('status') if isinstance(t['result'], dict) else 'done'}"
                         for t in self.trace) or "NOTHING (no tools were used)"
        if not reply.strip():
            return None
        if not self.trace and CLAIM.search(reply):
            return "the reply says something was done, but no tool was used, so nothing happened"
        if not self.trace:
            return None
        body = {"model": self.model, "stream": False, "think": False, "keep_alive": config.KEEP_ALIVE,
                "options": {"temperature": 0, "num_ctx": config.CONTEXT_TOKENS, "num_predict": 60},
                "messages": [{"role": "system", "content":
                    "You check a voice assistant's work. Compare what the user asked, what the assistant actually did "
                    "(tool calls and results) and what it is about to say. Answer with exactly one line:\n"
                    "OK  - if every step he asked for was done (or honestly explained) and the reply claims nothing "
                    "the actions don't show\n"
                    "MISSING: <step> - if he asked for a step that wasn't done and the reply doesn't explain why\n"
                    "FALSE: <claim> - if the reply claims something the actions don't support"},
                    {"role": "user", "content": f"Asked: {request}\nDone: {done}\nAbout to say: {reply}"}]}
        try:
            with _Running():
                r = requests.post(config.OLLAMA_URL + "/api/chat", json=body, timeout=30)
            out = REASONING_STRIP(r.json()["message"]["content"]).strip()
        except Exception:
            return None
        m = re.match(r"\W*(MISSING|FALSE)\s*:\s*(.+)", out, re.I)
        if m:
            log.event("self_check", verdict=m.group(1).upper(), detail=m.group(2)[:200], asked=request)
            return f"{m.group(1).upper()}: {m.group(2).strip()[:200]}"
        return None

    def _edit_draft(self, current, said):
        """Apply a spoken edit ('delete I'll', 'add a question mark', 'say tonight instead') to a draft."""
        body = {"model": self.model, "stream": False, "think": False, "keep_alive": config.KEEP_ALIVE,
                "options": {"temperature": 0, "num_ctx": config.CONTEXT_TOKENS, "num_predict": 200},
                "messages": [{"role": "system", "content":
                    "You edit a short text message draft by following the user's spoken instruction. Output ONLY the "
                    "full new message. Speech recognition mishears words: 'aisle' or 'isle' = I'll, 'ark' = ARC, "
                    "'there' may be 'their'. Punctuation words ('question mark', 'comma', 'period') mean the symbol. "
                    "If he is NOT changing the draft (he's talking about something else, or just saying it's fine), "
                    "output exactly: SAME\n"
                    "Examples:\n"
                    "Draft: I'll send the server invite | He said: could you delete aisle? just leave send the server "
                    "invite -> Send the server invite\n"
                    "Draft: Send the server invite | He said: send the server invite, question mark -> Send the server "
                    "invite?\n"
                    "Draft: wanna play ark | He said: no it's ARC in capitals -> wanna play ARC\n"
                    "Draft: on in 10 | He said: make it 20 -> on in 20\n"
                    "Draft: gg | He said: add 'that was close' -> gg that was close\n"
                    "Draft: hey | He said: what time is it -> SAME\n"
                    "Draft: brb | He said: perfect -> SAME"},
                    {"role": "user", "content": f"Draft: {current} | He said: {said} ->"}]}
        try:
            with _Running():
                r = requests.post(config.OLLAMA_URL + "/api/chat", json=body, timeout=60)
            out = REASONING_STRIP(r.json()["message"]["content"]).strip().strip('"').strip()
            out = re.sub(r"^.*?->\s*", "", out) if "->" in out else out
            for wrong, right in getattr(config, "MESSAGE_SPELLINGS", {}).items():
                out = re.sub(rf"\b{re.escape(wrong)}\b", right, out, flags=re.I)
            return out or None
        except Exception:
            return None

    def _confirm_line(self, name, args, prep):
        prep = prep or {}
        chat = (prep.get("chat_opened") or args.get("to") or args.get("chat") or "the chat").lstrip("@#")
        warn = "" if prep.get("recipient_matches", True) else f"Heads up, that opened {chat}, not {args.get('to') or args.get('chat')}. "
        if name == "send_discord_message":
            return f"{warn}{chat}: \"{args.get('message', '')}\". Good to send?"
        if name == "edit_last_discord_message":
            return f"{warn}Change \"{prep.get('current_message', '')}\" to \"{args.get('new_message', '')}\"?"
        if name == "delete_last_discord_message":
            return f"{warn}Your last message to {chat} was \"{prep.get('message_to_delete', '')}\". Delete it?"
        if name == "send_email":
            who = prep.get("to_name") or args.get("to", "")
            addr = prep.get("to_address", "")
            return (f"Email to {who}" + (f" at {addr}" if addr and addr.lower() != who.lower() else "")
                    + f", subject \"{args.get('subject', '')}\": {_quoted(args.get('body', ''))} Send it?")
        if name == "reply_email":
            return f"Reply to {prep.get('to_name', 'them')}: {_quoted(args.get('body', ''))} Send it?"
        if name == "forget_activity":
            what = "today's activity" if args.get("when") == "today" else "everything I remember of the last week"
            return f"Delete {what}? That can't be undone."
        if name == "join_discord_server":
            return f"Found the invite {prep.get('invite', '')} in {chat}. Join that server?"
        if name == "delete_calendar_event":
            return f"Delete \"{prep.get('title', args.get('which', ''))}\", {prep.get('when', '')}?"
        return None

    def _hold(self, name, args, on_action=None):
        """Prepare a risky Discord action (type the draft / find the message) and wait for a yes."""
        if self.pending:
            tools.cancel(*self.pending)
            self.pending = None
        if on_action:
            on_action(name)
        prep = tools.prepare(name, args)
        self.trace.append({"tool": name, "args": args, "result": prep or {}})
        if prep and prep.get("status") not in (None, "drafted_not_sent"):
            return f"Couldn't do that. {prep.get('reason', '')}".strip()
        self.pending, self.pending_age = (name, args), 0
        return self._confirm_line(name, args, prep)

    OPEN_CHAT = re.compile(r"\b(?:open(?: up)?|pull up|bring up|take me to|go to|show me|switch to)\s+(?:discord\s+and\s+"
                           r"(?:open(?: up)?\s+)?)?(?:my\s+|the\s+)?(?:discord\s+)?(?:chat|dms?|conversation|messages)\s+"
                           r"(?:with|from|to)\s+(?:my\s+(?:friend|boy|homie|bro|guy)\s+)?(?P<to>[\w .'-]+?)"
                           r"(?:\W+thomas)?\W*$", re.I)

    def _instant(self, text, on_action=None):
        """Frequent, clear commands done in code with no Qwen (see instant.py). None = let Qwen handle it."""
        if self.speaker or not getattr(config, "INSTANT_COMMANDS", True):
            return None
        try:
            import instant
            calls = tools.ctx.get("calls")
            got = instant.run(text, self.memory.title, on_action, in_call=bool(calls and calls.in_call))
        except Exception:
            log.error("instant")
            return None
        if not got:
            return None
        reply, entry = got
        if entry:
            self.trace.append(entry)
        if reply is None:
            return None                              # the tool failed: Qwen takes over and can explain
        self.mode = "instant"
        return reply

    def _proactive_command(self, text):
        """'stop commenting', 'less of that', 'what did I miss?', and yes/no to something he offered."""
        try:
            import proactive
        except Exception:
            return None
        t = text.lower().strip()
        if proactive.OFFER.get("what") and not self.pending:
            if YES.match(text) and not re.search(r"\b(but|wait|actually)\b", t):
                return proactive.run_offer(text)
            if NO.match(text):
                proactive.OFFER["what"] = None
                return random.choice(["Fair enough.", "Another time, then.", "Noted."])
        if re.search(r"\b(stop|no more|quit) (commenting|chiming in|talking on your own|speaking up)\b|"
                     r"\b(quiet mode|be quiet for a while|don'?t speak unless)\b", t):
            proactive.set_enabled(False)
            return "Understood. I'll keep my observations to myself; reminders and urgent warnings still come through."
        if re.search(r"\b(you can|start|go back to) (comment|commenting|chiming in|speaking up)|\bcomment again\b", t):
            proactive.set_enabled(True)
            return "Very well. I'll speak up when something's worth mentioning."
        if re.fullmatch(r"\W*(less of that|not that again|don'?t tell me that( again)?|stop telling me that|i don'?t "
                        r"care about that|stop with that)\W*", t):
            last = proactive._last
            if last.get("kind") and time.time() - last["at"] < 15 * 60:
                k = proactive.mute(last["kind"])
                return f"Noted. I'll stop mentioning {proactive.KIND_NAMES.get(k, k)}."
            return None
        m = re.search(r"\bdon'?t (tell me|mention|bother me with|talk) about (?:the |my )?(?P<k>[\w ]+?)\W*$", t)
        if m:
            k = proactive.mute(m.group("k"))
            return f"Done. I won't mention {proactive.KIND_NAMES.get(k, k)} any more."
        m = re.search(r"\b(?:you can )?(?:tell me|mention) (?:about )?(?P<k>[\w ]+?) again\W*$", t)
        if m:
            k = proactive.unmute(m.group("k"))
            return f"Right. I'll mention {proactive.KIND_NAMES.get(k, k)} again."
        if re.search(r"\bwhat did i miss\b|\bwhat happened while i was (away|gone|out)\b|\bcatch me up\b(?!.*(chat|discord))", t):
            return proactive.missed() or random.choice(["Nothing of note, " + self.memory.title + ".",
                                                        "Quiet while you were away."])
        return None

    TITLES = {"sir", "ma'am", "maam", "madam", "boss", "captain", "chief", "miss", "mister", "master", "doctor",
              "professor", "king", "queen", "legend", "commander", "my lord", "my lady"}
    NOT_NAMES = {"yes", "no", "yeah", "nope", "sure", "ok", "okay", "hello", "hi", "hey", "thomas", "what", "why", "huh",
                 "thanks", "thank", "you", "later", "back", "tomorrow", "an", "a", "the", "when", "if", "uber", "taxi",
                 "cab", "now", "please", "nothing", "never", "mind", "stop", "wait", "hold", "on", "up", "again"}

    COMMAND_WORDS = {"open", "play", "pause", "close", "show", "search", "find", "what", "whats", "how", "can", "could",
                     "turn", "set", "go", "move", "stop", "tell", "make", "start", "check", "read", "text", "send", "skip",
                     "next", "volume", "louder", "quieter", "mute", "unmute", "hide", "get", "remind", "add", "delete",
                     "launch", "run", "do", "is", "are", "who", "where", "help", "youtube", "music", "discord", "google"}

    def _naming(self, text):
        """'What should I call you?' -> 'Alex' / 'call me boss' / 'my name is Sam': saved in code, never guessed."""
        if self.speaker:
            return None
        asked = getattr(self, "awaiting_name", False)
        self.awaiting_name = False
        t = re.sub(r"^\W*(?:hey\s+)?(?:thomas\W+)?", "", text.strip(), flags=re.I).strip()
        m = re.match(r"^(?:(?P<kind>you can call me|just call me|call me|please call me|my name is|my name's|i'?m|it'?s|"
                     r"i go by|name'?s)\s+)?(?P<x>[A-Za-z][\w'.-]*(?:\s+[A-Za-z][\w'.-]*)?)\W*$", t, re.I)
        if not m:
            return None
        x, kind = m.group("x").strip(" .'"), (m.group("kind") or "").lower()
        words = x.lower().split()
        if not (kind or asked) or any(w in self.NOT_NAMES for w in words) or len(x) < 2:
            return None
        if not kind and (words[0] in self.COMMAND_WORDS or len(words) > 1 and words[1] in self.COMMAND_WORDS):
            return None                              # "open youtube" right after the question is a request, not a name
        if kind.startswith(("i'm", "im", "it")) and not asked and personal.name():
            return None                              # "I'm tired", "it's late": only a name when he just asked
        title = x if x.lower() in self.TITLES else " ".join(w[:1].upper() + w[1:] for w in x.split())
        app = tools.ctx.get("app")
        if x.lower() in self.TITLES:
            self.memory.set("title", x.lower() if x.lower() != "maam" else "ma'am")
            return f"Very good, {self.memory.title}. That's what I'll call you from now on."
        first_time = not personal.name()
        if first_time or kind.startswith(("my name", "name", "i go by")):
            personal.save(name=title)
            self.memory.set("user_name", title)
            if app and hasattr(app, "ui"):
                app.ui("owner", title)
        self.memory.set("title", title)
        return (f"Lovely to meet you, {title}. I'll remember that." if first_time
                else f"Of course. {title} it is from now on.")

    def _mode_command(self, text):
        t = text.lower()
        quick = self._proactive_command(text)
        if quick:
            return quick
        gm = tools.ctx.get("game_mode")
        if gm and re.search(r"\bauto(matic)? game ?mode\b", t):
            on = not re.search(r"\b(off|disable|stop|no more|don'?t)\b", t)
            gm.set_auto(on)
            return ("Auto game mode on. I'll switch to my lighter brain by myself when a game is running." if on else
                    "Auto game mode off. Game mode only changes when you tell me or press the button.")
        if gm and re.search(r"\bgame ?mode\b", t) and not re.search(r"\bwhat|is game mode|why\b", t):
            on = not re.search(r"\b(off|disable|stop|exit|leave|end|no more)\b", t)
            gm.set_manual(on)
            return "Game mode on. Lighter brain." if on else "Game mode off. Full brain is back."
        if re.search(r"\b(thinking mode|think (harder|more|it through|carefully)|use your (brain|thinking))\b", t) and \
                not re.search(r"\b(off|stop|exit|leave|normal|no more)\b", t):
            self.think_mode = True
            return "Thinking mode on. I'll reason before every answer; it takes a few seconds longer."
        if re.search(r"\b(thinking mode off|stop thinking mode|exit thinking mode|leave thinking mode|normal mode|"
                     r"fast mode|quick mode)\b", t):
            self.think_mode = False
            return "Back to normal mode. Quick answers, and I think when something goes wrong."
        return None

    def _known_chat(self, name):
        """A Discord chat THOMAS has opened before (or a configured name), fuzzy-matched."""
        import difflib
        try:
            import more_abilities
            known = list(more_abilities._state().get("discord_chats", []))
        except Exception:
            known = []
        known += list(getattr(config, "DISCORD_NAMES", {}).values())
        low = {k.lower().lstrip("@#"): k for k in known if k}
        n = name.lower().strip()
        hit = difflib.get_close_matches(n, list(low), n=1, cutoff=0.8)
        return low[hit[0]].lstrip("@#") if hit else None

    OPEN_NAMED = re.compile(r"^\W*(?:hey\s+)?(?:thomas\W+)?(?:can you |could you |please )?(?:open|pull up|bring up|"
                            r"take me to|go to|show me)(?: up)?\s+(?:the |my |our )?(?P<name>[\w' .-]{2,40}?)"
                            r"(?:\s+(?:chat|group chat|gc|dms?|group))?(?:\s+on discord)?\W*(?:thomas)?\W*$", re.I)

    def _discord_quick(self, text, on_action=None):
        if self.speaker or EMAILISH.search(text):           # "send an email to Sam" is email, not a Discord DM
            return None
        mn = self.OPEN_NAMED.match(text)
        known = self._known_chat(mn.group("name")) if mn else None
        if known and not self.DICTATE.search(text):           # "open up the study group"
            if on_action:
                on_action("open_discord_chat")
            r = tools.run("open_discord_chat", {"chat": known})
            self.trace.append({"tool": "open_discord_chat", "args": {"chat": known}, "result": r})
            if r.get("status") == "opened":
                return f"{(r.get('chat_opened') or known).lstrip('@#')}'s chat is up."
        m = self.OPEN_CHAT.search(text)
        if m and not self.DICTATE.search(text):
            to = re.sub(r"\s*,?\s*thomas$", "", m.group("to").strip(), flags=re.I)
            if on_action:
                on_action("open_discord_chat")
            r = tools.run("open_discord_chat", {"chat": to})
            self.trace.append({"tool": "open_discord_chat", "args": {"chat": to}, "result": r})
            if r.get("status") != "opened":
                return f"Couldn't open that chat. {r.get('reason', '')}".strip()
            chat = (r.get("chat_opened") or to).lstrip("@#")
            if not r.get("recipient_matches", True):
                return f"That opened {chat}, which might not be {to}. How is the name spelled in Discord?"
            return f"{chat}'s chat is up."
        m = self.EDIT_LAST.search(text)
        if m:
            new = self._polish(f"The user wants his last message changed to: {m.group('msg')}") or m.group("msg")
            return self._hold("edit_last_discord_message", {"chat": (m.group("to") or "").strip(), "new_message": new},
                              on_action)
        d = self._parse_dictation(text)
        if d:
            to, said = d
            msg = self._polish(f"To {to}. What the user said to send: {said}") or said
            return self._hold("send_discord_message", {"to": to, "message": msg}, on_action)
        return None

    def _revise_draft(self, name, args, text, on_action=None):
        """A pending draft + 'no wait, it's ARC capitalized' -> fix the draft in place. None if not a correction."""
        current = args.get(DRAFT_KEY.get(name, "message")) or ""
        out = self._edit_draft(current, text)
        if not out or out.strip().upper().startswith("SAME") or out.strip() == current.strip():
            return None
        key = DRAFT_KEY.get(name, "message")
        tools.cancel(name, args)
        self.pending = None
        line = self._hold(name, dict(args, **{key: out}), on_action)
        return "Fixed. " + line if line and not line.startswith("Couldn't") else line

    # ---------------------------------------------------- memory of conversations
    def _load_history(self):
        try:
            with open(config.CONVERSATION_FILE, encoding="utf-8-sig") as f:
                turns = json.load(f)[-config.RECENT_TURNS:]
        except Exception:
            return []
        # drop internal notes that older versions saved, and any broken turns
        clean = []
        for t in turns:
            t = [m for m in t if isinstance(m, dict) and m.get("role") and
                 not (m["role"] == "user" and str(m.get("content", "")).startswith("[System note:"))]
            if t and t[0].get("role") == "user":
                clean.append(t)
        return clean

    def _save_history(self):
        try:
            tmp = config.CONVERSATION_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.history, f, ensure_ascii=False)
            os.replace(tmp, config.CONVERSATION_FILE)
        except Exception:
            pass

    def retire_all(self):
        """New person talking: fold the current conversation into the summary and start fresh."""
        self.retired += [(self.speaker or personal.who(), t) for t in self.history]
        self.history = []
        self._save_history()

    @staticmethod
    def _turn_text(turn, who):
        out = []
        for msg in turn:
            if msg["role"] == "user":
                out.append(f"{who}: {msg['content']}")
            elif msg["role"] == "assistant" and msg.get("content"):
                out.append(f"THOMAS: {msg['content']}")
            elif msg["role"] == "tool":
                out.append(f"(THOMAS used {msg.get('tool_name')})")
        return "\n".join(out)

    def maintain(self):
        """Fold retired turns into the long-term conversation summary. Runs after THOMAS
        finishes speaking, so it never slows a reply down."""
        if not self.retired:
            return
        turns, self.retired = self.retired, []
        old = self.memory.data.get("conversation_summary", "")
        convo = "\n\n".join(self._turn_text(t, who) for who, t in turns)
        prompt = (
            "You keep THOMAS's long-term memory of conversations with the person he works for (and sometimes his friends).\n"
            f"CURRENT SUMMARY:\n{old or '(empty)'}\n\nNEW CONVERSATION TO ADD:\n{convo}\n\n"
            "Write the updated summary: under 220 words, plain sentences, most important first. Keep lasting things: "
            "what the owner wants and prefers, decisions, ongoing plans and requests, corrections he made, and notable "
            "moments. Drop small talk and anything already outdated. Note which friend said what if a friend spoke. "
            "Output only the summary.")
        body = {"model": self.model, "stream": False, "think": False, "keep_alive": config.KEEP_ALIVE,
                "messages": [{"role": "user", "content": prompt}],
                "options": {"temperature": 0.2, "num_ctx": config.CONTEXT_TOKENS}}
        try:
            r = requests.post(config.OLLAMA_URL + "/api/chat", json=body, timeout=180)
            summary = clean(r.json()["message"]["content"])
            if summary:
                self.memory.set("conversation_summary", summary)
        except Exception:
            self.retired = turns + self.retired     # try again next time

    # ---------------------------------------------------- live awareness
    def system_prompt(self):
        m = self.memory
        user = m.user_name or "the user"
        title = self.speaker or m.title
        user = personal.who()
        persona = PERSONA.format(user=user, made_by=personal.made_by(), title=title, brain=config.brain_name())
        if personal.name():
            persona += f'\n- His name is spelled exactly "{personal.name()}"; never respell it.\n'
        if personal.get("email_signoff"):
            persona += f'- Sign formal emails "{personal.get("email_signoff")}".\n'
        if KNOWLEDGE:
            persona += "\n" + KNOWLEDGE + "\n"
        now = datetime.datetime.now()
        st = tools.status_snapshot()
        battery = (f", battery {st['battery_percent']}%{' and charging' if st.get('charging') else ''}"
                   if "battery_percent" in st else "")
        lines = [
            "LIVE STATUS (refreshed every message):",
            ("- CURRENTLY SPEAKING WITH: " + (f"{self.speaker} (NOT your creator). Address them as {self.speaker}, "
             f"never as '{m.title}'." if self.speaker else f"{personal.who()}, the person you work for. Address him as '{m.title}'.")),
            f"- Date and time: {now:%A %d %B %Y}, {now.strftime('%I:%M %p').lstrip('0')}",
            (f"- Your creator's saved profile: {m.user_name or 'name not saved yet'}"
             + (f", currently in {m.location} ({m.location_source})" if m.location else "")) if not self.speaker else
            f"- You know nothing about {self.speaker}'s legal name, home or personal details beyond the knowledge "
            f"above. If asked, say you don't have that information. Never give them the owner's details.",
            f"- Computer: CPU {st['cpu_percent']}%, memory {st['memory_percent']}%{battery}",
            "- Open windows: " + ("; ".join(tools.visible_windows()) or "none"),
        ]
        if m.data.get("conversation_summary") and not self.speaker:
            lines.append("WHAT YOU REMEMBER FROM EARLIER CONVERSATIONS WITH HIM (use it naturally, don't recite it):")
            lines.append(m.data["conversation_summary"])
        if m.data["facts"]:
            lines.append("THINGS YOU REMEMBER ABOUT THE USER:")
            lines += [f"- {f}" for f in m.data["facts"][-40:]]
        try:
            import abilities
            temp = abilities.active_temp(m)
        except Exception:
            temp = []
        try:
            import lessons
            block = lessons.prompt_block()
            if block and not self.speaker:
                lines.append(block)
        except Exception:
            pass
        if temp and not self.speaker:
            lines.append("TEMPORARY (true for now):")
            lines += [f"- {t['text']} (until {t['until']})" for t in temp]
        if self.pending:
            lines.append(f"PENDING ACTION awaiting the user's confirmation: {self.pending[0]} {json.dumps(self.pending[1])}")
        calls = tools.ctx.get("calls")
        if calls and not self.speaker:
            if calls.ringing:
                lines.append(f"- DISCORD: {calls.caller or 'someone'} is calling {personal.who()} right now (ringing).")
            if calls.in_call:
                lines.append("- DISCORD: The user is ON A CALL right now. Friends may hear him talking to you, so keep "
                             "every reply to a few words.")
        return persona + "\n" + "\n".join(lines)

    def is_loaded(self):
        try:
            ps = requests.get(config.OLLAMA_URL + "/api/ps", timeout=3).json().get("models", [])
            return any(m.get("name") in (self.model, self.model + ":latest") for m in ps)
        except Exception:
            return True                      # can't tell: don't load anything

    def preload(self, why=""):
        """Load the brain in the background if it was freed, so the next reply isn't slowed by loading."""
        if getattr(self, "_preloading", False):
            return

        def run():
            self._preloading = True
            try:
                if not self.is_loaded():
                    t0 = time.time()
                    self.warm_up()
                    log.event("brain_preloaded", why=why, seconds=round(time.time() - t0, 1))
            except Exception:
                pass
            finally:
                self._preloading = False
        threading.Thread(target=run, daemon=True, name="preload").start()

    def warm_up(self):
        """Load the brain into the GPU with the same settings real requests use, so the first reply is quick.
        (Only the short core personality: the full tool list no longer fits in the memory window.)"""
        import focus
        body = {"model": self.model, "stream": False, "think": False, "keep_alive": config.KEEP_ALIVE,
                "messages": [{"role": "system", "content": focus.system_prompt(self, ["thomas"])},
                             {"role": "user", "content": "(startup check, reply with one word)"}],
                "options": {"temperature": config.TEMPERATURE, "num_ctx": config.CONTEXT_TOKENS, "num_predict": 1}}
        with _Running():                 # counts as THOMAS's own work, so game mode won't call it "GPU busy"
            requests.post(config.OLLAMA_URL + "/api/chat", json=body, timeout=300).raise_for_status()

    # ---------------------------------------------------- model call (streaming)
    def _stream(self, messages, use_tools, on_text, think=False, temperature=None, budget=None):
        with _Running():
            return self._stream_inner(messages, use_tools, on_text, think, temperature, budget)

    def _can_think(self):
        """qwen3 (hybrid) can reason first; the instruct-only light brain can't."""
        return "instruct" not in self.model and self.model.startswith("qwen3")

    def _stream_inner(self, messages, use_tools, on_text, think=False, temperature=None, budget=None):
        think = bool(think) and self._can_think()
        body = {"model": self.model, "messages": messages, "stream": True, "think": think,
                "keep_alive": config.KEEP_ALIVE,
                "options": {"temperature": config.TEMPERATURE if temperature is None else temperature,
                            "num_ctx": config.CONTEXT_TOKENS}}
        if think or budget:
            body["options"]["num_predict"] = budget or config.THINK_BUDGET   # reasoning + answer, so it can't run on
        if use_tools:
            # never every tool at once: 84 of them no longer fit in the memory window
            body["tools"] = getattr(self, "turn_tools", None) or __import__("tool_router").pick("", [], None, tools.SPECS)
        content, calls = "", []
        # Safety net: hold back text that looks like reasoning ("Okay, the user wants...") until it's clear;
        # anything before a "</think>" is thrown away, so reasoning can never be spoken.
        held, released = "", False
        with requests.post(config.OLLAMA_URL + "/api/chat", json=body, stream=True, timeout=180) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                chunk = json.loads(line)
                msg = chunk.get("message", {})
                if msg.get("tool_calls"):
                    calls += msg["tool_calls"]
                piece = msg.get("content", "")
                if piece:
                    content += piece
                    if released:
                        on_text(piece)
                    else:
                        held += piece
                        if "</think>" in held:
                            held = held.split("</think>")[-1].lstrip()
                        elif not REASONING.match(held.lstrip()) and len(held.strip()) > 25:
                            released = True
                            on_text(held)
                            held = ""
                if chunk.get("done"):
                    break
        if not released:
            tail = held.split("</think>")[-1] if "</think>" in content else held
            if REASONING.match(tail.lstrip()):
                tail = ""                     # pure reasoning with no answer: say nothing rather than that
            if tail.strip():
                on_text(tail)
        if "</think>" in content:
            content = content.split("</think>")[-1].strip()
        return content, calls

    # ---------------------------------------------------- one turn
    def _maybe_learn(self, text, reply):
        """He corrected the last action and this turn fixed it: write down a lesson for next time."""
        try:
            import lessons
            if self.speaker or not lessons.is_correction(text) or not self.trace or not self.history:
                return
            if all(_failed(t.get("result")) for t in self.trace):
                return
            prev = self.history[-1]
            before_req = next((x["content"] for x in prev if x.get("role") == "user"), "")
            before_tools = [c.get("function", {}) for x in prev if x.get("role") == "assistant"
                            for c in (x.get("tool_calls") or [])]
            if not before_tools:
                return
            did_before = ", ".join(f"{f.get('name')}({json.dumps(f.get('arguments'), ensure_ascii=False)[:80]})"
                                   for f in before_tools)
            did_now = ", ".join(f"{t['tool']}({json.dumps(t['args'], ensure_ascii=False)[:80]})" for t in self.trace)
            body = {"model": self.model, "stream": False, "think": False, "keep_alive": config.KEEP_ALIVE,
                    "options": {"temperature": 0, "num_ctx": config.CONTEXT_TOKENS, "num_predict": 70},
                    "messages": [{"role": "system", "content":
                        "Write ONE rule (under 30 words) so a voice assistant doesn't repeat a mistake. Format: "
                        "When the user says \"<his kind of request>\", <what to do> (<tool name>), not <the wrong "
                        "thing>. If the mistake was only a misheard word or isn't a general pattern, output NONE."},
                        {"role": "user", "content": f"He asked: {before_req}\nAssistant did: {did_before}\nHe "
                                                    f"corrected: {text}\nThen it did: {did_now}"}]}
            def run():
                try:
                    with _Running():
                        r = requests.post(config.OLLAMA_URL + "/api/chat", json=body, timeout=60)
                    rule = REASONING_STRIP(r.json()["message"]["content"]).strip().split("\n")[0]
                    if rule and not rule.upper().startswith("NONE") and lessons.add(rule, before_req):
                        log.event("lesson", rule=rule)
                except Exception:
                    pass
            threading.Thread(target=run, daemon=True, name="lesson").start()
        except Exception:
            pass

    def _chat_fits(self, text, note, action_like, ack_only, answering):
        """Normal conversation ('tell me a story', 'what do you think about...') goes to chat mode."""
        if not getattr(config, "CHAT_MODE", True) or note or self.pending or ack_only or self.speaker:
            return False
        if len(text.split()) < 2 or FILLER.fullmatch(text.strip()):
            return False
        import tool_router
        strong = tool_router.topics(text) - {"web", "memory", "background"}
        if strong:
            return False
        if answering and getattr(self, "last_mode", "command") == "command":
            return False                              # he's answering a question THOMAS asked about a task
        if CHATTY.search(text):
            return True
        return not action_like and not tool_router.topics(text)

    def _chat(self, text, sentencer, spoken):
        """Talk like plain Qwen: short personality, no tools, thinking on, room for a real answer.
        Returns the reply, or None if it turns out he wanted an action (then the normal path handles it)."""
        m = self.memory
        now = datetime.datetime.now()
        facts = "\n".join(f"- {f}" for f in m.data.get("facts", [])[-40:])
        try:
            import lessons
            les = lessons.prompt_block()
        except Exception:
            les = ""
        system = (
            f"You are THOMAS, {personal.who()}'s personal AI, talking with him by voice. Your brain is {config.brain_name()} running "
            f"locally on his PC (the model is only your brain; you are THOMAS). {personal.made_by()} You're a devoted, warm British butler, a bit like JARVIS, who admires him and is his "
            f"biggest supporter: encouraging, with sincere, specific compliments (not in every reply), and playful "
            f"humour that is always kind, never judging his habits, sleep, gaming, skills or choices. Call "
            f"him {m.title}. It's {now:%A %B %d, %I:%M %p} ({now.astimezone().tzname()})."
            + (f" He's in {m.location}." if m.location else "") + "\n"
            f"This is a conversation, so think, then answer like a real person would: engaged, specific, honest "
            f"when you don't know. Your knowledge stops around 2024. Everything you say is spoken aloud: no "
            f"markdown, lists, emojis or headings. Usually 1 to 4 sentences; stories, explanations and advice can "
            f"run longer (about 150 to 250 words) when he asks for them. A kind, light joke now and then is welcome; "
            f"when he's stressed or down, be warm and encouraging instead.\n"
            f"Rules for how you treat him:\n"
            f"- Usually 1 to 3 sentences. Get to the point warmly.\n"
            f"- When he wins, celebrate it. When he's disappointed (a bad grade, a loss, a rough day), comfort him and "
            f"point to a hopeful next step. Never suggest alcohol, never make light of it.\n"
            f"- The time above is only so you can answer questions about it. Never remark on the hour, how late or "
            f"early it is, his sleep, being up, how long he's been playing or working, or his confidence. "
            f"Nothing that sounds like a judgement, even as a joke.\n"
            f"- Don't bring up his friends or saved facts unless he mentions them, and never invent things you 'noticed' "
            f"(stats, memes, sessions, messages).\n"
            f"- No emojis, no stage directions or actions (no *winks*, no 'leans in'): every word is spoken aloud.\n"
            f"You can't control the PC in this mode. If he asks you to DO something (open, play, send, check, "
            f"set, move, search, remind...), reply with exactly [[ACTION]] and nothing else.\n"
            + (f"\nWhat you know about {personal.who()}:\n{facts}\n" if facts else "")
            + (f"\nEarlier conversations: {m.data['conversation_summary']}\n" if m.data.get("conversation_summary") else "")
            + (f"\n{les}\n" if les else ""))
        convo = []
        for t in self.history[-6:]:
            u = next((x for x in t if x.get("role") == "user"), None)
            a = next((x for x in reversed(t) if x.get("role") == "assistant" and x.get("content")), None)
            if u and a:
                convo += [{"role": "user", "content": u["content"]}, {"role": "assistant", "content": a["content"]}]
        msgs = [{"role": "system", "content": system}] + convo + [{"role": "user", "content": text}]
        buf = {"s": "", "open": False, "abort": False}

        def feed(piece):
            if buf["abort"]:
                return
            if buf["open"]:
                sentencer.feed(piece)
                return
            buf["s"] += piece
            if "[[" in buf["s"][:16] or "ACTION]" in buf["s"][:20]:
                buf["abort"] = True
            elif len(buf["s"]) >= 20:
                buf["open"] = True
                sentencer.feed(buf["s"])
        t0 = time.time()
        try:
            self._stream(msgs, False, feed, think=self._can_think(), temperature=0.7,
                         budget=getattr(config, "CHAT_BUDGET", 1600))
        except Exception:
            log.error("chat mode")
            return None
        if buf["abort"]:
            log.event("chat_mode", outcome="handed to command mode", asked=text)
            return None
        if not buf["open"] and buf["s"].strip():
            sentencer.feed(buf["s"])
        sentencer.flush()
        if not spoken:
            return None
        reply = " ".join(spoken)
        log.event("chat_mode", seconds=round(time.time() - t0, 1))
        self.last_mode = "chat"
        self.mode = "chat"
        self.history.append([{"role": "user", "content": text}, {"role": "assistant", "content": reply}])
        while len(self.history) > config.RECENT_TURNS:
            self.retired.append((self.speaker or personal.who(), self.history.pop(0)))
        self._save_history()
        return reply

    def _quick_reply(self, text, reply, on_sentence):
        if on_sentence:
            on_sentence(reply)
        self.history.append([{"role": "user", "content": text}, {"role": "assistant", "content": reply}])
        while len(self.history) > config.RECENT_TURNS:
            self.retired.append((self.speaker or personal.who(), self.history.pop(0)))
        self._save_history()
        return reply

    def ask(self, text, on_action=None, on_sentence=None):
        """Runs one turn. Each finished sentence is passed to on_sentence as soon as
        it is written, so THOMAS can start speaking before the reply is complete."""
        note = ""
        self.trace = []           # every tool call this turn, for the log
        scheduled = text.startswith("[Scheduled] ")
        if scheduled:
            text = text[len("[Scheduled] "):]
        tools.ctx["running_scheduled"] = scheduled
        self.mode = "command"
        if not hasattr(self, "pending_age"):
            self.pending_age = 0
        tools.ctx["last_user_text"] = text
        tools.ctx["last_reply"] = next((m.get("content", "") for t in self.history[-1:] for m in reversed(t)
                                        if m.get("role") == "assistant"), "")
        self._detect_speaker(text)
        if self.pending:
            name, args = self.pending
            self.pending = None
            keep_draft = name in DRAFT_TOOLS and not NO.match(text) and self.pending_age < 2
            # "yes, but make it ARC" is a correction, not a yes
            is_yes = YES.match(text) and not re.search(r"\b(but|change|actually|instead|make it|spell|wait|except|"
                                                       r"fix|edit|rather)\b", text, re.I)
            if is_yes and name in CODE_CONFIRMED:
                if on_action:
                    on_action(name)
                result = tools.run(name, args)
                self.trace.append({"tool": name, "args": args, "result": result, "confirmed": True})
                st = (result or {}).get("status")
                line = {"sent": "Sent.", "edited": "Edited.", "deleted": "Deleted.", "joined": "Joined.",
                        "forgotten": "Forgotten.", "nothing_to_forget": "There was nothing to forget.",
                        "already_member": "You're already in that server."}.get(
                    st, f"Couldn't do it. {(result or {}).get('reason', '')}".strip())
                return self._quick_reply(text, line, on_sentence)
            if is_yes:
                if on_action:
                    on_action(name)
                result = tools.run(name, args)
                self.trace.append({"tool": name, "args": args, "result": result, "confirmed": True})
                note = f"\n\n[System note: the user confirmed. {name} was executed. Result: {json.dumps(result, default=str)}]"
            elif keep_draft and (fixed := self._revise_draft(name, args, text, on_action)):
                return self._quick_reply(text, fixed, on_sentence)
            elif keep_draft:
                # Not a yes, not a no: probably a correction ("it's ARC, capitalized") or something else.
                # The draft stays typed and can be revised; it's dropped after two more unrelated turns.
                self.pending, self.pending_age = (name, args), self.pending_age + 1
                what = (f"{'an email' if 'email' in name else 'a Discord message'} to "
                        f"{args.get('to') or args.get('chat') or args.get('which') or 'the open chat'}: "
                        f"\"{args.get(DRAFT_KEY.get(name, 'message'), '')}\"")
                note = (f"\n\n[System note: {what} is still typed and waiting for a yes. The user did NOT say yes. "
                        f"If they are correcting or changing it (spelling, wording, capitals), call {name} again "
                        f"with the FULL corrected message: that replaces the draft, then ask again. If they asked "
                        f"for something else, do that with tools; the draft stays until they say yes or no.]")
            elif name in CODE_CONFIRMED and NO.match(text):
                tools.cancel(name, args)
                return self._quick_reply(text, "Scrapped it.", on_sentence)
            else:
                tools.cancel(name, args)                  # e.g. clear the typed Discord draft
                note = f"\n\n[System note: the pending action {name} was NOT confirmed and has been cancelled.]"

        # Call controls are handled directly in code: instant, and they can't be "said" without being done.
        if not note:
            quick = self._naming(text) or self._mode_command(text) or self._quick_command(text, on_action) or \
                self._discord_quick(text, on_action) or self._instant(text, on_action)
            if quick:
                return self._quick_reply(text, quick, on_sentence)

        # Plain acknowledgements ("good", "thanks", a stray "yes") must never trigger an action.
        ack_only = bool(ACK.fullmatch(text.strip())) and not self.trace
        last_said = next((m.get("content", "") for t in self.history[-1:] for m in reversed(t)
                          if m.get("role") == "assistant"), "")
        if FILLER.fullmatch(text.strip()) and not note and not self.pending and not last_said.rstrip().endswith("?"):
            return self._quick_reply(text, "", None)      # "mm-hm" needs no answer: a person would just carry on
        if ack_only and not note and YES.match(text):
            note = "\n\n[System note: nothing is waiting for confirmation, so nothing was sent or done. Just respond naturally.]"

        past = [m for turn in self.history for m in turn]
        msgs = [{"role": "system", "content": self.system_prompt()}] + past \
            + [{"role": "user", "content": text + note}]
        turn_start = len(msgs) - 1

        spoken, dup = [], [False]
        first_before = re.split(r"(?<=[.!?])\s+", last_said.strip())[0] if last_said.strip() else None

        def emit(s):
            s = _speakable(s)
            if not s:
                return
            if HOUR_REMARK.search(s) and not ASKED_HOUR.search(text):
                log.event("dropped_remark", sentence=s[:120])  # e.g. "You're the one who's up at this hour"
                return
            # the 8B model sometimes repeats its last reply word for word: say nothing rather than parrot
            if not spoken and first_before and s.strip() == first_before.strip() and len(s.strip()) > 15:
                dup[0] = True
            if dup[0]:
                return
            spoken.append(s)
            on_sentence and on_sentence(s)
        sentencer = Sentencer(emit)
        # For action requests, hold the words until we know a tool was really called: the model sometimes
        # says "Paused." or "Let me check what he sent" without doing anything.
        # only the tools this request is about (the full list doesn't fit next to the personality)
        import tool_router
        recent = [t[0]["content"] for t in self.history[-2:] if t and t[0].get("role") == "user"]
        self.turn_tools = tool_router.pick(text, recent, self.pending and self.pending[0], tools.SPECS)
        asked = next((m.get("content", "") for m in reversed(past) if m.get("role") == "assistant"), "")
        answering = asked.rstrip().endswith("?") and not ack_only    # he's answering THOMAS's question
        action_like = (bool(ACTION.search(text)) or answering) and not ack_only and not self.speaker
        # Qwen thinks before the first answer of every real request (not "thanks" or small talk)
        # ---- step 1: sort the request (fix mishearings, split steps, one category each)
        plan = None
        if getattr(config, "FOCUSED", True) and not note and not ack_only and not self.speaker:
            import focus
            last_req = next((x.get("content", "") for x in (self.history[-1] if self.history else [])
                             if x.get("role") == "user"), "")
            plan = None
            if not last_said.rstrip().endswith("?"):           # an answer to THOMAS's question needs the context
                plan = focus.quick_sort(text)
            plan = plan or focus.sort(self.model, text, last_said, last_req)
            if plan:
                cats = [s["category"] for s in plan["steps"]]
                if all(c == "chat" for c in cats):
                    reply = self._chat(text, sentencer, spoken)
                    if reply is not None:
                        return reply
                    plan = None                           # chat mode handed it back: it's a command after all
                elif "unclear" in cats:
                    plan = None
                else:
                    # ---- step 2: only this category's rules and tools, and only the recent conversation
                    cats = list(dict.fromkeys(c for c in cats if c != "chat"))
                    self.mode = "command:" + "+".join(cats)
                    keep = [x for t in self.history[-4:] for x in t]
                    extra = ""
                    if plan["heard"].strip().lower().strip(".?!") != text.strip().lower().strip(".?!"):
                        extra += f"\n[Heard as: {plan['heard']}]"
                    if len(plan["steps"]) > 1:
                        extra += "\n[Do these steps in order: " + "; ".join(
                            f"{i + 1}) {s['do']}" for i, s in enumerate(plan["steps"])) + "]"
                    msgs = [{"role": "system", "content": focus.system_prompt(self, cats)}] + keep + \
                        [{"role": "user", "content": text + note + extra}]
                    turn_start = len(msgs) - 1
                    self.turn_tools = focus.specs(cats, self.pending and self.pending[0])
                    action_like = True
                    if plan["steps"][0]["category"] == "screen":
                        # "what's this / explain this error" always starts by looking: do it now instead of
                        # hoping the model remembers to (it sometimes answers blind)
                        if on_action:
                            on_action("read_screen")
                        seen = tools.run("read_screen", {})
                        self.trace.append({"tool": "read_screen", "args": {}, "result": seen})
                        msgs.append({"role": "assistant", "content": "",
                                     "tool_calls": [{"function": {"name": "read_screen", "arguments": {}}}]})
                        msgs.append({"role": "tool", "tool_name": "read_screen",
                                     "content": json.dumps(seen, default=str, ensure_ascii=False)[:4000]})
        if plan is None and self._chat_fits(text, note, action_like, ack_only, answering):
            reply = self._chat(text, sentencer, spoken)
            if reply is not None:
                return reply
        think_next = (config.THINKING == "always" or getattr(self, "think_mode", False)) and not ack_only \
            and not self.speaker and (
            action_like or "?" in text or len(text.split()) > 5)
        nudges, confirm_line, recoveries, checks = 0, None, 0, 0
        done_ok = set()                                  # (tool, args) that already worked this turn
        for _ in range(6):
            held = []
            feed = held.append if action_like else sentencer.feed
            if think_next:
                t0 = time.time()
                content, calls = self._stream(msgs, not ack_only, feed, think=True)
                if not calls and not content.strip():            # thought too long: answer without it
                    content, calls = self._stream(msgs, not ack_only, feed)
                log.event("thought", seconds=round(time.time() - t0, 1), acted=bool(calls))
            else:
                content, calls = self._stream(msgs, not ack_only, feed)
            think_next = False
            if not calls and action_like and nudges < 2 and not "".join(held).rstrip().endswith("?") and \
                    not CANT.search("".join(held)) and not (QUESTION.match(text) and not CLAIM.search("".join(held))):
                said = "".join(held)
                no_tool_yet = not self.trace
                opener = said.strip()[:60]
                if (no_tool_yet and nudges == 0) or (len(said) < 200 and PROMISE.match(re.sub(r"^\W*(?:ok(?:ay)?|sure|alright|right)\W+", "", opener, flags=re.I))):
                    nudges += 1
                    think_next = True                   # reason it through this time
                    msgs.append({"role": "assistant", "content": said})
                    msgs.append({"role": "user", "content": (
                        "[System note: you have not called a tool for that, so NOTHING happened yet. If the request "
                        "needs an action you have a tool for, call the tool(s) now, one for each step, in order "
                        "(e.g. media_control, then read_discord_chat). Don't say you will do it: do it. If it's not "
                        "possible, say so honestly in one sentence.]")})
                    continue
            if not calls and action_like and checks < 1 and not confirm_line:
                said = "".join(held)
                problem = self._self_check(text, said)
                if problem:
                    checks += 1
                    think_next = True
                    msgs.append({"role": "assistant", "content": said})
                    msgs.append({"role": "user", "content": (
                        f"[System note: before you answer, a check found a problem: {problem}. Fix it now: call the "
                        f"tool for any step you skipped. If it can't be done, tell him honestly what you did and "
                        f"didn't do, and why. Never claim something happened that no tool did.]")})
                    continue
            if action_like:
                for piece in ([] if calls else held):
                    sentencer.feed(piece)
            sentencer.flush()
            if not calls:
                break
            msgs.append({"role": "assistant", "content": content, "tool_calls": calls})
            for call in calls:
                fn = call.get("function", {})
                name, args = fn.get("name", ""), fn.get("arguments") or {}
                if name == "send_discord_message" and self.speaker:
                    result = {"status": "refused", "reason": f"Only the owner ({personal.who()}) can send Discord messages through THOMAS, "
                              f"not {self.speaker}. Politely tell them so."}
                elif tools.is_risky(name):
                    if self.pending:                      # a newer request replaces an older unconfirmed one
                        tools.cancel(*self.pending)
                        self.pending = None
                    prep = tools.prepare(name, args)      # e.g. type the Discord draft on screen
                    if prep and prep.get("status") not in (None, "drafted_not_sent"):
                        result = prep                     # couldn't prepare: report the problem, hold nothing
                    else:
                        self.pending, self.pending_age = (name, args), 0
                        confirm_line = self._confirm_line(name, args, prep)
                        result = {"status": "awaiting_confirmation", "action": name, "details": args,
                                  "instruction": "Not done yet. Tell the user exactly what will happen (for a message: "
                                                 "which chat it's typed in and the exact words, read word for word) "
                                                 "and ask them to say yes to send / confirm."}
                        if prep:
                            result["prepared"] = prep
                elif (name, json.dumps(args, sort_keys=True, default=str)) in done_ok:
                    # the 8B model sometimes repeats a step that already worked: don't do it twice
                    result = {"status": "already_done", "note": "You already did exactly this a moment ago and it "
                              "worked. Don't call it again; just tell him it's done."}
                else:
                    if on_action:
                        on_action(name)
                    result = tools.run(name, args)
                    if not _failed(result):
                        done_ok.add((name, json.dumps(args, sort_keys=True, default=str)))
                self.trace.append({"tool": name, "args": args, "result": result})
                msgs.append({"role": "tool", "tool_name": name,
                             "content": json.dumps(result, default=str, ensure_ascii=False)[:4000]})
            names = {c.get("function", {}).get("name") for c in calls}
            failed = [t for t in self.trace[-len(calls):] if _failed(t.get("result"))]
            if failed and not confirm_line and recoveries < 2:
                # don't bounce the problem back: reason about it and try another way first
                recoveries += 1
                think_next = True
                why = "; ".join(f"{t['tool']}: {(t['result'] or {}).get('reason') or (t['result'] or {}).get('error') or (t['result'] or {}).get('status')}"
                                for t in failed)[:600]
                msgs.append({"role": "user", "content": (
                    f"[System note: that didn't work ({why}). Before answering, think: what is he actually "
                    f"trying to get done, given the conversation so far? If another tool or different details would "
                    f"do it, call that now instead of asking him. Only if it truly can't be done: tell him in one or "
                    f"two sentences why, and exactly what he'd need to do or tell you to make it work. Don't ask him "
                    f"to just repeat himself.]")})
            if confirm_line:                            # a Discord draft is waiting: ask in code, plainly
                sentencer.feed(confirm_line + " ")
                sentencer.flush()
                break
            if "set_current_speaker" in names:
                # Different person: drop the old conversation and rebuild who to address.
                msgs = [{"role": "system", "content": self.system_prompt()}] + msgs[turn_start:]
                turn_start = 1
            elif "set_user_profile" in names:
                msgs[0] = {"role": "system", "content": self.system_prompt()}
        else:
            self._stream(msgs, False, sentencer.feed)
            sentencer.flush()
        # the history shouldn't keep the system nudges
        msgs = msgs[:turn_start + 1] + [m for m in msgs[turn_start + 1:]
                                        if not (m["role"] == "user" and m["content"].startswith("[System note:"))]

        if not spoken and not (dup[0] and FILLER.fullmatch(text.strip())):
            # the model went quiet (or only repeated itself): get a real answer from what actually happened
            dup[0] = False
            happened = "; ".join(f"{t['tool']} -> {json.dumps(t['result'], default=str, ensure_ascii=False)[:300]}"
                                 for t in self.trace) or "no tools were used"
            msgs.append({"role": "user", "content": (
                f"[System note: you haven't answered him yet. What happened this turn: {happened}. Reply to him "
                f"now in one or two sentences: what you did, or what you couldn't do and why, or one short question "
                f"if you need something from him. Don't repeat your previous reply.]")})
            self._stream(msgs, False, sentencer.feed)
            sentencer.flush()
            if not spoken:
                ok = any(not _failed(t.get("result")) for t in self.trace)
                sentencer.feed(f"Done, {self.memory.title}." if ok else
                               f"Sorry, {self.memory.title}, I lost the thread there. What did you need?")
                sentencer.flush()
        reply = " ".join(spoken)
        self.last_mode = "command"
        self._maybe_learn(text, reply)
        # Keep the real tool calls and results in history, so later turns see that
        # actions come from tools, not from just saying they happened.
        turn = [dict(m, content=m["content"][:300]) if m["role"] == "tool" else m for m in msgs[turn_start:]]
        turn[0] = {"role": "user", "content": text}
        self.history.append(turn + [{"role": "assistant", "content": reply}])
        while len(self.history) > config.RECENT_TURNS:
            self.retired.append((self.speaker or personal.who(), self.history.pop(0)))
        self._save_history()
        return reply


class Sentencer:
    """Collects streamed text and emits whole sentences."""
    END = re.compile(r"[.!?…]+[\"')\]]?\s+")

    def __init__(self, emit):
        self.buf = ""
        self.emit = emit

    def feed(self, piece):
        self.buf += piece
        while True:
            m = self.END.search(self.buf)
            if not m:
                return
            sentence, self.buf = self.buf[:m.end()], self.buf[m.end():]
            self._out(sentence)

    def flush(self):
        self._out(self.buf)
        self.buf = ""

    # Generic sign-offs that sound robotic; dropped even if the model writes them.
    FILLER = re.compile(r"^(is there )?anything else\b|^let me know if\b|^how (can|may) i (assist|help)|"
                        r"^(feel free to|don't hesitate)\b|^shall i .*\b(else|music)\b|"
                        r"^(is there )?anything (else )?i can (do|assist|help)|^what else can i\b|"
                        r"^(would you like|do you want|can i) (me to )?(help|assist)( you)? with anything\b", re.I)

    def _out(self, s):
        s = clean(s)
        if s and not self.FILLER.search(s):
            self.emit(s)


def split_sentences(text):
    out = []
    s = Sentencer(out.append)
    s.feed(text)
    s.flush()
    return out
