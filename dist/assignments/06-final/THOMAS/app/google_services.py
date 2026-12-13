"""Gmail and Google Calendar for THOMAS.

One-time setup (see README): put your OAuth client file at THOMAS/google_credentials.json and say
"Thomas, connect Google". A browser opens, you sign in and allow access, and the sign-in is saved in
google_token.json (only on this PC). Delete that file to disconnect.

Access asked for: read Gmail, write drafts and send mail (only after you say yes), and edit calendar events.
"""
import base64
import datetime as dt
import difflib
import email.utils
import html
import json
import os
import re
import threading
import time
from email.mime.text import MIMEText

import config
import log

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly",
          "https://www.googleapis.com/auth/gmail.compose",      # drafts + send
          "https://www.googleapis.com/auth/calendar.events"]
CREDS = os.path.join(config.HERE, "google_credentials.json")
TOKEN = os.path.join(config.HERE, "google_token.json")

_lock = threading.RLock()          # the Google client isn't thread-safe (brain + scheduler both use it)
_svc = {}
_state = {"expired": False, "connecting": False}
_last_list = []                    # message ids from the last inbox listing ("read the second one")
_addr_cache = {}                   # name -> (display name, address) found while drafting
_prepared = {}                     # what's waiting for a yes: reply target / event to delete
_announced = set()                 # calendar heads-ups already given
_seen_mail = {"ids": None}         # unread mail already known (None = not seeded yet)


# ------------------------------------------------------------------ sign-in
def status():
    if not os.path.exists(CREDS):
        return "no_credentials"
    if not os.path.exists(TOKEN):
        return "not_signed_in"
    return "expired" if _state["expired"] else "connected"


def _setup_help():
    s = status()
    if s == "no_credentials":
        return {"status": "not_set_up", "reason": "Google isn't hooked up yet: it needs a one-time setup in the "
                "user's own Google account (free, about 5 minutes). Offer to walk him through it with "
                "google_setup_guide (action 'start'); you open each page and tell him what to click."}
    if s == "not_signed_in":
        return {"status": "not_signed_in", "reason": "Google isn't connected yet. Say 'connect Google' to sign in."}
    if s == "expired":
        return {"status": "sign_in_expired", "reason": "The Google sign-in expired (Google makes test apps sign in "
                "again about once a week). Offer to run connect_google: a browser page opens and the user clicks Allow."}
    return None


def _creds():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    if not os.path.exists(TOKEN):
        return None
    c = Credentials.from_authorized_user_file(TOKEN, SCOPES)
    if c.valid:
        return c
    if c.expired and c.refresh_token:
        try:
            c.refresh(Request())
        except Exception as e:
            _state["expired"] = True
            if "invalid_grant" in str(e) or "expired" in str(e).lower():
                _expired_once()
            else:
                log.error("google refresh")
            return None
        with open(TOKEN, "w", encoding="utf-8") as f:
            f.write(c.to_json())
        return c
    _state["expired"] = True
    return None


def _expired_once():
    """The weekly Google sign-in ran out: note it once a day and tell the user once, instead of an error each start."""
    import datetime as _dt
    today = str(_dt.date.today())
    try:
        import more_abilities
        if more_abilities._state().get("google_expired_noted") == today:
            return
        more_abilities._state(google_expired_noted=today)
    except Exception:
        pass
    log.event("google_sign_in_expired")
    try:
        import proactive
        proactive.notice("google", "Your Google sign-in has expired, sir. Say connect Google when you want email "
                         "and calendar back.", "normal", key=f"google_expired:{today}",
                         summary="your Google sign-in expired (say connect Google)")
    except Exception:
        pass


def _service(name):
    from googleapiclient.discovery import build
    c = _creds()
    if not c:
        raise NotConnected()
    s = _svc.get(name)
    if not s or s[1] is not c.token:
        ver = {"gmail": "v1", "calendar": "v3"}[name]
        s = (build(name, ver, credentials=c, cache_discovery=False), c.token)
        _svc[name] = s
    return s[0]


class NotConnected(Exception):
    pass


def _guard(fn):
    """Run a Google call: not set up / expired -> a plain explanation instead of a crash."""
    def wrapped(*a, **k):
        help_ = _setup_help()
        if help_:
            return help_
        with _lock:
            try:
                return fn(*a, **k)
            except NotConnected:
                return _setup_help() or {"status": "error", "reason": "Google isn't connected."}
            except Exception as e:
                if e.__class__.__name__ in ("RefreshError",):
                    _state["expired"] = True
                    return _setup_help()
                log.error(f"google {fn.__name__}")
                return {"status": "error", "reason": str(e)[:300]}
    wrapped.__name__ = fn.__name__
    return wrapped


