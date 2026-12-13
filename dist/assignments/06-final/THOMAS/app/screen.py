"""Screen reading: "Thomas, what's this?" / "explain this error" / "summarise this page".

THOMAS finds the window you were looking at (the topmost real window that isn't THOMAS himself, so it works even
while he's full screen), captures it even if he's covering it, and reads the text with Windows' built-in OCR
(Windows.Media.Ocr: offline, no downloads). Qwen then answers from that text. Nothing leaves the PC, the image
is deleted straight away, and the text isn't written to the logs."""
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import tempfile
import time

import config

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
dwmapi = ctypes.windll.dwmapi
SKIP_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow",
                "Windows.UI.Core.CoreWindow", "ApplicationFrameWindow_Placeholder", "XamlExplorerHostIslandWindow"}
GW_HWNDNEXT, GWL_EXSTYLE, WS_EX_TOOLWINDOW = 2, -20, 0x00000080


def _title(h):
    n = user32.GetWindowTextLengthW(h)
    b = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(h, b, n + 1)
    return b.value


def _class(h):
    b = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(h, b, 256)
    return b.value


def _cloaked(h):
    """Windows on another virtual desktop (or hidden UWP shells) are 'cloaked'."""
    v = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(v), ctypes.sizeof(v))
    return v.value != 0


def _rect(h):
    r = wt.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _pid(h):
    p = wt.DWORD()
    user32.GetWindowThreadProcessId(h, ctypes.byref(p))
    return p.value


def windows_in_front_order():
    """Visible, real app windows from front to back (not THOMAS, not the desktop or taskbar)."""
    own = os.getpid()
    out = []
    h = user32.GetTopWindow(None)
    while h:
        if user32.IsWindowVisible(h) and not user32.IsIconic(h) and not _cloaked(h):
            title, cls = _title(h), _class(h)
            l, t, r, b = _rect(h)
            ex = user32.GetWindowLongW(h, GWL_EXSTYLE)
            if title and cls not in SKIP_CLASSES and not (ex & WS_EX_TOOLWINDOW) and r - l > 200 and b - t > 150 \
                    and _pid(h) != own and title != config.NAME:
                out.append(h)
        h = user32.GetWindow(h, GW_HWNDNEXT)
    return out


def pick_window(which=""):
    """The window he means: one whose title contains `which` (e.g. 'discord'), else the one in front."""
    wins = windows_in_front_order()
    if which:
        w = which.lower()
        for h in wins:
            if w in _title(h).lower():
                return h
    return wins[0] if wins else None


def _gdi():
    """Private, fully typed user32/gdi32 handles: GDI handles are 64-bit and overflow ctypes' default int."""
    if "_GDI_HANDLES" not in globals():
        u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        u.GetWindowDC.argtypes, u.GetWindowDC.restype = [wt.HWND], wt.HDC
        u.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
        u.PrintWindow.argtypes, u.PrintWindow.restype = [wt.HWND, wt.HDC, wt.UINT], wt.BOOL
        g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [wt.HDC], wt.HDC
        g.CreateCompatibleBitmap.argtypes, g.CreateCompatibleBitmap.restype = [wt.HDC, ctypes.c_int, ctypes.c_int], wt.HBITMAP
        g.SelectObject.argtypes, g.SelectObject.restype = [wt.HDC, wt.HGDIOBJ], wt.HGDIOBJ
        g.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT]
        g.DeleteObject.argtypes = [wt.HGDIOBJ]
        g.DeleteDC.argtypes = [wt.HDC]
        globals()["_GDI_HANDLES"] = (u, g)
    return globals()["_GDI_HANDLES"]


def capture(hwnd, path):
    """Save an image of the window, even if THOMAS (or anything else) is covering it."""
    try:
        user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))   # real pixels on high-DPI screens
    except Exception:
        pass
    l, t, r, b = _rect(hwnd)
    w, h = r - l, b - t
    u, g = _gdi()
    hdc_win = u.GetWindowDC(hwnd)
    hdc = g.CreateCompatibleDC(hdc_win)
    bmp = g.CreateCompatibleBitmap(hdc_win, w, h)
    g.SelectObject(hdc, bmp)
    ok = u.PrintWindow(hwnd, hdc, 2)                            # 2 = PW_RENDERFULLCONTENT (Chrome, Discord...)
    from PIL import Image

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                    ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                    ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                    ("biClrImportant", wt.DWORD)]
    bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    g.GetDIBits(hdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    g.DeleteObject(bmp)
    g.DeleteDC(hdc)
    u.ReleaseDC(hwnd, hdc_win)
    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
    if max(img.size) > 4000:                                    # the OCR engine's size limit
        img.thumbnail((4000, 4000))
    img.save(path)
    return bool(ok), img.size


_OCR = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and
  $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }
