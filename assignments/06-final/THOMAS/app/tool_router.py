"""Picks which tools to show the model for each request. The full list (60 tools) plus THOMAS's personality
doesn't fit in the brain's memory window, and a smaller list also makes the 8B model choose better and reply
faster. A small core set is always included; topic groups are added when the request (or the last couple of
turns) mentions them."""
import re

CORE = {"open_app", "close_app", "media_control", "set_reminder", "remember", "look_up", "research_web",
        "move_thomas", "get_weather", "set_volume", "find_files", "start_background_task", "run_routine"}

def _people():
    """The user's Discord friends and chats (personal.json) also mean 'this is about Discord'."""
    import re as _re
    import personal
    names = set(personal.get("discord_names")) | set(personal.get("friends")) | set(personal.get("discord_aliases"))
    try:
        import more_abilities
        names |= {c.lower() for c in more_abilities._state().get("discord_chats", [])}
    except Exception:
        pass
    words = sorted({_re.escape(n.lower()) for n in names if len(n) > 1}, key=len, reverse=True)
    return ("|" + "|".join(rf"\b{w}\b" for w in words)) if words else ""


_PEOPLE = _people()

GROUPS = {
    "discord": (r"discord|text|messag|\bdm\b|reply|respond|tell (?!me)|chat|call|mute|hang up|pick up|answer|"
                r"decline|join|server|invite|group|edit my|delete my|unsend|send" + _PEOPLE,
                {"send_discord_message", "read_discord_chat", "open_discord_chat", "edit_last_discord_message",
                 "delete_last_discord_message", "answer_discord_call", "decline_discord_call", "hang_up_discord_call",
                 "discord_mute", "call_on_discord", "join_discord_server", "open_discord_server"}),
    "music": (r"play|song|music|playlist|what'?s playing|anything playing|full ?screen|captions?|subtitles?|"
              r"theat(er|re)|speed|faster|slower|video|youtube|pause|skip|resume|next|previous|track|album|artist|spotify|"
              r"middle|halfway|forward|rewind|seek|go back|start (?:it )?over|watch|creator|channel|youtuber|"
              r"\d+:\d\d|seconds?|minutes?",
              {"play_music", "play_my_playlist", "play_youtube_video", "media_control", "seek_video", "video_control",
               "media_status", "add_song_to_playlist", "show_browser_tab", "set_audio_output"}),
    "files": (r"file|folder|document|\bdoc\b|pdf|note|download|desktop|project|read|write|save|open|tidy|organi[sz]e|"
              r"clean up|sort|script|essay|draft|where'?s my|find",
              {"find_files", "read_file", "open_file", "create_file", "add_to_file", "tidy_folder", "open_folder",
               "watch_folder", "stop_watching_folder", "read_clipboard"}),
    "schedule": (r"remind|schedul|every|timer|routine|alert|tell me when|let me know|notify|watch|minutes?|hours?|"
                 r"tomorrow|tonight|morning|\bat \d|o'?clock|when i say|cancel",
                 {"set_reminder", "list_reminders", "cancel_reminder", "create_routine", "run_routine", "list_routines",
                  "delete_routine", "add_alert", "list_alerts", "remove_alert", "watch_folder", "stop_watching_folder"}),
    "system": (r"\bpc\b|computer|laptop|cpu|gpu|ram|memory use|temp|hot|slow|lag|battery|disk|storage|space|lock|"
               r"sleep|awake|shut ?down|restart|reboot|volume|loud|quiet|status|performance|fps|running|desktop|"
               r"speaker|headphone|headset|quadcast|output|sound through|audio|click|press|hit |button|popup|pop-up|"
               r"dialog|close|explorer",
               {"diagnose_computer", "get_system_status", "lock_computer", "sleep_computer", "shutdown_computer",
                "restart_computer", "set_volume", "close_app", "keep_awake", "switch_desktop", "set_audio_output",
                "click_on_screen"}),
    "web": (r"news|headline|price|stock|crypto|bitcoin|search|research|look into|look up|weather|website|\.com|"
            r"who is|what is|when (is|does|did)|how (do|to|much)|latest|release|compare|best|review",
            {"research_web", "get_news", "get_stock_price", "look_up", "web_search", "open_website", "get_weather",
             "show_browser_tab"}),
    "screen": (r"screen|tab|bring (me )?(back|up)|show me|take me|go to|open (up )?(youtube|gmail|reddit|twitch|netflix)|"
               r"website|\.com|site",
               {"show_browser_tab", "open_website", "click_on_screen", "switch_desktop"}),
    "memory": (r"remember|forget|memory|memories|lesson|learn|went wrong|self.?check|self.?review|how did you do|mistake|call me|my name|i live|what do you know|about me|for now|this week",
               {"remember", "forget", "set_user_profile", "list_memories", "remember_for", "open_memory_file",
                "list_lessons", "forget_lesson", "self_review"}),
    "email": (r"e-?mails?|gmail|inbox|\bmail\b|unread|subject|reply to (?:that|the|his|her)|draft|google",
              {"check_email", "read_email", "send_email", "reply_email", "save_email_draft", "connect_google",
               "google_setup_guide"}),
    "calendar": (r"calendar|birthday|bday|anniversary|holiday|vacation|deadline|due date|schedule|meeting|event|appointment|agenda|what'?s on|am i free|busy|plans|class|"
                 r"tomorrow|this week|next week|monday|tuesday|wednesday|thursday|friday|saturday|sunday|google",
                 {"get_calendar", "add_calendar_event", "delete_calendar_event", "change_calendar_event",
                  "connect_google"}),
    "screen_read": (r"what'?s this|what am i looking at|on (my|the) screen|this (error|page|message|says)|"
                    r"explain this|summari[sz]e this|translate this|what does (this|it) say|help me with this",
                    {"read_screen", "look_up", "research_web"}),
    "background": (r"background|report|look into|while i|summary|summari[sz]e|task|gather|compile",
                   {"start_background_task", "background_task_status", "open_last_report"}),
}


def topics(text):
    """Topic groups the request itself (not earlier turns) is about."""
    t = text.lower()
    return {g for g, (pattern, _) in GROUPS.items() if re.search(pattern, t)}


MAX_TOOLS = 26        # more than this plus the long personality doesn't fit in the brain's memory window


def pick(text, recent=(), pending=None, all_specs=()):
    """Tool specs for this request. `recent`: earlier user messages (for follow-ups like 'do the same for him').
    Tools for what he said NOW come first; earlier turns only fill what room is left (capped at MAX_TOOLS)."""
    t = text.lower()
    emailish = re.search(r"\be-?mails?\b|gmail|inbox", t)
    ordered = list(CORE)

    def add_groups(probe):
        for group, (pattern, tools_in_group) in GROUPS.items():
            if group == "discord" and emailish and not re.search(r"discord", t):
                continue                      # "send an email to Sam" must not offer Discord messaging
            if re.search(pattern, probe):
                ordered.extend(sorted(tools_in_group))
    add_groups(t)
    add_groups(" ".join(recent).lower())
    if re.search(r"birthday|bday|anniversary", t) or (
            re.search(r"calendar|appointment", t) and not re.search(r"remind|tell me|let me know|alert", t)):
        ordered = [n for n in ordered if n != "set_reminder"]   # birthdays belong on the calendar
    names = list(dict.fromkeys(ordered))[:MAX_TOOLS]
    if pending and pending not in names:
        names.append(pending)
    keep = set(names)
    return [s for s in all_specs if s["function"]["name"] in keep]