# ------------------------------------------------------------------ guided setup with their own Google account
# Google only lets an app read someone's mail if they create a free "OAuth client" in their OWN Google account.
# THOMAS can't click through Google's pages, but he opens each one, says what to click, then spots the downloaded
# key file (client_secret_....json) in Downloads, installs it as google_credentials.json and starts the sign-in.
GUIDE = [
    ("https://console.cloud.google.com/projectcreate",
     "Step 1 of 6. I've opened Google Cloud. Sign in with the Gmail you want me to use. Name the project THOMAS, "
     "click Create, and wait a few seconds until it's made. It's free; skip anything about billing or trials."),
    ("https://console.cloud.google.com/apis/library/gmail.googleapis.com",
     "Step 2 of 6. Check that THOMAS is the project picked at the top of the page, then click Enable to switch on "
     "Gmail."),
    ("https://console.cloud.google.com/apis/library/calendar-json.googleapis.com",
     "Step 3 of 6. Same again for Calendar: click Enable."),
    ("https://console.cloud.google.com/auth/overview",
     "Step 4 of 6. Click Get started. App name: THOMAS. Pick your email for the support address, choose External, "
     "put your email as the contact, tick the agreement and click Create."),
    ("https://console.cloud.google.com/auth/audience",
     "Step 5 of 6. Under Test users, click Add users, type your Gmail address and Save."),
    ("https://console.cloud.google.com/auth/clients/create",
     "Step 6 of 6. For Application type pick Desktop app, name it THOMAS, click Create, then click Download JSON. "
     "That's all: I'll spot the file and do the rest."),
]
_guide = {"step": -1, "started": 0.0, "watching": False}


def _downloads():
    return os.path.join(os.path.expanduser("~"), "Downloads")


