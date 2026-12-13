"""THOMAS's mouth (Kokoro TTS + room effect) and ears (Whisper + wake word)."""
import collections
import queue
import re
import threading
import time

import numpy as np
import sounddevice as sd

import config
import log


# ======================================================================= MOUTH
class Speaker:
    def __init__(self):
        self.kokoro = None
        self.error = None
        self.ready = threading.Event()
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        try:
            from kokoro_onnx import Kokoro
            self.kokoro = Kokoro(config.KOKORO_MODEL, config.KOKORO_VOICES)
            self.kokoro.create("Ready.", voice=config.VOICE, speed=config.VOICE_SPEED, lang="en-gb")  # warm up
        except Exception as e:
            self.error = str(e)
            log.error("voice (Kokoro) failed to load")
        self.ready.set()

    def synth(self, text):
        """Returns (audio float32, sample_rate) or (None, 0) if the voice isn't available."""
        self.ready.wait(60)
        if not self.kokoro:
            return None, 0
        audio, sr = self.kokoro.create(text, voice=config.VOICE, speed=config.VOICE_SPEED, lang="en-gb")
        return self._room(np.asarray(audio, dtype=np.float32), sr), sr

    @staticmethod
    def _room(x, sr):
        """Light 'speaking through room speakers' treatment: trim lows + short reverb tail."""
        n = max(1, sr // 140)
        lows = np.convolve(x, np.ones(n, dtype=np.float32) / n, mode="same")
        dry = x - 0.55 * lows
        if config.REVERB > 0:
            t = np.arange(int(sr * 0.45)) / sr
            rng = np.random.default_rng(7)
            ir = (rng.standard_normal(t.size) * np.exp(-t / 0.085)).astype(np.float32)
            ir[: int(sr * 0.012)] = 0                      # small pre-delay
            size = 1 << int(np.ceil(np.log2(dry.size + ir.size)))
            wet = np.fft.irfft(np.fft.rfft(dry, size) * np.fft.rfft(ir, size), size)[: dry.size + ir.size]
            wet /= (np.abs(wet).max() + 1e-9)
            out = np.zeros(wet.size, dtype=np.float32)
            out[: dry.size] = dry
            out += config.REVERB * wet * np.abs(dry).max()
        else:
            out = dry
        return (0.9 * out / (np.abs(out).max() + 1e-9)).astype(np.float32)

    @staticmethod
    def envelope(audio, sr, frame_ms=33):
        """Loudness per frame (0..1) so the orb moves exactly with the voice."""
        hop = int(sr * frame_ms / 1000)
        frames = audio[: len(audio) // hop * hop].reshape(-1, hop)
        rms = np.sqrt((frames ** 2).mean(axis=1))
        rms = rms / (rms.max() + 1e-9)
        return [round(float(v), 2) for v in rms]

    @staticmethod
    def play(audio, sr):
        sd.play(audio, sr)
        sd.wait()

    @staticmethod
    def stop():
        sd.stop()


# ======================================================================== EARS
# Names Whisper wouldn't otherwise know; this nudges it to spell them correctly.
# Your own names, friends and slang come from personal.json ("speech_words", "speech_fixes").
import personal  # noqa: E402
VOCAB_HINT = ", ".join(dict.fromkeys(["Thomas"] + [w for w in [personal.name()] + list(personal.get("speech_words")) if w]
                                     + ["YouTube Music", "Qwen", "Discord server", "playlist"])) + "."
# Common mishearings -> correct names
FIXES = [(w, r) for w, r in personal.get("speech_fixes")]


def _no_repeats(text):
    """Whisper sometimes echoes the user's name from the hint ("Alex, Alex, Alex"): keep just one."""
    n = personal.name()
    return re.sub(rf"\b({re.escape(n)})(\W+{re.escape(n)}\b)+", r"\1", text) if n else text

JUNK = {"", "you", "thank you", "thanks for watching", "thank you for watching", "bye", "okay", "so", "uh", "um"}


class Listener:
    """Always-on mic. Speech is transcribed locally; commands need the wake word,
    except during the short follow-up window right after THOMAS speaks."""

    def __init__(self, on_command, on_wake, is_busy, on_status, is_speaking=lambda: False, on_barge=lambda: None):
        self.on_command, self.on_wake, self.is_busy, self.on_status = on_command, on_wake, is_busy, on_status
        self.is_speaking, self.on_barge = is_speaking, on_barge
        self.barging = False
        self.in_call = False      # on a Discord call: only respond when called by name
        self.enabled = config.MIC_ON_AT_START
        self.awake_until = 0.0
        self.model = None
        self.error = None
        from concurrent.futures import ThreadPoolExecutor
        self._pieces = ThreadPoolExecutor(max_workers=1, thread_name_prefix="whisper-piece")
        threading.Thread(target=self._run, daemon=True).start()

    def _load(self):
        from faster_whisper import WhisperModel
        try:
            m = WhisperModel(config.WHISPER_MODEL, device=config.WHISPER_DEVICE, cpu_threads=getattr(config, "WHISPER_THREADS", 8),
                             compute_type="int8" if config.WHISPER_DEVICE == "cpu" else "float16")
            list(m.transcribe(np.zeros(16000, dtype=np.float32), language="en")[0])
        except Exception:
            m = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8",
                             cpu_threads=getattr(config, "WHISPER_THREADS", 8))
        self.model = m

    def _run(self):
        try:
            self._load()
            self._loop()
        except Exception as e:
            self.error = str(e)
            log.error("microphone / Whisper")
            self.on_status(f"MIC OFFLINE: {e}"[:80])

    def _loop(self):
        sr, block = 16000, 480                     # 30 ms blocks
        q = queue.Queue()
        # every block is timestamped, so nothing you say is lost while a sentence is being transcribed
        stream = sd.InputStream(samplerate=sr, channels=1, dtype="float32", blocksize=block,
                                callback=lambda data, *_: q.put((time.time(), data[:, 0].copy())))
        noise, speaking, silent, buf = 0.004, False, 0, []
        end_blocks = int(config.END_OF_SPEECH_SILENCE / 0.03)
        micro_blocks = int(getattr(config, "MID_SENTENCE_PAUSE", 0.24) / 0.03)
        pieces, cut = [], 0                         # pieces already being transcribed while you talk
        pre = collections.deque(maxlen=12)          # keep ~0.36 s before speech starts
        held = None                                 # finished chunk waiting to see if you keep talking
        with stream:
            loud = 0
            while True:
                tb, b = q.get()
                rms = float(np.sqrt(np.mean(b * b)) + 1e-9)
                if held and not speaking and tb > held["deadline"]:
                    self._dispatch(held)            # you really are done: answer now
                    held = None
                    while not q.empty():            # anything after this belongs to THOMAS's turn
                        q.get_nowait()
                    continue
                if not self.enabled:
                    speaking, buf, held = False, [], None
                    continue
                if self.is_busy() and not self.barging and not held:
                    speaking, buf = False, []
                    # Talking over THOMAS: your voice must be clearly louder than his echo in the mic
                    # for ~0.25 s, then he stops and this becomes your next command.
                    if config.BARGE_IN and self.is_speaking():
                        pre.append(b)
                        loud = loud + 1 if rms > max(noise * config.BARGE_IN_FACTOR, config.BARGE_IN_MIN) else max(0, loud - 1)
                        if loud >= 8:
                            loud = 0
                            self.barging = True
                            self.on_barge()
                            # talking over his answer to you: what you say next is for him. Talking over an
                            # announcement, or anything during a Discord call: he just stops (friends' voices
                            # and game audio aren't requests)
                            if getattr(self, "barge_followup", True) and not self.in_call:
                                self.awake_until = time.time() + 30
                            speaking, silent, buf = True, 0, list(pre)
                            self._started = tb
                    else:
                        loud = 0
                    continue
                if not speaking:
                    if rms < noise * 2.5:
                        noise = 0.97 * noise + 0.03 * rms
                    pre.append(b)
                    if rms > max(noise * 3.2, 0.010):
                        speaking, silent, buf = True, 0, list(pre)
                        pieces, cut = [], 0
                        if not held:
                            self._started = tb
                else:
                    buf.append(b)
                    silent = silent + 1 if rms < max(noise * 2.2, 0.007) else 0
                    # a small pause mid-sentence: start transcribing what's been said so far, in the background
                    if getattr(config, "TRANSCRIBE_WHILE_TALKING", True) and silent == micro_blocks and \
                            (len(buf) - cut) * 0.03 >= 1.5 and not (silent > end_blocks):
                        piece = np.concatenate(buf[cut:])
                        prompt = VOCAB_HINT
                        pieces.append(self._pieces.submit(self._piece_text, piece, prompt))
                        cut = len(buf)
                    if silent > end_blocks or len(buf) > 1000:   # pause, or 30 s max
                        speaking = False
                        audio = np.concatenate(buf)
                        tail = np.concatenate(buf[cut:]) if pieces and cut < len(buf) else None
                        buf = []
                        if audio.size > sr * 0.4:
                            if pieces:                   # most of it is already transcribed: just the last bit
                                t0 = time.time()
                                done = [f.result() for f in pieces]
                                last = self._piece_text(tail, VOCAB_HINT) if tail is not None and \
                                    tail.size > sr * 0.3 else ""
                                text = " ".join(x for x in done + [last] if x).strip()
                                text = self._fix(text)
                                info = {"audio_sec": round(audio.size / sr, 1),
                                        "transcribe_sec": round(time.time() - t0, 2), "pieces": len(pieces) + 1}
                            else:
                                text, info = self._transcribe(audio)
                            pieces, cut = [], 0
                            if text:
                                if held:                 # you kept going: stitch the pieces together
                                    text = held["text"].rstrip(" .-—…") + " " + text
                                    info["audio_sec"] += held["info"]["audio_sec"]
                                    info["stitched"] = True
                                wait = config.UNFINISHED_WAIT if self._unfinished(text) else \
                                    (getattr(config, "INSTANT_WAIT", 0.15) if self._is_instant(text)
                                     else config.FINISHED_WAIT)
                                held = {"text": text, "info": info, "deadline": tb + wait}
                        self.barging = False

    UNFINISHED_END = re.compile(
        r"(\.\.\.|…|-|—|,)\s*$|\b(and|but|so|just|to|the|a|an|like|um|uh|that|because|or|if|with|for|of|"
        r"my|your|his|her|their|let|i|i'm|is|are|was|then|when|what|about|maybe|also|cuz|cause|basically)\W*$", re.I)

    def _is_instant(self, text):
        """A short, clear command THOMAS does in code ('pause', 'move to the top right'): answer right away."""
        try:
            import brain
            import instant
            words = "|".join(config.WAKE_WORDS)
            t = re.sub(rf"^\W*(hey|okay|ok|yo)?\s*\b({words})\b[\s,.!?]*", "", text, flags=re.I).strip()
            t = re.sub(rf"[\s,]*\b({words})\b[\s.!?]*$", "", t, flags=re.I).strip()
            if instant.match(t):
                return True
            B = brain.Brain
            return bool(B.MOVE_TO.match(t) or B.MOVE_FULL.match(t) or B.MOVE_SIZE_TO.match(t))
        except Exception:
            return False

    def _piece_text(self, audio, prompt):
        segs, _ = self.model.transcribe(audio, language="en", beam_size=1, vad_filter=True,
                                        without_timestamps=True, condition_on_previous_text=False,
                                        initial_prompt=prompt)
        return " ".join(s.text for s in segs).strip()

    def _fix(self, text):
        for wrong, right in FIXES:
            text = re.sub(wrong, right, text, flags=re.I)
        return _no_repeats(text)

    SHORT_OK = re.compile(r"(yes|yeah|yep|yup|ya|no|nope|nah|sure|ok|okay|alright|cancel|stop|thanks|thank you|"
                          r"send it|do it|go ahead|please|perfect|correct|exactly|never ?mind)", re.I)

    def _too_thin(self, plain):
        """Fewer than two real words, and not a yes/no or a one-word command like 'pause' or 'skip'."""
        words = re.findall(r"[a-z']{2,}", plain.lower())
        if len(words) >= 2:
            return False
        if self.SHORT_OK.fullmatch(plain.strip()):
            return False
        try:
            import instant
            if instant.match(plain):
                return False
        except Exception:
            pass
        return True

    def _unfinished(self, text):
        return bool(self.UNFINISHED_END.search(text.strip()))

    def _transcribe(self, audio):
        t0 = time.time()
        segs, _ = self.model.transcribe(audio, language="en", beam_size=1, vad_filter=True,
                                        without_timestamps=True, condition_on_previous_text=False,
                                        initial_prompt=VOCAB_HINT)
        text = " ".join(s.text for s in segs).strip()
        for wrong, right in FIXES:
            text = re.sub(wrong, right, text, flags=re.I)
        text = _no_repeats(text)
        return text, {"audio_sec": round(audio.size / 16000, 1), "transcribe_sec": round(time.time() - t0, 2)}

    def _dispatch(self, held):
        text, info = held["text"], held["info"]
        plain = re.sub(r"[^\w\s']", "", text).lower().strip()
        # Follow-up counts from when you STARTED talking, so a long sentence isn't cut out.
        awake = getattr(self, "_started", time.time()) < self.awake_until
        info = {"heard": text, **info, "follow_up_window": awake}
        if not plain:
            return                                   # pure noise: not worth a log line
        if plain in JUNK:
            log.event("mic", outcome="ignored (filler)", **info)
            return
        words = "|".join(config.WAKE_WORDS)
        only_name = re.fullmatch(rf"(hey|okay|ok|yo)?\s*({words})", plain)
        if awake and self.in_call and not re.search(rf"\b({words})\b", plain):
            awake = False                            # on a Discord call: only "Thomas, ..." counts
        if awake and not only_name and not re.search(rf"\b({words})\b", plain) and self._too_thin(plain):
            log.event("mic", outcome="ignored (one-word noise in the follow-up window)", **info)
            return
        if awake and not only_name:
            self.awake_until = 0
            log.event("mic", outcome="command (follow-up, no wake word needed)", **info)
            self.on_command(text)
            return
        if re.search(rf"\b({words})\b", plain):
            command = re.sub(rf"^(hey|okay|ok|yo)?\s*\b({words})\b[\s,.!?]*", "", text, flags=re.I).strip()
            command = re.sub(rf"[\s,]*\b({words})\b[\s.!?]*$", "", command, flags=re.I).strip()
            if len(re.sub(r"\W", "", command)) > 2:
                log.event("mic", outcome="command", command=command, **info)
                self.on_command(command)
            else:
                log.event("mic", outcome="wake word only, waiting for command", **info)
                self.awake_until = time.time() + 8
                self.on_wake()
        else:
            log.event("mic", outcome="ignored (no wake word)", **info)
