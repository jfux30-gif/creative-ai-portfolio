"""THOMAS uses YOUR Discord desktop app like you would: Ctrl+K to open a DM or group chat,
types the message, and only presses Enter after you say yes."""
import ctypes
import ctypes.wintypes as wt
import re
import subprocess
import time

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
NO_WINDOW = 0x08000000

VK_CONTROL, VK_MENU, VK_RETURN, VK_BACK = 0x11, 0x12, 0x0D, 0x08
_EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

# Other names the same person shows up as in Discord: personal.json "discord_aliases"
import personal  # noqa: E402
ALIASES = personal.get("discord_aliases")

# remembered between "draft" and "send"
_draft = {"hwnd": None, "title": None, "kind": None}


# ------------------------------------------------------------------ low-level helpers
def _press(*vks):
    for vk in vks:
        user32.keybd_event(vk, 0, 0, 0)
    for vk in reversed(vks):
        user32.keybd_event(vk, 0, 2, 0)


def _title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _find_window():
    found = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and _title(hwnd).endswith("Discord"):
            found.append(hwnd)
        return True

    user32.EnumWindows(_EnumProc(cb), 0)
    return found[0] if found else None


def _focus(hwnd):
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)                # restore if minimised
    _press(VK_MENU)                               # lets Windows hand focus to another app
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.35)
    return user32.GetForegroundWindow() == hwnd


def _set_clipboard(text):
    CF_UNICODETEXT, GMEM_MOVEABLE = 13, 0x0002
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    data = text.encode("utf-16-le") + b"\x00\x00"
    for _ in range(10):
        if user32.OpenClipboard(0):
            break
        time.sleep(0.05)
    else:
        raise RuntimeError("clipboard busy")
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        kernel32.GlobalUnlock(h)
        user32.SetClipboardData(CF_UNICODETEXT, h)
    finally:
        user32.CloseClipboard()


def _paste(text):
    _set_clipboard(text)
    time.sleep(0.05)
    _press(VK_CONTROL, ord("V"))


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _open_discord():
    hwnd = _find_window()
    if hwnd:
        return hwnd
    subprocess.Popen(["explorer.exe", r"shell:AppsFolder\com.squirrel.Discord.Discord"], creationflags=NO_WINDOW)
    for _ in range(40):                           # up to ~20 s for Discord to start
        time.sleep(0.5)
        hwnd = _find_window()
        if hwnd:
            time.sleep(1.5)                       # let it finish loading
            return hwnd
    return None


# ------------------------------------------------------------------ reading the screen (accessibility)
CURRENT_WORDS = {"", "current", "this", "this chat", "the chat", "here", "current chat", "open chat", "same chat",
                 "him", "her", "them", "it"}


def _auto():
    import uiautomation as auto
    return auto


def _chat_name(title):
    return re.sub(r"\s*[-|]\s*Discord$", "", title or "").strip()


def _resolve(to):
    """Friendly name -> what to search in Discord, plus every name that person may show up as."""
    import config
    import difflib
    names = {k.lower(): v for k, v in getattr(config, "DISCORD_NAMES", {}).items()}
    key = to.lower().strip()
    spelled = re.search(r"\s+with an? ([a-z])$", key)                  # "sam with an m" -> "sam"
    if spelled:
        key = key[:spelled.start()]
        if key and key[-1] in "szck" and key[-1] != spelled.group(1):
            key = key[:-1] + spelled.group(1)
        to = key
    bare = re.sub(r"^(the )?| (group )?(chat|gc|dm)$", "", key).strip()
    close = difflib.get_close_matches(bare, list(names), n=1, cutoff=0.75)
    search = names.get(key) or names.get(bare) or (names[close[0]] if close else None) or to
    known = {_norm(to), _norm(search)} | {_norm(a) for a in ALIASES.get(_norm(to), [])} \
        | {_norm(a) for a in ALIASES.get(_norm(search), [])}
    return search, {k for k in known if k}


def _is_chat(title, known):
    c = _norm(_chat_name(title).lstrip("@#"))
    return bool(c) and any(k in c or c in k for k in known)


def _text_of(ctrl, auto):
    parts = []
    for c, _ in auto.WalkControl(ctrl, includeTop=True, maxDepth=15):
        if "hiddenVisually" in (c.ClassName or ""):
            continue
        if c.ControlTypeName in ("TextControl", "HyperlinkControl") and c.Name:
            parts.append(c.Name)
        elif c.ControlTypeName == "ImageControl" and c.Name.startswith(":"):
            parts.append(c.Name)                    # emoji like :joy:
    text = re.sub(r"\s+", " ", " ".join(parts)).strip()
    return text or (ctrl.Name or "").strip()


