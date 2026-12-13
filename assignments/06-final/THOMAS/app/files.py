"""File intelligence: find files by what they're about (not just their name), read documents, create files,
tidy folders. A small search-by-meaning model (nomic-embed-text, on the CPU) builds an index of your
Documents, Desktop and Downloads in the background; it's refreshed every few hours."""
import datetime as dt
import json
import os
import re
import shutil
import threading
import time

import numpy as np
import requests

import config
import log

HOME = os.path.expanduser("~")
INDEX_META = os.path.join(config.HERE, "file_index.json")
INDEX_VECS = os.path.join(config.HERE, "file_index.npy")
EMBED_MODEL = getattr(config, "EMBED_MODEL", "nomic-embed-text")
TEXT_EXT = {".txt", ".md", ".py", ".js", ".ts", ".lua", ".luau", ".json", ".csv", ".html", ".css", ".ini", ".cfg",
            ".yaml", ".yml", ".xml", ".log", ".bat", ".ps1", ".java", ".cs", ".cpp", ".c", ".h", ".rtf", ".srt"}
DOC_EXT = {".docx", ".pdf", ".pptx"}
SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "site-packages", "appdata", ".cache", "cache",
             "temp", "tmp", "$recycle.bin", "library", "packages", "build", "dist", "obj", "bin", ".vs", ".idea",
             # app / game data that lives in Documents but isn't yours to search
             "paradox interactive", "adobe", "wondershare", "my games", "maya", "klei", "codex", "rockstar games",
             "electronic arts", "battlefield 2042", "call of duty", "overwolf", "zoom", "windowspowershell",
             "powershell", "visual studio 2022", "iisexpress", "sound recordings", "custom office templates",
             "fl studio", "image-line", "native instruments", "ableton", "obs-studio", "blackmagic design",
             "roblox", "unreal projects", "nvidia corporation", "logs", "savegames", "saves", "save games",
             "mods", "shadercache", "crashdumps", "steamapps"}
PER_FOLDER = 1500        # no single top-level folder can fill the whole index
MAX_FILES = 15000

_lock = threading.RLock()
_meta, _vecs = [], None          # parallel: [{"path", "mtime", "kind"}], np.array (n, d)
_state = {"indexing": False, "last": 0, "error": None}


def folders():
    out = []
    for f in getattr(config, "FILE_FOLDERS", ["Documents", "Desktop", "Downloads"]):
        p = f if os.path.isabs(f) else os.path.join(HOME, f)
        if os.path.isdir(p):
            out.append(p)
        od = os.path.join(HOME, "OneDrive", f)         # OneDrive-backed Desktop/Documents
        if not os.path.isabs(f) and os.path.isdir(od) and od not in out:
            out.append(od)
    return out


# ------------------------------------------------------------------ reading text out of files
def extract_text(path, limit=8000):
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in TEXT_EXT:
            with open(path, encoding="utf-8", errors="ignore") as f:
                return f.read(limit)
        if ext == ".docx":
            import docx
            return "\n".join(p.text for p in docx.Document(path).paragraphs)[:limit]
        if ext == ".pdf":
            from pypdf import PdfReader
            out = ""
            for page in PdfReader(path).pages[:15]:
                out += (page.extract_text() or "") + "\n"
                if len(out) > limit:
                    break
            return out[:limit]
        if ext == ".pptx":
            import zipfile
            with zipfile.ZipFile(path) as z:
                xml = " ".join(z.read(n).decode("utf8", "ignore") for n in z.namelist()
                               if n.startswith("ppt/slides/slide"))
            return re.sub(r"<[^>]+>", " ", xml)[:limit]
    except Exception:
        return ""
    return ""


# ------------------------------------------------------------------ embeddings
def _embed(texts, query=False):
    prefix = "search_query: " if query else "search_document: "
    r = requests.post(config.OLLAMA_URL + "/api/embed", timeout=300,
                      json={"model": EMBED_MODEL, "input": [prefix + t[:2000] for t in texts],
                            "keep_alive": "10m", "options": {"num_gpu": 0}})    # CPU: leave the GPU to the brain
    r.raise_for_status()
    v = np.array(r.json()["embeddings"], dtype=np.float32)
    return v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-9)


