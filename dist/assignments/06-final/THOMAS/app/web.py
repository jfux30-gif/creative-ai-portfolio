"""Internet abilities that need no accounts or keys: web research (search + read pages), news headlines,
stock / crypto prices, and an online check so THOMAS can say "I'm offline" instead of failing."""
import html
import re
import socket
import time
import urllib.parse
import xml.etree.ElementTree as ET

import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/130.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}
_online = {"t": 0, "ok": True}
_browser = {"eval": None}      # set by main.py: a hidden real-browser window (search engines block plain requests)

GOOGLE_JS = r"""(() => {
  const out = [], seen = new Set();
  document.querySelectorAll('a h3').forEach(h => {
    const a = h.closest('a'); if (!a || !a.href || /google\.[a-z.]+\/(search|url)/.test(a.href) || seen.has(a.href)) return;
    seen.add(a.href);
    let box = a.closest('div.MjjYud') || a.closest('div.g') || a.parentElement.parentElement.parentElement, sn = '';
    if (box) { const s = box.querySelector('.VwiC3b, [data-sncf], .lEBKkf, .ITZIwc'); sn = s ? s.innerText : ''; }
    const c = box ? box.querySelector('cite') : null;
    const site = c ? c.innerText.split(' › ')[0].trim() : '';
    out.push({title: h.innerText, url: a.href, site: site, snippet: sn});
  });
  const ans = document.querySelector('.hgKElc, .Z0LcW, .IZ6rdc, [data-attrid="wa:/description"]');
  return JSON.stringify({answer: ans ? ans.innerText : '', results: out.slice(0, 8)});
})()"""


def set_browser(fn):
    """fn(url, js, timeout) -> JS result string, run in a hidden WebView2 window."""
    _browser["eval"] = fn


def _google(query):
    if not _browser["eval"]:
        return None
    import json
    raw = _browser["eval"]("https://www.google.com/search?hl=en&q=" + urllib.parse.quote_plus(query), GOOGLE_JS, 15)
    try:
        data = json.loads(raw) if raw else None
    except Exception:
        return None
    return data if data and data.get("results") else None


def instant_answer(query):
    """DuckDuckGo's instant-answer API (a short Wikipedia-style summary), no key needed."""
    try:
        j = requests.get("https://api.duckduckgo.com/", params={"q": query, "format": "json", "no_html": 1},
                         headers=UA, timeout=6).json()
        return j.get("AbstractText") or j.get("Answer") or ""
    except Exception:
        return ""


def online():
    """Cached for 30 s."""
    if time.time() - _online["t"] < 30:
        return _online["ok"]
    ok = False
    for host in ("1.1.1.1", "8.8.8.8"):
        try:
            socket.create_connection((host, 443), timeout=1.5).close()
            ok = True
            break
        except OSError:
            pass
    _online.update(t=time.time(), ok=ok)
    return ok


OFFLINE = {"status": "offline", "reason": "There's no internet connection right now. Things on the computer "
                                          "itself (apps, files, music already open, timers) still work."}


def _text(page_html, limit=2500):
    h = re.sub(r"(?is)<(script|style|noscript|svg|header|footer|nav|form)[^>]*>.*?</\1>", " ", page_html)
    paras = re.findall(r"(?is)<(?:p|li|h1|h2|h3)[^>]*>(.*?)</(?:p|li|h1|h2|h3)>", h)
    text = " ".join(re.sub(r"<[^>]+>", " ", p) for p in paras) or re.sub(r"<[^>]+>", " ", h)
    text = re.sub(r"\s+", " ", html.unescape(text)).strip()
    return text[:limit]


def _bing_url(u):
    """Bing wraps result links (bing.com/ck/a?...&u=a1<base64>); unwrap them."""
    m = re.search(r"[?&]u=a1([^&]+)", u)
    if "bing.com/ck/" in u and m:
        import base64
        s = m.group(1)
        try:
            return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)).decode("utf-8", "ignore")
        except Exception:
            return u
    return html.unescape(u)