def _message_list(win, auto):
    for _ in range(3):                              # first access switches Discord's accessibility on
        lst = win.ListControl(searchDepth=30, SubName="Messages in")
        if lst.Exists(1.5, 0.3):
            return lst
        time.sleep(0.8)
    return None


def _read(hwnd, count):
    auto = _auto()
    win = auto.ControlFromHandle(hwnd)
    lst = _message_list(win, auto)
    if not lst:
        return None
    partner = _norm(_chat_name(_title(hwnd)).lstrip("@"))
    is_dm = _chat_name(_title(hwnd)).startswith("@")
    # read a few extra older items so the first messages know who wrote them (Discord only shows the
    # author name on the first message of a run), then keep the newest `count`
    items = [c for c in lst.GetChildren() if c.ControlTypeName == "ListItemControl"][-(count + 15):]
    msgs, last_author = [], None
    for it in items:
        author, texts, reply, embed = None, [], None, None
        stack = []
        for ctrl, depth in auto.WalkControl(it, includeTop=False, maxDepth=25):
            cn = ctrl.ClassName or ""
            del stack[depth - 1:]
            stack.append(cn)
            anc = " ".join(stack[:-1])
            if "repliedTextContent_" in cn:
                reply = _text_of(ctrl, auto)
            elif "username_" in cn and "repliedMessage_" not in anc and not author:
                author = _text_of(ctrl, auto)
            elif "messageContent_" in cn and "repliedMessage_" not in anc:
                t = _text_of(ctrl, auto)
                if t:
                    texts.append(t)
            elif "embedTitle_" in cn and not embed:
                embed = _text_of(ctrl, auto)
        author = (author or last_author or "").lstrip("@")
        last_author = author or None
        if not texts and not embed:
            continue
        m = {"from": author or "unknown", "text": " ".join(texts) or f"(link: {embed})"}
        m["mine"] = bool(author) and (bool(is_dm and _norm(author) != partner)
                                      or _norm(author) in {_norm(n) for n in personal.owner_names()})
        if reply:
            m["replying_to"] = reply[:120]
        msgs.append(m)
    return msgs[-count:]


def _goto(to):
    """Make sure Discord shows the chat for `to` (or keep the current chat). Returns (hwnd, error)."""
    hwnd = _open_discord()
    if not hwnd:
        return None, "Couldn't open the Discord app."
    if not _focus(hwnd):
        return None, "Couldn't bring Discord to the front."
    if (to or "").strip().lower() in CURRENT_WORDS:
        return hwnd, None
    search, known = _resolve(to)
    if _is_chat(_title(hwnd), known):
        return hwnd, None                           # already open: don't reopen it
    for attempt in [search] + _variants(search):
        _press(0x1B)                                # Esc x2: close image viewers / popups that would
        time.sleep(0.25)                            # swallow the quick-switcher shortcut
        _press(0x1B)
        time.sleep(0.25)
        _press(VK_CONTROL, ord("K"))                # quick switcher
        time.sleep(0.5)
        _paste(attempt)
        time.sleep(0.9)
        box = _focus_box_quiet(hwnd)
        if box is not None and attempt.lower() in _box_text(box).lower():
            # the switcher didn't open and the name went into a message box: wipe it, don't press Enter
            _press(VK_CONTROL, ord("A"))
            time.sleep(0.1)
            _press(VK_BACK)
            return None, "Discord didn't open its chat switcher (a popup may be in the way)."
        _press(VK_RETURN)
        time.sleep(1.0)
        if _is_chat(_title(hwnd), known | {_norm(attempt)}):
            break
    return hwnd, None


def _focus_box_quiet(hwnd):
    """The message box element WITHOUT moving focus (so an open quick switcher stays open)."""
    try:
        auto = _auto()
        box = auto.ControlFromHandle(hwnd).EditControl(searchDepth=35, SubName="Message")
        return box if box.Exists(0.3, 0.1) else None
    except Exception:
        return None


def _variants(name):
    """Other spellings speech recognition might have meant: Sam -> Sammy, Ark -> Arc..."""
    n, out = name.strip(), []
    for a, b in (("s", "z"), ("z", "s"), ("k", "c"), ("c", "k")):
        if n.lower().endswith(a):
            out.append(n[:-1] + b)
    if " " in n:
        out.append(n.replace(" ", ""))
    return [v for v in out if v.lower() != n.lower()][:2]