def _describe(path, kind):
    name = os.path.basename(path)
    rel = os.path.relpath(os.path.dirname(path), HOME)
    words = re.sub(r"[_\-.]+", " ", os.path.splitext(name)[0])
    text = f"{'Folder' if kind == 'dir' else 'File'}: {name} ({words})\nLocation: {rel}\n"
    if kind == "file" and os.path.getsize(path) < 30_000_000:
        ext = os.path.splitext(path)[1].lower()
        if ext in TEXT_EXT or ext in DOC_EXT:
            text += extract_text(path, 1200)
    return text


def _walk():
    for root in folders():
        per = {}
        for dirpath, dirnames, filenames in os.walk(root):
            depth = dirpath[len(root):].count(os.sep)
            top = dirpath[len(root):].strip(os.sep).split(os.sep)[0]
            if os.path.normcase(dirpath).startswith(os.path.normcase(config.HERE)):     # THOMAS's own code
                dirnames[:] = []
                continue
            if per.get(top, 0) > PER_FOLDER:
                dirnames[:] = []
                continue
            per[top] = per.get(top, 0) + len(filenames) + len(dirnames)
            dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith(".") and depth < 6]
            for d in dirnames:
                yield os.path.join(dirpath, d), "dir"
            for f in filenames:
                if not f.startswith(("~$", ".")) and not f.lower().endswith((".tmp", ".crdownload", ".lnk", ".ini")):
                    yield os.path.join(dirpath, f), "file"


def _load():
    global _meta, _vecs
    try:
        with open(INDEX_META, encoding="utf-8") as f:
            meta = json.load(f)
        vecs = np.load(INDEX_VECS)
        if len(meta) == len(vecs):
            _meta, _vecs = meta, vecs
    except Exception:
        pass


def rebuild():
    """(Re)index the folders. Only new or changed files get embedded again."""
    global _meta, _vecs
    if _state["indexing"]:
        return
    _state["indexing"] = True
    try:
        with _lock:
            old = {m["path"]: (m, _vecs[i]) for i, m in enumerate(_meta)} if _vecs is not None else {}
        meta, vecs, todo = [], [], []
        for n, (path, kind) in enumerate(_walk()):
            if n >= MAX_FILES:
                break
            try:
                mt = os.path.getmtime(path)
            except OSError:
                continue
            prev = old.get(path)
            if prev and abs(prev[0]["mtime"] - mt) < 1:
                meta.append(prev[0])
                vecs.append(prev[1])
            else:
                todo.append({"path": path, "mtime": mt, "kind": kind})
        for i in range(0, len(todo), 32):
            batch = todo[i:i + 32]
            try:
                v = _embed([_describe(m["path"], m["kind"]) for m in batch])
            except Exception as e:
                _state["error"] = str(e)[:200]
                log.error("file index embed")
                break
            meta += batch
            vecs += list(v)
            if i % 640 == 0:
                time.sleep(0.05)
        if vecs:
            arr = np.vstack(vecs).astype(np.float32)
            with _lock:
                _meta, _vecs = meta, arr
            with open(INDEX_META, "w", encoding="utf-8") as f:
                json.dump(meta, f)
            np.save(INDEX_VECS, arr)
        _state["last"] = time.time()
        log.event("file_index", files=len(meta), embedded=len(todo))
    finally:
        _state["indexing"] = False


def start_background(every_hours=4):
    _load()

    def loop():
        time.sleep(60)                              # let THOMAS finish starting up first
        while True:
            try:
                rebuild()
            except Exception:
                log.error("file index")
            time.sleep(every_hours * 3600)
    threading.Thread(target=loop, daemon=True, name="file-index").start()


# ------------------------------------------------------------------ search
def _when(ts):
    return dt.datetime.fromtimestamp(ts).strftime("%b %d %Y")


def search(query, n=6, kind=None):
    """Best matches for a description: meaning first, filename words as a boost."""
    words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2]
    with _lock:
        meta, vecs = list(_meta), _vecs
    scored = []
    if vecs is not None and len(meta):
        try:
            q = _embed([query], query=True)[0]
            sims = vecs @ q
        except Exception:
            sims = np.zeros(len(meta))
        for i, m in enumerate(meta):
            if kind and m["kind"] != kind:
                continue
            name = os.path.basename(m["path"]).lower()
            boost = 0.08 * sum(w in name for w in words)
            scored.append((float(sims[i]) + boost, m))
    else:                                           # no index yet: plain filename search
        for path, k in _walk():
            if kind and k != kind:
                continue
            name = os.path.basename(path).lower()
            hits = sum(w in name for w in words)
            if hits:
                scored.append((hits, {"path": path, "kind": k, "mtime": os.path.getmtime(path)}))
    scored.sort(key=lambda x: -x[0])
    out = []
    for score, m in scored[:n]:
        if not os.path.exists(m["path"]):
            continue
        out.append({"name": os.path.basename(m["path"]), "type": "folder" if m["kind"] == "dir" else "file",
                    "folder": os.path.relpath(os.path.dirname(m["path"]), HOME), "path": m["path"],
                    "modified": _when(m["mtime"])})
    return out


