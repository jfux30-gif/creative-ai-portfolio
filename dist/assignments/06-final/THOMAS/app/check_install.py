"""Check that everything THOMAS needs for each ability is installed and working on this PC.

    .venv\\Scripts\\python.exe check_install.py

setup.ps1 runs this at the end. Each line is one ability: [ok] works, [!!] broken (with how to fix it),
[--] an optional extra that isn't set up (fine to leave).
"""
import os
import subprocess
import sys
import warnings

warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)
results = []


def check(name, fn, optional=False):
    try:
        ok, detail = fn()
    except Exception as e:
        ok, detail = False, f"{type(e).__name__}: {e}"[:160]
    mark = "[ok]" if ok else ("[--]" if optional else "[!!]")
    results.append((mark, name, detail))
    print(f"  {mark} {name}" + (f": {detail}" if detail else ""), flush=True)


def ps(cmd, timeout=30):
    r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=timeout,
                       creationflags=0x08000000)
    return r.stdout.strip()


import config  # noqa: E402


def _ollama_models():
    import requests
    tags = requests.get(config.OLLAMA_URL + "/api/tags", timeout=10).json()["models"]
    return {m["name"] for m in tags} | {m["name"].removesuffix(":latest") for m in tags}


def brain():
    have = _ollama_models()
    return (config.MODEL in have, f"{config.MODEL}" if config.MODEL in have else
            f"{config.MODEL} isn't downloaded. Run Install THOMAS.bat again")


def game_brain():
    have = _ollama_models()
    return (config.GAME_MODEL in have, config.GAME_MODEL if config.GAME_MODEL in have else
            f"{config.GAME_MODEL} isn't downloaded. Run Install THOMAS.bat again")


def embed():
    have = _ollama_models()
    m = getattr(config, "EMBED_MODEL", "nomic-embed-text")
    return (m in have, m if m in have else f"{m} isn't downloaded. Run Install THOMAS.bat again")


def hearing():
    from faster_whisper import WhisperModel
    WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8")
    return True, f"Whisper {config.WHISPER_MODEL}"


def microphone():
    import sounddevice as sd
    dev = sd.query_devices(kind="input")
    return (dev["max_input_channels"] > 0, dev["name"])


def voice():
    import numpy as np
    from kokoro_onnx import Kokoro
    for f in (config.KOKORO_MODEL, config.KOKORO_VOICES):
        if not os.path.exists(f):
            return False, f"{os.path.basename(f)} is missing. Run Install THOMAS.bat again"
    audio, sr = Kokoro(config.KOKORO_MODEL, config.KOKORO_VOICES).create("Ready.", voice=config.VOICE, speed=1.0,
                                                                         lang="en-gb")
    return (np.asarray(audio).size > sr * 0.2, f"Kokoro, voice {config.VOICE}")


def speakers():
    import sounddevice as sd
    dev = sd.query_devices(kind="output")
    return (dev["max_output_channels"] > 0, dev["name"])


def window():
    keys = [r"HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
            r"HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
            r"HKCU:\Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"]
    v = ps("; ".join(f"(Get-ItemProperty '{k}' -ErrorAction SilentlyContinue).pv" for k in keys))
    v = next((x for x in v.split() if x and x != "0.0.0.0"), "")
    import webview  # noqa: F401
    return (bool(v), f"WebView2 {v}" if v else "WebView2 is missing. Run Install THOMAS.bat again")


def screen_reading():
    import PIL  # noqa: F401
    import uiautomation  # noqa: F401
    langs = ps("[void][Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]; "
               "([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object { $_.LanguageTag }) "
               "-join ', '")
    return (bool(langs), f"text recognition: {langs}" if langs else
            "Windows text recognition is missing (Settings > Time & language > Language > add English with "
            "'Optical character recognition'). Most apps still work without it")


def apps_and_windows():
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        return (bool(auto.GetRootControl().Name or True), "")


def sound_control():
    import comtypes
    from pycaw.pycaw import AudioUtilities
    comtypes.CoInitialize()
    return (AudioUtilities.GetSpeakers() is not None, "")


def desktops():
    from pyvda import VirtualDesktop
    return (VirtualDesktop.current().number >= 1, "")


def documents():
    import docx  # noqa: F401
    import pypdf  # noqa: F401
    return True, ""


def google():
    import google_auth_oauthlib  # noqa: F401
    import googleapiclient  # noqa: F401
    if os.path.exists(os.path.join(HERE, "google_token.json")):
        return True, "connected"
    return False, "not set up yet. Say \"Thomas, help me set up my email\" if you want it"


def gpu_stats():
    out = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, timeout=10,
                         creationflags=0x08000000).stdout.strip()
    return (bool(out), out.splitlines()[0].split(" (UUID")[0] if out else "only on NVIDIA graphics cards")


def discord():
    p = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Discord")
    return (os.path.isdir(p), "Discord app found" if os.path.isdir(p) else "the Discord desktop app isn't installed")


if __name__ == "__main__":
    print("Checking each of THOMAS's abilities on this PC:")
    check("Thinking (main brain)", brain)
    check("Game mode (light brain)", game_brain)
    check("Finding files by meaning", embed)
    check("Hearing you (speech recognition)", hearing)
    check("Microphone", microphone)
    check("Speaking (his voice)", voice)
    check("Speakers", speakers)
    check("His window and web research (WebView2)", window)
    check("Reading your screen", screen_reading)
    check("Controlling apps and windows", apps_and_windows)
    check("Volume and sound output", sound_control)
    check("Virtual desktops", desktops)
    check("Reading PDFs and Word files", documents)
    check("Gmail and Google Calendar (optional)", google, optional=True)
    check("Graphics card stats (optional)", gpu_stats, optional=True)
    check("Discord messages and calls (optional)", discord, optional=True)
    broken = [r for r in results if r[0] == "[!!]"]
    if broken:
        print(f"\n{len(broken)} thing(s) need fixing (see [!!] above). Everything else is ready.")
    else:
        print("\nEverything THOMAS needs is installed.")