def _focus_box(hwnd):
    """Put the cursor in the open chat's message box (via accessibility, no mouse)."""
    auto = _auto()
    box = auto.ControlFromHandle(hwnd).EditControl(searchDepth=35, SubName="Message")
    if box.Exists(1, 0.2):
        try:
            box.SetFocus()
            time.sleep(0.15)
            return box
        except Exception:
            pass
    return None


def _box_text(box):
    try:
        return box.GetValuePattern().Value.strip()
    except Exception:
        try:
            return (box.GetLegacyIAccessiblePattern().Value or "").strip()
        except Exception:
            return ""


# ------------------------------------------------------------------ public actions
def read_chat(to="", count=15):
    """Read the latest messages of a chat (default: the one already open)."""
    auto = _auto()
    with auto.UIAutomationInitializerInThread():
        hwnd, err = _goto(to)
        if err:
            return {"status": "error", "reason": err}
        msgs = _read(hwnd, max(1, min(int(count or 15), 40)))
        if msgs is None:
            return {"status": "error", "reason": "Couldn't read the messages in Discord."}
        return {"status": "ok", "chat": _chat_name(_title(hwnd)), "messages": msgs,
                "note": "'mine' means the user sent it. Summarise naturally; don't read everything out unless asked."}


def draft(to, message):
    """Open the DM / group chat called `to` (unless it's already open) and type `message` WITHOUT sending."""
    auto = _auto()
    with auto.UIAutomationInitializerInThread():
        hwnd, err = _goto(to)
        if err:
            return {"status": "error", "reason": err}
        box = _focus_box(hwnd)
        if box and _box_text(box):
            _press(VK_CONTROL, ord("A"))           # leftover text in the box: replace it
            time.sleep(0.1)
        _paste(message)                             # typed into the chat box, NOT sent
        title = _title(hwnd)
        _draft.update(hwnd=hwnd, title=title, kind="message")
        chat = _chat_name(title)
        matched = True
        if (to or "").strip().lower() not in CURRENT_WORDS:
            matched = _is_chat(title, _resolve(to)[1])
        return {"status": "drafted_not_sent", "chat_opened": chat or "(unknown chat)", "recipient_matches": matched,
                "note": "Typed in Discord and visible on screen, NOT sent yet."
                        + ("" if matched else f" Warning: the open chat '{chat}' may not be '{to}'. Mention this.")}


def open_chat(to):
    """Just open (show) the DM / group chat called `to` in Discord."""
    auto = _auto()
    with auto.UIAutomationInitializerInThread():
        hwnd, err = _goto(to)
        if err:
            return {"status": "error", "reason": err}
        chat = _chat_name(_title(hwnd))
        matched = _is_chat(_title(hwnd), _resolve(to)[1])
        if chat and matched:                         # remember it, so "open up <name>" works next time
            try:
                import more_abilities
                known = more_abilities._state().get("discord_chats", [])
                name = chat.lstrip("@#").strip()
                if name and name not in known:
                    more_abilities._state(discord_chats=(known + [name])[-60:])
            except Exception:
                pass
        return {"status": "opened", "chat_opened": chat or "(unknown chat)", "recipient_matches": matched,
                "say": f"Reply in a few words, like: {(chat or to).lstrip('@')}'s chat is up." if matched else "",
                "note": "" if matched else f"The chat that opened ('{chat}') may not be '{to}'. Say so and ask "
                                           "how the name is spelled in Discord."}


def prepare_edit(to, new_text):
    """Find the user's latest message so THOMAS can read it back before changing it."""
    auto = _auto()
    with auto.UIAutomationInitializerInThread():
        hwnd, err = _goto(to)
        if err:
            return {"status": "error", "reason": err}
        msgs = _read(hwnd, 25) or []
        mine = [m for m in msgs if m.get("mine")]
        if not mine:
            return {"status": "not_found", "reason": "None of the recent messages in this chat are the user's."}
        _draft.update(hwnd=hwnd, title=_title(hwnd), kind="edit", target=mine[-1]["text"], new=new_text)
        return {"status": "drafted_not_sent", "chat_opened": _chat_name(_title(hwnd)),
                "current_message": mine[-1]["text"][:300], "new_message": new_text,
                "note": "Nothing changed yet. Say it like: Change '<current>' to '<new>'?"}