[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime] | Out-Null
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($args[0])) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bmp = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
# no text-recognition pack for this PC's display language: use any installed one (English first)
if (-not $engine) {
  $langs = @([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages)
  $pick = ($langs | Where-Object { $_.LanguageTag -like 'en*' } | Select-Object -First 1)
  if (-not $pick) { $pick = $langs | Select-Object -First 1 }
  if ($pick) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($pick) }
}
if (-not $engine) { Write-Error "no OCR language installed"; exit 3 }
$res = Await ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
$stream.Dispose()
foreach ($line in $res.Lines) { $line.Text }
"""


def ocr(path, timeout=30):
    script = os.path.join(tempfile.gettempdir(), "thomas_ocr.ps1")
    if not os.path.exists(script) or open(script, encoding="utf-8").read() != _OCR:
        with open(script, "w", encoding="utf-8") as f:
            f.write(_OCR)
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, path],
                       capture_output=True, timeout=timeout, creationflags=0x08000000)
    if r.returncode == 3:
        raise RuntimeError("Windows' text recognition isn't installed on this PC (Settings > Time & language > "
                           "Language: add English with the 'Optical character recognition' option, or run the "
                           "THOMAS installer again)")
    return r.stdout.decode("utf-8", "replace").strip()


def app_text(hwnd, limit=3.0):
    """The window's own text through Windows accessibility (exact: Notepad, Chrome pages, Discord, Word...).
    Returns '' if the app doesn't offer it or it takes too long."""
    import threading
    out = {"text": ""}

    def work():
        try:
            import uiautomation as auto
            with auto.UIAutomationInitializerInThread():
                root = auto.ControlFromHandle(hwnd)
                best = ""
                t_end = time.time() + limit
                for c, _ in auto.WalkControl(root, maxDepth=25):
                    if time.time() > t_end:
                        break
                    if c.ControlTypeName not in ("DocumentControl", "EditControl"):
                        continue
                    try:
                        t = c.GetTextPattern().DocumentRange.GetText(40000)
                    except Exception:
                        try:
                            t = c.GetValuePattern().Value
                        except Exception:
                            t = ""
                    if t and len(t) > len(best):
                        best = t
                out["text"] = best
        except Exception:
            pass
    th = threading.Thread(target=work, daemon=True)
    th.start()
    th.join(limit + 1)
    t = out["text"].replace("\r\n", "\n").replace("\r", "\n")
    return t.strip()


def _prepare_for_ocr(path):
    """Black text on white, enlarged: Windows OCR reads that far better than light-on-dark themes."""
    from PIL import Image, ImageOps, ImageStat
    img = Image.open(path).convert("L")
    if ImageStat.Stat(img).mean[0] < 110:                       # dark theme: invert
        img = ImageOps.invert(img)
    scale = min(2.0, 4000 / max(img.size))
    if scale > 1.05:
        img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    img = ImageOps.autocontrast(img)
    img.save(path)


def read(which=""):
    """-> {"window": title, "text": what's written in it} or an error."""
    t0 = time.time()
    hwnd = pick_window(which)
    if not hwnd:
        return {"status": "error", "reason": "There's no window open behind me to read."
                + (f" Nothing called '{which}' is open." if which else "")}
    title = _title(hwnd)
    text = app_text(hwnd)
    if len(text) >= 40:                                         # the app gave its exact text: no OCR needed
        return {"status": "ok", "window": title, "text": text[:7000], "chars": len(text), "how": "app text",
                "seconds": round(time.time() - t0, 1)}
    fd, path = tempfile.mkstemp(suffix=".png", prefix="thomas_screen_")
    os.close(fd)
    try:
        ok, size = capture(hwnd, path)
        _prepare_for_ocr(path)
        text = ocr(path)
    except Exception as e:
        return {"status": "error", "reason": f"Couldn't read the screen: {e}"[:200]}
    finally:
        try:
            os.remove(path)                                     # the image never stays on disk
        except OSError:
            pass
    if not text:
        return {"status": "error", "window": title, "reason": "I couldn't make out any text in that window (it may "
                "be a game, a video or an image)."}
    return {"status": "ok", "window": title, "text": text[:7000], "chars": len(text), "how": "OCR",
            "seconds": round(time.time() - t0, 1)}
