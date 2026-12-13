"""Background tasks: "research the best budget keyboards and write me a summary", "find all my school project
files". THOMAS works on them in the background (pausing whenever you're talking to him), saves a report in
Documents/THOMAS_AI/reports, and tells you when it's done. Several can be queued and run one after another
while you keep using him."""
import datetime as dt
import json
import os
import re
import threading
import time
import uuid

import requests

import config
import log

REPORTS = os.path.join(os.path.dirname(config.HERE), "reports")
SAFE_TOOLS = {"research_web", "get_news", "get_stock_price", "look_up", "find_files", "read_file",
              "get_weather", "diagnose_computer", "list_reminders"}
_tasks = []
_hooks = {"say": print, "busy": lambda: False, "model": lambda: config.MODEL}
_queue_lock = threading.Lock()
_runner = {"thread": None}


def setup(say, busy, model):
    _hooks.update(say=say, busy=busy, model=model)


def start(goal):
    t = {"id": uuid.uuid4().hex[:5], "goal": goal.strip(), "status": "queued", "started": None, "report": None,
         "summary": None}
    _tasks.append(t)
    with _queue_lock:
        if not _runner["thread"] or not _runner["thread"].is_alive():
            _runner["thread"] = threading.Thread(target=_work, daemon=True, name="background-tasks")
            _runner["thread"].start()
    ahead = sum(1 for x in _tasks if x["status"] in ("queued", "working")) - 1
    return {"status": "started" if ahead == 0 else "queued", "task": t["goal"], "tasks_ahead": ahead,
            "note": "Tell the user you're on it in the background and will report back. Don't do the task now."}


def status():
    return [{"task": t["goal"], "status": t["status"], "summary": t["summary"], "report": t["report"]}
            for t in _tasks[-10:]]


def last_report():
    done = [t for t in _tasks if t["report"]]
    if done:
        return done[-1]["report"]
    try:
        files = sorted((os.path.join(REPORTS, f) for f in os.listdir(REPORTS)), key=os.path.getmtime)
        return files[-1] if files else None
    except FileNotFoundError:
        return None


def _work():
    while True:
        t = next((x for x in _tasks if x["status"] == "queued"), None)
        if not t:
            return
        t["status"], t["started"] = "working", time.time()
        try:
            _run(t)
        except Exception as e:
            t["status"] = "failed"
            log.error("background task")
            _hooks["say"](f"I couldn't finish the background task, {e.__class__.__name__}.")


def _wait_turn():
    while _hooks["busy"]():                        # you're talking to THOMAS: you go first
        time.sleep(1.5)


def _chat(messages, use_tools):
    import tools
    _wait_turn()
    import brain
    with brain._Running():
        body = {"model": _hooks["model"](), "messages": messages, "stream": False, "think": False,
                "keep_alive": config.KEEP_ALIVE,
                "options": {"temperature": 0.3, "num_ctx": config.CONTEXT_TOKENS}}
        if use_tools:
            body["tools"] = [s for s in tools.SPECS if s["function"]["name"] in SAFE_TOOLS]
        r = requests.post(config.OLLAMA_URL + "/api/chat", json=body, timeout=600)
        r.raise_for_status()
        return r.json()["message"]


def _run(t):
    import tools
    msgs = [{"role": "system", "content":
             "You are THOMAS working on a background task for the user. Use the tools to gather what you need "
             "(several searches/reads if useful), then write the final result as a clear, well-organised report "
             "in Markdown with a title, the key findings first, and sources (URLs) at the end. Be factual; don't "
             f"invent anything. Today is {dt.date.today():%A %B %d %Y}."},
            {"role": "user", "content": t["goal"]}]
    for _ in range(8):
        m = _chat(msgs, True)
        calls = m.get("tool_calls") or []
        if not calls:
            break
        msgs.append({"role": "assistant", "content": m.get("content", ""), "tool_calls": calls})
        for c in calls[:4]:
            fn = c.get("function", {})
            name, args = fn.get("name", ""), fn.get("arguments") or {}
            result = tools.run(name, args) if name in SAFE_TOOLS else {"error": "not allowed in background tasks"}
            msgs.append({"role": "tool", "tool_name": name, "content": json.dumps(result, default=str, ensure_ascii=False)[:6000]})
    else:
        m = _chat(msgs + [{"role": "user", "content": "Write the final report now."}], False)
    report = re.sub(r"(?s)^.*</think>", "", m.get("content", "")).strip()
    if not report:
        m = _chat(msgs + [{"role": "user", "content": "Write the final report now."}], False)
        report = m.get("content", "").strip()
    summary = _chat([{"role": "system", "content": "Summarise this report in ONE short spoken sentence for the user. "
                                                   "No markdown."},
                     {"role": "user", "content": report[:6000]}], False).get("content", "").strip()
    os.makedirs(REPORTS, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", t["goal"].lower())[:50].strip("-") or "task"
    path = os.path.join(REPORTS, f"{dt.date.today()}_{slug}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(report + "\n")
    t.update(status="done", report=path, summary=summary)
    log.event("background_task", goal=t["goal"], report=path, seconds=round(time.time() - t["started"]))
    _hooks["say"](f"Background task done: {summary} The full report is saved, just say open the report.")