def search(query, n=6):
    """Web search results (title, url, snippet): Google in the hidden browser; plain-request engines as backup."""
    g = _google(query)
    if g:
        return g["results"][:n]
    out = []
    try:
        r = requests.get("https://www.bing.com/search", params={"q": query, "setlang": "en-US"}, headers=UA,
                         timeout=10)
        for block in re.findall(r'(?s)<li class="b_algo.*?</li>', r.text):
            a = re.search(r'(?s)<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', block)
            if not a:
                continue
            p = re.search(r'(?s)<p[^>]*>(.*?)</p>', block)
            out.append({"title": html.unescape(re.sub(r"<[^>]+>", "", a.group(2))).strip(), "url": _bing_url(a.group(1)),
                        "snippet": html.unescape(re.sub(r"<[^>]+>", "", p.group(1))).strip() if p else ""})
            if len(out) >= n:
                return out
    except Exception:
        pass
    if out:
        return out
    r = requests.post("https://html.duckduckgo.com/html/", data={"q": query}, headers=UA, timeout=10)
    for m in re.finditer(r'(?s)<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?'
                         r'class="result__snippet"[^>]*>(.*?)</a>', r.text):
        url = m.group(1)
        if "uddg=" in url:
            url = urllib.parse.unquote(re.search(r"uddg=([^&]+)", url).group(1))
        if "duckduckgo.com/y.js" in url:            # ads
            continue
        out.append({"title": html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip(), "url": url,
                    "snippet": html.unescape(re.sub(r"<[^>]+>", "", m.group(3))).strip()})
        if len(out) >= n:
            break
    return out


def research(question, pages=2):
    if not online():
        return OFFLINE
    answer = ""
    try:
        g = _google(question)
        results = g["results"] if g else search(question)
        answer = (g or {}).get("answer", "")
    except Exception as e:
        results = []
        log_err = str(e)
    summary = instant_answer(question)
    if not results and not summary:
        return {"status": "not_found", "reason": "No results."}
    read = []
    for r in results[:pages + 2]:
        if len(read) >= pages:
            break
        try:
            page = requests.get(r["url"], headers=UA, timeout=5)
            if "text/html" not in page.headers.get("content-type", ""):
                continue
            body = _text(page.text)
            if len(body) > 300:
                read.append({"source": r["title"], "site": r.get("site") or page.url.split("/")[2], "url": page.url, "text": body})
        except Exception:
            continue
    return {"status": "ok", "question": question, "quick_answer": answer, "summary": summary,
            "results": [{"title": r["title"], "site": r.get("site") or r["url"].split("/")[2], "snippet": r["snippet"]} for r in results],
            "pages_read": read,
            "note": "Answer from these sources in a few spoken sentences; mention where it's from if useful. "
                    "If they disagree or don't answer it, say so."}


def news(topic="", n=6):
    if not online():
        return OFFLINE
    if (topic or "").lower().strip() in ("today", "latest", "top", "top stories", "general", "headlines", "current", "world"):
        topic = ""
    url = ("https://news.google.com/rss/search?q=" + urllib.parse.quote(topic) if topic
           else "https://news.google.com/rss") + ("&" if topic else "?") + "hl=en-US&gl=US&ceid=US:en"
    try:
        root = ET.fromstring(requests.get(url, headers=UA, timeout=10).content)
    except Exception as e:
        return {"status": "error", "reason": f"couldn't get the news: {e}"}
    items = []
    for it in root.iter("item"):
        title = it.findtext("title") or ""
        source = it.findtext("source") or ""
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3]
        items.append({"headline": title, "source": source, "published": (it.findtext("pubDate") or "")[:22]})
        if len(items) >= n:
            break
    return {"status": "ok", "topic": topic or "top stories", "headlines": items,
            "note": "Read out the three or four most interesting headlines briefly, with the outlet."}


def _symbol(name):
    if re.fullmatch(r"[A-Z^][A-Z0-9.\-=^]{0,9}", name.strip()):
        return name.strip()
    r = requests.get("https://query2.finance.yahoo.com/v1/finance/search", headers=UA, timeout=8,
                     params={"q": name, "quotesCount": 1, "newsCount": 0})
    q = r.json().get("quotes") or []
    return q[0]["symbol"] if q else None


def stock(name):
    if not online():
        return OFFLINE
    try:
        sym = _symbol(name)
        if not sym:
            return {"status": "not_found", "reason": f"No stock or crypto matching '{name}'."}
        r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}", headers=UA, timeout=8,
                         params={"range": "1d", "interval": "5m"})
        meta = r.json()["chart"]["result"][0]["meta"]
        price, prev = meta.get("regularMarketPrice"), meta.get("chartPreviousClose") or meta.get("previousClose")
        change = (price - prev) / prev * 100 if price and prev else None
        return {"status": "ok", "symbol": sym, "name": meta.get("longName") or meta.get("shortName") or sym,
                "price": round(price, 2) if price else None, "currency": meta.get("currency"),
                "change_today_percent": round(change, 2) if change is not None else None,
                "note": "Information only, not financial advice."}
    except Exception as e:
        return {"status": "error", "reason": f"couldn't get the price: {e}"}