def _do_edit(hwnd):
    """Discord's own shortcut: Up arrow edits your last message; replace the text and press Enter to save."""
    auto = _auto()
    target, new = _draft.get("target", ""), _draft.get("new", "")
    with auto.UIAutomationInitializerInThread():
        box = _focus_box(hwnd)
        if not box:
            return {"status": "error", "reason": "Couldn't find the message box."}
        if _box_text(box):
            return {"status": "error", "reason": "There's unsent text in the message box, so I didn't touch anything."}
        _press(0x1B)
        time.sleep(0.2)
        box.SetFocus()
        time.sleep(0.2)
        _press(0x26)                                # Up arrow: edit your last message
        time.sleep(0.6)
        _press(VK_CONTROL, ord("A"))
        time.sleep(0.1)
        _paste(new)
        time.sleep(0.2)
        _press(VK_RETURN)                           # save the edit
        time.sleep(1.2)
        _draft.update(hwnd=None, title=None, kind=None)
        msgs = _read(hwnd, 25) or []
        mine = [m for m in msgs if m.get("mine")]
        if mine and _norm(mine[-1]["text"]) == _norm(target) and _norm(target) != _norm(new):
            _press(0x1B)
            return {"status": "error", "reason": "Discord didn't save the edit (the old message is still there)."}
        return {"status": "edited", "now_reads": new[:200]}


def prepare_delete(to=""):
    """Find the user's latest message in the chat so THOMAS can read it back before deleting."""
    auto = _auto()
    with auto.UIAutomationInitializerInThread():
        hwnd, err = _goto(to)
        if err:
            return {"status": "error", "reason": err}
        msgs = _read(hwnd, 25) or []
        mine = [m for m in msgs if m.get("mine")]
        if not mine:
            return {"status": "not_found", "reason": "None of the recent messages in this chat are the user's."}
        _draft.update(hwnd=hwnd, title=_title(hwnd), kind="delete", target=mine[-1]["text"])
        return {"status": "drafted_not_sent", "chat_opened": _chat_name(_title(hwnd)),
                "message_to_delete": mine[-1]["text"][:300],
                "note": "Nothing deleted yet and nothing was typed. Say it like: Your last message to them was "
                        "'<message>'. Delete it?"}


def send():
    """After the user said yes: press Enter for a drafted message, or carry out a prepared delete."""
    hwnd = _draft.get("hwnd")
    if not hwnd or not user32.IsWindow(hwnd):
        return {"status": "error", "reason": "The Discord window is gone."}
    if not _focus(hwnd):
        return {"status": "error", "reason": "Couldn't bring Discord to the front."}
    if _title(hwnd) != _draft.get("title"):
        return {"status": "error", "reason": "A different chat is open in Discord now, so I stopped."}
    if _draft.get("kind") == "delete":
        return _do_delete(hwnd)
    if _draft.get("kind") == "edit":
        return _do_edit(hwnd)
    _press(VK_RETURN)
    _draft.update(hwnd=None, title=None, kind=None)
    return {"status": "sent"}


def _do_delete(hwnd):
    """Discord's own shortcut: Up arrow edits your last message; emptying it and pressing Enter asks to
    delete; Enter confirms."""
    auto = _auto()
    target = _draft.get("target", "")
    with auto.UIAutomationInitializerInThread():
        box = _focus_box(hwnd)
        if not box:
            return {"status": "error", "reason": "Couldn't find the message box."}
        if _box_text(box):
            return {"status": "error", "reason": "There's unsent text in the message box, so I didn't touch anything."}
        _press(0x1B)                                # Esc: leave any half-open edit
        time.sleep(0.2)
        box.SetFocus()
        time.sleep(0.2)
        _press(0x26)                                # Up arrow: edit your last message
        time.sleep(0.6)
        _press(VK_CONTROL, ord("A"))
        time.sleep(0.1)
        _press(VK_BACK)
        time.sleep(0.2)
        _press(VK_RETURN)                           # empty edit -> "Delete Message?" dialog
        time.sleep(0.8)
        _press(VK_RETURN)                           # confirm
        time.sleep(1.2)
        _draft.update(hwnd=None, title=None, kind=None)
        msgs = _read(hwnd, 25) or []
        mine = [m for m in msgs if m.get("mine")]
        if mine and mine[-1]["text"] == target:
            _press(0x1B)
            return {"status": "error", "reason": "Discord didn't delete it (the message is still there)."}
        return {"status": "deleted", "deleted_message": target[:200]}


def discard():
    """User said no: clear a typed draft (a prepared delete just gets dropped)."""
    hwnd = _draft.get("hwnd")
    if _draft.get("kind") == "message" and hwnd and user32.IsWindow(hwnd) and _focus(hwnd) \
            and _title(hwnd) == _draft.get("title"):
        _press(VK_CONTROL, ord("A"))
        time.sleep(0.1)
        _press(VK_BACK)
    _draft.update(hwnd=None, title=None, kind=None)
    return {"status": "discarded"}