def status():
    return {"indexed_items": len(_meta), "indexing_now": _state["indexing"],
            "last_indexed": _when(_state["last"]) if _state["last"] else "not yet", "error": _state["error"],
            "folders": folders()}


def resolve(path_or_name):
    """A full path, or the best match for a name/description."""
    p = os.path.expandvars(os.path.expanduser(path_or_name or ""))
    if os.path.exists(p):
        return p
    hits = search(path_or_name, n=1)
    return hits[0]["path"] if hits else None


# ------------------------------------------------------------------ doing things with files
def create(name, content, folder="Documents"):
    base = folder if os.path.isabs(folder) else os.path.join(HOME, folder)
    if not os.path.isdir(base):
        base = os.path.join(HOME, "Documents")
    name = re.sub(r'[<>:"/\\|?*]', "", name).strip() or "THOMAS note"
    if not os.path.splitext(name)[1]:
        name += ".txt"
    path = os.path.join(base, name)
    if os.path.exists(path):
        return {"status": "error", "reason": f"{name} already exists there; pick another name or edit it."}
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return {"status": "created", "path": path}


def append(path_or_name, text):
    p = resolve(path_or_name)
    if not p or not os.path.isfile(p) or os.path.splitext(p)[1].lower() not in TEXT_EXT:
        return {"status": "error", "reason": "I can only add to plain text files (txt, md...)."}
    with open(p, "a", encoding="utf-8") as f:
        f.write(("\n" if not text.startswith("\n") else "") + text)
    return {"status": "added", "path": p}


SORT = {"Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".heic", ".psd"},
        "Videos": {".mp4", ".mov", ".mkv", ".avi", ".webm", ".wmv"},
        "Audio": {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac"},
        "Documents": {".pdf", ".docx", ".doc", ".txt", ".md", ".pptx", ".xlsx", ".csv", ".rtf", ".odt"},
        "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
        "Installers": {".exe", ".msi", ".msix", ".appx"},
        "3D and Design": {".blend", ".fbx", ".obj", ".glb", ".gltf", ".stl", ".rbxl", ".rbxm", ".aep", ".prproj"},
        "Code": {".py", ".js", ".ts", ".lua", ".luau", ".json", ".html", ".css", ".cs", ".cpp"}}


def plan_tidy(folder="Downloads"):
    base = folder if os.path.isabs(folder) else os.path.join(HOME, folder)
    if not os.path.isdir(base):
        return None, {"status": "error", "reason": f"No folder called {folder}."}
    moves = []
    for e in os.scandir(base):
        if not e.is_file() or e.name.lower().endswith((".crdownload", ".part", ".tmp")):
            continue
        ext = os.path.splitext(e.name)[1].lower()
        group = next((g for g, exts in SORT.items() if ext in exts), "Other")
        moves.append((e.path, os.path.join(base, group, e.name)))
    counts = {}
    for _, dst in moves:
        g = os.path.basename(os.path.dirname(dst))
        counts[g] = counts.get(g, 0) + 1
    return moves, {"status": "drafted_not_sent", "folder": base, "files_to_move": len(moves), "into": counts,
                   "note": "Nothing moved yet. Say how many files go into which folders and ask to go ahead."}


def do_tidy(moves):
    done, undo = 0, []
    for src, dst in moves:
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            final = dst
            k = 1
            while os.path.exists(final):
                root, ext = os.path.splitext(dst)
                final = f"{root} ({k}){ext}"
                k += 1
            shutil.move(src, final)
            undo.append([final, src])
            done += 1
        except Exception:
            pass
    if undo:
        with open(os.path.join(config.HERE, "last_tidy_undo.json"), "w", encoding="utf-8") as f:
            json.dump(undo, f)
    return {"status": "done", "moved": done}