def _install_key(path):
    """A downloaded client_secret_....json -> google_credentials.json, if it's a Desktop-app key."""
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception:
        return "unreadable"
    if "installed" not in data:
        return "wrong_type"                      # a Web-application key won't work for a desktop app
    with open(CREDS, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return "ok"


def _watch_for_key(say):
    """Background: wait up to 40 minutes for the key file to land in Downloads, then sign in by itself."""
    if _guide["watching"]:
        return
    _guide["watching"] = True

    def loop():
        import glob
        try:
            deadline = time.time() + 40 * 60
            while time.time() < deadline and not os.path.exists(CREDS):
                for p in glob.glob(os.path.join(_downloads(), "client_secret*.json")):
                    if os.path.getmtime(p) < _guide["started"] - 5:
                        continue                # an old file from before this setup
                    got = _install_key(p)
                    if got == "ok":
                        log.event("google_setup", step="key installed")
                        say and say("Got your key file. Opening the sign-in page now: pick your account, and if "
                                    "Google says it hasn't verified the app, click Advanced, then Go to THOMAS, "
                                    "tick the boxes and press Continue.")
                        connect(lambda ok: say and say(
                            "Google's connected. I can see your email and calendar now." if ok else
                            "The sign-in didn't finish. Say connect Google to try again."))
                        return
                    if got == "wrong_type":
                        say and say("That key is the wrong kind. In step 6, the application type has to be "
                                    "Desktop app. Make a new one and download it again.")
                        os.replace(p, p + ".wrong")
                time.sleep(2)
        finally:
            _guide["watching"] = False

    threading.Thread(target=loop, daemon=True, name="google-key-watch").start()


def guide(action="start", say=None):
    """Walk through the one-time Google setup. action: start, next, back, repeat, or status."""
    import webbrowser
    if os.path.exists(CREDS):
        return {"status": "already_set_up", "note": "The Google key is already installed. If it isn't signed in "
                "yet, run connect_google."}
    a = (action or "start").lower()
    if a == "start" or _guide["step"] < 0:
        _guide.update(step=0, started=time.time())
    elif a == "next":
        _guide["step"] = min(_guide["step"] + 1, len(GUIDE) - 1)
    elif a == "back":
        _guide["step"] = max(_guide["step"] - 1, 0)
    url, text = GUIDE[_guide["step"]]
    if a != "status":
        webbrowser.open(url)
    _watch_for_key(say)
    log.event("google_setup", step=_guide["step"] + 1)
    last = _guide["step"] == len(GUIDE) - 1
    return {"status": "guiding", "step": _guide["step"] + 1, "of": len(GUIDE), "say_this": text,
            "note": ("Read say_this to him (it's short; keep it as is). " +
                     ("After this, THOMAS watches Downloads and signs in by himself." if last else
                      "When he says done / next, call google_setup_guide with action 'next'."))}


def connect(on_done=None):
    """Open the Google sign-in page in the browser (runs in the background, returns at once)."""
    if not os.path.exists(CREDS):
        return _setup_help()
    if _state["connecting"]:
        return {"status": "already_waiting", "note": "The Google sign-in page is already open in the browser."}

    def flow():
        from google_auth_oauthlib.flow import InstalledAppFlow
        _state["connecting"] = True
        try:
            f = InstalledAppFlow.from_client_secrets_file(CREDS, SCOPES)
            c = f.run_local_server(port=0, open_browser=True, prompt="consent", timeout_seconds=600,
                                   authorization_prompt_message="",
                                   success_message="THOMAS is connected to Google. You can close this tab.")
            with open(TOKEN, "w", encoding="utf-8") as fh:
                fh.write(c.to_json())
            _state["expired"] = False
            _svc.clear()
            log.event("google_connected")
            on_done and on_done(True)
        except Exception:
            log.error("google connect")
            on_done and on_done(False)
        finally:
            _state["connecting"] = False

    threading.Thread(target=flow, daemon=True, name="google-sign-in").start()
    return {"status": "NOT_CONNECTED_YET_waiting_for_sign_in",
            "note": "Google is NOT connected yet. Only the sign-in page was opened in the browser. Tell the user to sign "
                    "in there and click Allow. Do NOT say it's connected: THOMAS announces that by itself later."}


# ------------------------------------------------------------------ Gmail
def _headers(msg):
    return {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}


def _who(value):
    name, addr = email.utils.parseaddr(value or "")
    return name or addr.split("@")[0], addr


def _when(ms):
    t = dt.datetime.fromtimestamp(int(ms) / 1000)
    now = dt.datetime.now()
    if t.date() == now.date():
        return t.strftime("%I:%M %p").lstrip("0")
    if t.date() == (now - dt.timedelta(days=1)).date():
        return "yesterday " + t.strftime("%I:%M %p").lstrip("0")
    return t.strftime("%a %b %d").replace(" 0", " ")


def _summary(gm, mid, n=None):
    m = gm.users().messages().get(userId="me", id=mid, format="metadata",
                                  metadataHeaders=["From", "Subject", "Date"]).execute()
    h = _headers(m)
    name, addr = _who(h.get("from"))
    out = {"from": name, "address": addr, "subject": h.get("subject", "(no subject)"),
           "preview": html.unescape(m.get("snippet", ""))[:160], "when": _when(m.get("internalDate", 0)),
           "unread": "UNREAD" in m.get("labelIds", [])}
    if n is not None:
        out = {"number": n, **out}
    return out


@_guard
def inbox(search="", count=5):
    gm = _service("gmail")
    q = search.strip() or "in:inbox is:unread category:primary"
    count = max(1, min(int(count or 5), 15))
    r = gm.users().messages().list(userId="me", q=q, maxResults=count).execute()
    ids = [m["id"] for m in r.get("messages", [])]
    _last_list[:] = ids
    mails = [_summary(gm, mid, i + 1) for i, mid in enumerate(ids)]
    out = {"search": q, "emails": mails}
    if not search.strip():
        today = gm.users().messages().list(userId="me", q=q + " newer_than:1d", maxResults=100).execute()
        out["new_unread_in_last_24h"] = len(today.get("messages", []))
        out["note_for_thomas"] = ("There may be thousands of old unread emails; never mention the total, only "
                                  "what's listed and the last-24h count. Say it out loud in one or two natural sentences "
                                  "(who they're from and what about), never as a numbered list.")
        if not mails:
            out["note"] = "No unread emails in the Primary inbox."
    elif not mails:
        out["note"] = "No emails matched."
    return out


def _body_text(payload):
    """Plain text of an email (prefers text/plain, falls back to stripped HTML)."""
    plain, rich = [], []

    def walk(p):
        mt = p.get("mimeType", "")
        data = p.get("body", {}).get("data")
        if data and mt in ("text/plain", "text/html"):
            txt = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")
            (plain if mt == "text/plain" else rich).append(txt)
        for sub in p.get("parts", []) or []:
            walk(sub)
    walk(payload)
    if plain:
        text = "\n".join(plain)
    else:
        text = re.sub(r"(?is)<(script|style).*?</\1>", " ", "\n".join(rich))
        text = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", text)
        text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"(?m)^>.*$", "", text)                     # quoted older replies
    text = re.sub(r"(?s)\n\s*On .{5,120}wrote:\s*$", "", text.strip())
    text = re.sub(r"[ \t\xa0\u200c\u200b]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


_ORD = {"first": 1, "1st": 1, "one": 1, "second": 2, "2nd": 2, "two": 2, "third": 3, "3rd": 3, "three": 3,
        "fourth": 4, "4th": 4, "four": 4, "fifth": 5, "5th": 5, "five": 5}


def _find_message(gm, which):
    """'2' / 'second' / 'last' / 'latest' (from the last listing) or words to search for -> message id."""
    w = (which or "").strip().lower()
    n = _ORD.get(w) or (int(w) if w.isdigit() else None)
    if n and _last_list and n <= len(_last_list):
        return _last_list[n - 1]
    if w in ("", "it", "that", "that one", "this one", "last", "latest", "newest", "the last one", "most recent"):
        if _last_list:
            return _last_list[0]
        r = gm.users().messages().list(userId="me", q="in:inbox", maxResults=1).execute()
    else:
        q = w if re.search(r"\w+:", w) else f"in:inbox ({w}) OR from:({w})"
        r = gm.users().messages().list(userId="me", q=q, maxResults=1).execute()
        if not r.get("messages"):
            r = gm.users().messages().list(userId="me", q=w, maxResults=1).execute()
    ms = r.get("messages", [])
    return ms[0]["id"] if ms else None


@_guard
def read(which=""):
    gm = _service("gmail")
    mid = _find_message(gm, which)
    if not mid:
        return {"status": "not_found", "reason": f"No email matched '{which}'."}
    m = gm.users().messages().get(userId="me", id=mid, format="full").execute()
    h = _headers(m)
    name, addr = _who(h.get("from"))
    body = _body_text(m.get("payload", {}))
    return {"from": name, "address": addr, "to": h.get("to", ""), "subject": h.get("subject", "(no subject)"),
            "when": _when(m.get("internalDate", 0)), "body": body[:3500] + (" ..." if len(body) > 3500 else ""),
            "attachments": [p.get("filename") for p in m.get("payload", {}).get("parts", []) or []
                            if p.get("filename")]}


def _resolve(gm, to):
    """'Sam' / 'my teacher Mr Smith' / an address -> (display name, address) using people he's emailed with."""
    to = (to or "").strip().strip("<>")
    if re.fullmatch(r"[^@\s]+@[^@\s]+\.\w+", to):
        return to.split("@")[0], to
    key = to.lower()
    contacts = {k.lower(): v for k, v in getattr(config, "EMAIL_CONTACTS", {}).items()}
    if key in contacts:
        return to, contacts[key]
    if key in _addr_cache:
        return _addr_cache[key]
    seen = {}
    for q in (f"from:({to})", f"to:({to})"):
        r = gm.users().messages().list(userId="me", q=q, maxResults=8).execute()
        for m in r.get("messages", []):
            meta = gm.users().messages().get(userId="me", id=m["id"], format="metadata",
                                             metadataHeaders=["From", "To", "Cc"]).execute()
            h = _headers(meta)
            for name, addr in email.utils.getaddresses([h.get("from", ""), h.get("to", ""), h.get("cc", "")]):
                if addr:
                    seen.setdefault(addr.lower(), [name or addr.split("@")[0], addr, 0])[2] += 1
    best, score = None, 0.0
    for name, addr, hits in seen.values():
        s = max(difflib.SequenceMatcher(None, key, name.lower()).ratio(),
                difflib.SequenceMatcher(None, key, addr.split("@")[0].lower()).ratio())
        if key in name.lower().split() or key == addr.split("@")[0].lower():
            s = max(s, 0.9)
        s += min(hits, 5) * 0.01
        if s > score:
            best, score = (name, addr), s
    if best and score >= 0.6:
        _addr_cache[key] = best
        return best
    return None


@_guard
def prepare_email(to, subject="", body=""):
    gm = _service("gmail")
    who = _resolve(gm, to)
    if not who:
        return {"status": "unknown_recipient", "reason": f"I couldn't find an email address for {to}. Ask the user "
                f"for the address (he can spell it), or add them to EMAIL_CONTACTS in config.py."}
    if not body.strip():
        return {"status": "error", "reason": "The email has no text yet."}
    return {"status": "drafted_not_sent", "to_name": who[0], "to_address": who[1]}


def _send_raw(gm, to_addr, subject, body, extra=None, thread=None):
    msg = MIMEText(body, "plain", "utf-8")
    msg["To"] = to_addr
    msg["Subject"] = subject
    for k, v in (extra or {}).items():
        msg[k] = v
    payload = {"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}
    if thread:
        payload["threadId"] = thread
    return gm.users().messages().send(userId="me", body=payload).execute()


@_guard
def send(to, subject, body):
    gm = _service("gmail")
    who = _resolve(gm, to)
    if not who:
        return {"status": "error", "reason": f"No address for {to}."}
    _send_raw(gm, who[1], subject or "(no subject)", body)
    log.event("email_sent", to=who[1], subject=subject)
    return {"status": "sent", "to": who[1]}


@_guard
def prepare_reply(which="", body=""):
    gm = _service("gmail")
    mid = _find_message(gm, which)
    if not mid:
        return {"status": "not_found", "reason": f"No email matched '{which}'."}
    m = gm.users().messages().get(userId="me", id=mid, format="metadata",
                                  metadataHeaders=["From", "Reply-To", "Subject", "Message-ID", "References"]).execute()
    h = _headers(m)
    name, addr = _who(h.get("reply-to") or h.get("from"))
    subj = h.get("subject", "")
    _prepared["reply"] = {"address": addr, "subject": subj if subj.lower().startswith("re:") else f"Re: {subj}",
                          "thread": m.get("threadId"), "message_id": h.get("message-id", ""),
                          "references": (h.get("references", "") + " " + h.get("message-id", "")).strip()}
    if not body.strip():
        return {"status": "error", "reason": "The reply has no text yet."}
    return {"status": "drafted_not_sent", "to_name": name, "to_address": addr, "subject": subj}


@_guard
def send_reply(which="", body=""):
    gm = _service("gmail")
    p = _prepared.pop("reply", None)
    if not p:
        return {"status": "error", "reason": "Nothing to reply to."}
    extra = {"In-Reply-To": p["message_id"], "References": p["references"]} if p["message_id"] else {}
    _send_raw(gm, p["address"], p["subject"], body, extra, p["thread"])
    log.event("email_sent", to=p["address"], subject=p["subject"], reply=True)
    return {"status": "sent", "to": p["address"]}


@_guard
def save_draft(to, subject, body):
    gm = _service("gmail")
    who = _resolve(gm, to)
    msg = MIMEText(body, "plain", "utf-8")
    if who:
        msg["To"] = who[1]
    msg["Subject"] = subject or ""
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    gm.users().drafts().create(userId="me", body={"message": {"raw": raw}}).execute()
    return {"status": "saved_to_gmail_drafts", "to": who[1] if who else "(no address found, left blank)"}


# ------------------------------------------------------------------ Calendar
def _tz():
    try:
        import tzlocal
        return tzlocal.get_localzone_name()
    except Exception:
        return "UTC"


def _local(t):
    return t.astimezone() if t.tzinfo is None else t


def _day_range(when):
    """'today' / 'tomorrow' / 'this week' / 'next week' / 'friday' / 'the 14th' -> (start, end, label)."""
    w = (when or "today").lower().strip()
    today = dt.datetime.combine(dt.date.today(), dt.time())
    if w in ("", "today", "now", "tonight", "rest of today", "later", "later today"):
        return dt.datetime.now(), today + dt.timedelta(days=1), "today"
    if w == "tomorrow":
        return today + dt.timedelta(days=1), today + dt.timedelta(days=2), "tomorrow"
    if w in ("this week", "week", "the week"):
        return dt.datetime.now(), today + dt.timedelta(days=7 - today.weekday()), "this week"
    if w in ("next week",):
        start = today + dt.timedelta(days=7 - today.weekday())
        return start, start + dt.timedelta(days=7), "next week"
    if w in ("upcoming", "coming up", "next few days", "soon"):
        return dt.datetime.now(), today + dt.timedelta(days=7), "the next 7 days"
    if w in ("this month", "month"):
        return dt.datetime.now(), today + dt.timedelta(days=31), "the next month"
    import dateparser
    d = dateparser.parse(re.sub(r"^(on|this|next)\s+", "", w), settings={"PREFER_DATES_FROM": "future"})
    if not d:
        raise ValueError(f"couldn't understand the day '{when}'")
    start = dt.datetime.combine(d.date(), dt.time())
    return start, start + dt.timedelta(days=1), start.strftime("%A %B %d").replace(" 0", " ")


def _fmt_event(e):
    s, en = e.get("start", {}), e.get("end", {})
    if "date" in s:
        d = dt.date.fromisoformat(s["date"])
        when = d.strftime("%a %b %d").replace(" 0", " ") + ", all day"
    else:
        t = dt.datetime.fromisoformat(s["dateTime"]).astimezone()
        end = dt.datetime.fromisoformat(en.get("dateTime", s["dateTime"])).astimezone()
        when = t.strftime("%a %b %d, %I:%M %p").replace(" 0", " ") + "-" + end.strftime("%I:%M %p").lstrip("0")
    out = {"title": e.get("summary", "(no title)"), "when": when}
    if e.get("location"):
        out["where"] = e["location"]
    return out


def _events(cal, start, end, q=None, n=25):
    kw = dict(calendarId="primary", timeMin=_local(start).isoformat(), timeMax=_local(end).isoformat(),
              singleEvents=True, orderBy="startTime", maxResults=n)
    if q:
        kw["q"] = q
    return cal.events().list(**kw).execute().get("items", [])


@_guard
def agenda(when="today"):
    cal = _service("calendar")
    start, end, label = _day_range(when)
    items = _events(cal, start, end)
    out = {"for": label, "events": [_fmt_event(e) for e in items]}
    if not items:
        out["note"] = f"Nothing on the calendar for {label}."
    return out


_CLOCK = re.compile(r"\d{1,2}(:\d\d)?\s*(am|pm|a\.m\.|p\.m\.)|\b(at|@)\s*\d|\d:\d\d|noon|midnight|o'?clock|"
                    r"morning|afternoon|evening|tonight|night", re.I)
_MONTHS = r"jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def parse_event_when(when, repeat=""):
    """'every December 11th all day' -> (start datetime, all_day, repeat rule or '').
    repeat rules: yearly, monthly, weekly, daily, weekdays."""
    import dateparser
    w = re.sub(r"\s+", " ", (when or "").lower().strip().rstrip("."))
    all_day = bool(re.search(r"\ball[- ]day\b|\bwhole day\b", w))
    w = re.sub(r",?\s*\b(?:all[- ]day|the whole day|whole day)\b", "", w).strip()
    rule = (repeat or "").lower().strip()
    rule = {"none": "", "no": "", "once": "", "annually": "yearly", "every year": "yearly", "year": "yearly",
            "month": "monthly", "week": "weekly", "day": "daily"}.get(rule, rule)
    # repeat words in the phrase itself
    if re.search(r"\b(every|each) year\b|\byearly\b|\bannually\b|\bevery (?:" + _MONTHS + r")", w):
        rule = rule or "yearly"
    elif re.search(r"\b(every|each) month\b|\bmonthly\b|\bof (every|each) month\b", w):
        rule = rule or "monthly"
    elif re.search(r"\b(every|each) (weekday|work ?day)s?\b|\bweekdays\b", w):
        rule = rule or "weekdays"
    elif re.search(r"\b(every|each) (" + "|".join(_DAYS) + r")s?\b|\b(every|each) week\b|\bweekly\b", w):
        rule = rule or "weekly"
    elif re.search(r"\b(every|each) day\b|\bdaily\b|\bevery (morning|evening|night)\b", w):
        rule = rule or "daily"
    d = re.sub(r"\b(?:every|each) (?:year|month|week|day)\b|\b(?:yearly|annually|monthly|weekly|daily)\b|"
               r"\b(?:every|each)\b|\bon the\b|\bof the month\b|\bstarting\b|\bfrom\b", " ", w)
    d = re.sub(r"\b(" + "|".join(_DAYS) + r")s\b", r"\1", d)
    d = re.sub(r"\bweekdays?\b|\bwork ?days?\b", "", d)
    d = re.sub(r"\btonight\b", "today at 8pm", d)
    d = re.sub(r"^\s*(?:on|at)\s+", "", re.sub(r"\s+", " ", d)).strip(" ,")
    if not d:
        d = "today" if rule in ("daily", "weekdays") else ""
    start = dateparser.parse(d, settings={"PREFER_DATES_FROM": "future", "RETURN_AS_TIMEZONE_AWARE": False}) \
        if d else None
    if start is None:
        try:
            import scheduler
            start, _ = scheduler.parse_when(when)
        except Exception:
            raise ValueError(f"couldn't understand the date '{when}'")
    if not _CLOCK.search(d):
        all_day = True
    if rule == "weekdays" and start.weekday() >= 5:
        start += dt.timedelta(days=7 - start.weekday())
    return start, all_day, rule


def _rrule(rule, start):
    if rule == "yearly":
        return "RRULE:FREQ=YEARLY"
    if rule == "monthly":
        return "RRULE:FREQ=MONTHLY"
    if rule == "weekly":
        return "RRULE:FREQ=WEEKLY;BYDAY=" + _DAYS[start.weekday()][:2].upper()
    if rule == "daily":
        return "RRULE:FREQ=DAILY"
    if rule == "weekdays":
        return "RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"
    return None


@_guard
def add_event(title, when, minutes=60, location="", notes="", repeat=""):
    cal = _service("calendar")
    title = (title or "").strip() or "Event"
    if not repeat and re.search(r"birthday|bday|anniversary", title, re.I) and not re.search(r"\b(party|dinner)\b",
                                                                                              title, re.I):
        repeat = "yearly"                       # birthdays come back every year
    try:
        start, all_day, rule = parse_event_when(when, repeat)
    except ValueError as e:
        return {"status": "error", "reason": f"{e}. Ask for the date like 'December 11' or 'Friday at 3pm'."}
    if (start.hour, start.minute) == (0, 0) and re.search(r"birthday|bday|anniversary", title, re.I):
        all_day = True                          # "December 11th at 12:00 AM" for a birthday means the whole day
    body = {"summary": title}
    if location:
        body["location"] = location
    if notes:
        body["description"] = notes
    if all_day:
        body["start"] = {"date": start.date().isoformat()}
        body["end"] = {"date": (start.date() + dt.timedelta(days=1)).isoformat()}
    else:
        tz = _tz()
        end = start + dt.timedelta(minutes=int(minutes or 60))
        body["start"] = {"dateTime": start.replace(second=0, microsecond=0).isoformat(), "timeZone": tz}
        body["end"] = {"dateTime": end.replace(second=0, microsecond=0).isoformat(), "timeZone": tz}
    rr = _rrule(rule, start)
    if rr:
        body["recurrence"] = [rr]
    e = cal.events().insert(calendarId="primary", body=body).execute()
    log.event("calendar_add", title=title, when=str(start), all_day=all_day, repeats=rule or "no")
    out = {"status": "added_to_google_calendar", **_fmt_event(e), "repeats": rule or "no"}
    if e.get("htmlLink"):
        out["checked"] = "Google confirmed the event was created."
    return out


def _match_event(cal, which):
    now = dt.datetime.now()
    items = _events(cal, now - dt.timedelta(hours=2), now + dt.timedelta(days=60), n=100)
    w = (which or "").lower().strip()
    if not w or w in ("next", "my next one", "the next one"):
        return items[0] if items else None
    words = [x for x in re.findall(r"\w+", w) if x not in ("the", "my", "on", "at", "event", "meeting", "with")]
    best, score = None, 0
    for e in items:
        title = (e.get("summary") or "").lower()
        s = sum(1 for x in words if x in title) + difflib.SequenceMatcher(None, w, title).ratio()
        if s > score:
            best, score = e, s
    return best if score >= 0.8 else None


@_guard
def change_event(which, new_when="", new_title="", minutes=0):
    """Move and/or rename an upcoming event: 'make the dentist 4pm', 'move it to Saturday'."""
    cal = _service("calendar")
    e = _match_event(cal, which)
    if not e:
        return {"status": "not_found", "reason": f"No upcoming event matched '{which}' in the next 60 days."}
    eid = e.get("recurringEventId") or e["id"]          # a repeating event: change the whole series
    if e.get("recurringEventId"):
        e = cal.events().get(calendarId="primary", eventId=eid).execute()
    patch = {}
    if new_title:
        patch["summary"] = new_title
    if new_when:
        s, en = e.get("start", {}), e.get("end", {})
        old_start = dt.datetime.fromisoformat(s["dateTime"]).astimezone().replace(tzinfo=None) if "dateTime" in s \
            else dt.datetime.fromisoformat(s["date"])
        w = new_when.strip().lower()
        if re.fullmatch(r"\d{1,2}(:\d\d)?\s*(am|pm)?|(at )?\d{1,2}(:\d\d)?\s*(am|pm)?|noon|midnight", w):
            # just a new time: same day ("make it 4" -> 4pm that day)
            import scheduler
            hm = scheduler._clock(re.sub(r"^at\s+", "", w))
            if not hm:
                return {"status": "error", "reason": f"Couldn't read the time '{new_when}'."}
            h = hm[0] + 12 if hm[0] < 8 and not re.search(r"am|pm", w) else hm[0]   # "4" for an event = 4pm
            start, all_day = old_start.replace(hour=h, minute=hm[1]), False
        else:
            start, all_day, _ = parse_event_when(new_when)
            if all_day and "dateTime" in s and not re.search(r"all[- ]day", w):
                start, all_day = start.replace(hour=old_start.hour, minute=old_start.minute), False
        if all_day:
            patch["start"] = {"date": start.date().isoformat()}
            patch["end"] = {"date": (start.date() + dt.timedelta(days=1)).isoformat()}
        else:
            if minutes:
                length = dt.timedelta(minutes=int(minutes))
            elif "dateTime" in s:
                length = dt.datetime.fromisoformat(en["dateTime"]) - dt.datetime.fromisoformat(s["dateTime"])
            else:
                length = dt.timedelta(hours=1)
            tz = _tz()
            patch["start"] = {"dateTime": start.replace(second=0, microsecond=0).isoformat(), "timeZone": tz}
            patch["end"] = {"dateTime": (start + length).replace(second=0, microsecond=0).isoformat(), "timeZone": tz}
    if not patch:
        return {"status": "error", "reason": "Nothing to change: give a new time/date or a new name."}
    e = cal.events().patch(calendarId="primary", eventId=eid, body=patch).execute()
    log.event("calendar_change", title=e.get("summary"), change=list(patch))
    return {"status": "changed_on_google_calendar", **_fmt_event(e)}


@_guard
def prepare_delete_event(which):
    cal = _service("calendar")
    e = _match_event(cal, which)
    if not e:
        return {"status": "not_found", "reason": f"No upcoming event matched '{which}'."}
    _prepared["delete_event"] = e["id"]
    return {"status": "drafted_not_sent", **_fmt_event(e)}


@_guard
def delete_event(which=""):
    cal = _service("calendar")
    eid = _prepared.pop("delete_event", None)
    if not eid:
        return {"status": "error", "reason": "No event chosen."}
    cal.events().delete(calendarId="primary", eventId=eid).execute()
    return {"status": "deleted"}


# ------------------------------------------------------------------ proactive checks (scheduler)
def _notice(say, kind, text, priority, summary=None):
    try:
        import proactive
        proactive.notice(kind, text, priority, summary=summary)
    except Exception:
        say(text)


def check_upcoming(say):
    """Heads-up a few minutes before each timed event."""
    if status() != "connected":
        return
    lead = int(getattr(config, "EVENT_HEADS_UP_MINUTES", 10))
    with _lock:
        try:
            cal = _service("calendar")
            now = dt.datetime.now()
            items = _events(cal, now, now + dt.timedelta(minutes=lead + 1), n=5)
        except Exception:
            return
    for e in items:
        if "dateTime" not in e.get("start", {}) or e["id"] in _announced:
            continue
        _announced.add(e["id"])
        t = dt.datetime.fromisoformat(e["start"]["dateTime"]).astimezone().replace(tzinfo=None)
        mins = max(0, round((t - now).total_seconds() / 60))
        at = t.strftime("%I:%M").lstrip("0").replace(":00", " o'clock")
        _notice(say, "calendar", f"Heads up, {e.get('summary', 'something')} at {at}, " +
                ("starting now." if mins <= 1 else f"in {mins} minutes."), "urgent")


def check_mail(say):
    """Announce new unread emails in the Primary inbox (not promotions / social)."""
    if status() != "connected" or not getattr(config, "EMAIL_ALERTS", True):
        return
    with _lock:
        try:
            gm = _service("gmail")
            q = "in:inbox is:unread category:primary newer_than:1d"
            if getattr(config, "EMAIL_ALERTS_IMPORTANT_ONLY", True):
                q += " is:important"
            r = gm.users().messages().list(userId="me", q=q, maxResults=10).execute()
            ids = [m["id"] for m in r.get("messages", [])]
            if _seen_mail["ids"] is None:          # first look: just remember what's there
                _seen_mail["ids"] = set(ids)
                return
            new = [i for i in ids if i not in _seen_mail["ids"]]
            _seen_mail["ids"] |= set(ids)
            mails = [_summary(gm, i) for i in new[:3]]
        except Exception:
            return
    if not mails:
        return
    if len(mails) == 1:
        _notice(say, "email", f"New email from {mails[0]['from']}: {mails[0]['subject']}.", "normal",
                summary=f"an email from {mails[0]['from']} about {mails[0]['subject']}")
    else:
        who = ", ".join(dict.fromkeys(m["from"] for m in mails))
        _notice(say, "email", f"{len(new)} new emails, from {who}.", "normal", summary=f"{len(new)} emails ({who})")
