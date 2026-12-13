"""Voice I/O: speech out (macOS `say`, or the Piper neural voice when configured) and local Whisper speech in.

On Windows/Linux (no `say`/`afplay`), speech falls back to pyttsx3 (SAPI5 on Windows, espeak on Linux) if it's installed,
run in a short-lived helper process so it still returns something `stop()` can terminate like the macOS path does.
This fallback hasn't been run on a real Windows machine; see windows/README.md."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
import wave
from typing import List, Optional, Tuple

RATE = 16000
IS_MAC = sys.platform == "darwin"
_PYTTSX3_SCRIPT = "import sys, pyttsx3\ne = pyttsx3.init()\ne.say(sys.argv[1])\ne.runAndWait()\n"


class Speaker:
    """Speaks one utterance at a time. `say(..., listen_for_interrupt=True)` returns early (with the audio the user
    started speaking) when you talk over it, so a spoken reply can be cut off like in a real conversation."""

    def __init__(self, voice: Optional[str] = None, engine: str = "system", piper_model: str = "", barge_threshold: float = 0.06):
        self.voice = voice
        self.engine = engine
        self.piper_model = os.path.expanduser(piper_model) if piper_model else ""
        self.barge_threshold = barge_threshold
        self._lock = threading.Lock()       # one utterance at a time (timers speak too)
        self._proc: Optional[subprocess.Popen] = None
        self._piper = None
        self._stopped = False
        self.engine_note = ""               # why we fell back to `say`, for Verbose mode

    # --- engines ---
    def _piper_wav(self, text: str) -> Optional[str]:
        try:
            from piper import PiperVoice                       # pip install piper-tts
            if self._piper is None:
                self._piper = PiperVoice.load(self.piper_model)
            path = tempfile.mktemp(suffix=".wav", prefix="openva_")
            with wave.open(path, "wb") as wf:
                if hasattr(self._piper, "synthesize_wav"):
                    self._piper.synthesize_wav(text, wf)
                else:
                    self._piper.synthesize(text, wf)
            return path
        except Exception as e:
            self.engine_note = f"Piper unavailable ({type(e).__name__}); using the system voice."
            self.engine = "system"
            return None

    def _start(self, text: str, lang: str = "en") -> subprocess.Popen:
        if not IS_MAC:
            return self._start_other(text)
        if lang != "en":                                       # the English neural voice can't speak other languages
            from . import lang as lang_mod
            v = lang_mod.voice_for(lang)
            return subprocess.Popen(["say"] + (["-v", v] if v else []) + [text])
        if self.engine == "piper" and self.piper_model and os.path.exists(self.piper_model):
            wav = self._piper_wav(text)
            if wav:
                return subprocess.Popen(["afplay", wav])
        cmd = ["say"] + (["-v", self.voice] if self.voice else []) + [text]
        return subprocess.Popen(cmd)

    def _start_other(self, text: str) -> subprocess.Popen:
        """Windows/Linux speech, via pyttsx3 in a helper process (no `say`/`afplay` there). Silent (text-only, see the
        console/log) if pyttsx3 isn't installed."""
        try:
            return subprocess.Popen([sys.executable, "-c", _PYTTSX3_SCRIPT, text])
        except (OSError, FileNotFoundError):
            self.engine_note = "No speech engine found (pip install pyttsx3); replies are text-only."
            return subprocess.Popen([sys.executable, "-c", "pass"])

    def stop(self) -> None:
        self._stopped = True
        p = self._proc
        if p and p.poll() is None:
            p.terminate()

    # --- speaking ---
    def say(self, text: str, listen_for_interrupt: bool = False, lang: str = "en"):
        """Returns (interrupted, audio) where audio is what the user started saying over us (or None)."""
        print(f"OpenVA: {text}")
        with self._lock:
            self._stopped = False
            self._proc = self._start(text, lang)
            proc = self._proc
            if listen_for_interrupt:
                heard = self._watch_for_voice(proc)
                if heard is not None:
                    return True, heard
            proc.wait()
            return self._stopped, None

    def _watch_for_voice(self, proc: subprocess.Popen):
        """While `proc` plays, listen for sustained speech well above the room level. Echo of our own voice from the
        speakers can look like speech, so the bar is high and the first moments are ignored."""
        try:
            import numpy as np
            import sounddevice as sd
        except ImportError:
            return None
        chunk = int(RATE * 0.05)
        loud = 0
        ring: List = []
        started = time.time()
        try:
            with sd.InputStream(samplerate=RATE, channels=1, dtype="float32") as s:
                while proc.poll() is None and not self._stopped:
                    data, _ = s.read(chunk)
                    ring.append(data.copy())
                    ring = ring[-12:]
                    rms = float(np.sqrt((data ** 2).mean()))
                    loud = loud + 1 if (rms > self.barge_threshold and time.time() - started > 0.8) else 0
                    if loud >= 6:                                   # ~0.3 s of steady speech
                        proc.terminate()
                        return np.concatenate(ring)[:, 0]
        except Exception:
            return None
        return None


class Listener:
    """Records one utterance (energy-based endpointing) and transcribes it locally.
    `wake_model` (optional) is a smaller Whisper used only to spot the wake word, to save CPU while idle."""

    def __init__(self, model: str = "base.en", threshold: float = 0.015, wake_model: Optional[str] = None, languages: Optional[List[str]] = None):
        try:
            import numpy as np
            import sounddevice as sd
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise SystemExit(f"Voice mode needs: pip install -r requirements.txt ({e})")
        self.np, self.sd = np, sd
        self.threshold = threshold
        self.languages = languages or ["en"]
        self.last_language = "en"
        self.multilingual_ready = True
        model = self._pick(model)
        wake_model = self._pick(wake_model) if wake_model else None
        self.model = WhisperModel(model, compute_type="int8")
        self.wake = WhisperModel(wake_model, compute_type="int8") if wake_model and wake_model != model else self.model
        self.fast_wake = self.wake is not self.model

    def _pick(self, name: str) -> str:
        """English-only models (".en") can't hear other languages: switch to the multilingual one, but only if it is already
        downloaded (OpenVA never downloads a model on its own; Settings → Languages has the button)."""
        if len(self.languages) > 1 and name.endswith(".en"):
            from . import lang as lang_mod
            multi = name[:-3]
            if lang_mod.model_cached(multi):
                return multi
            self.multilingual_ready = False
        return name

    def record(self, max_seconds: float = 12, silence: float = 0.9, wait: float = 30, prefix=None):
        np = self.np
        chunk = int(RATE * 0.1)
        frames = [prefix.reshape(-1, 1)] if prefix is not None else []
        started, quiet, waited = prefix is not None, 0, 0
        with self.sd.InputStream(samplerate=RATE, channels=1, dtype="float32") as s:
            while True:
                data, _ = s.read(chunk)
                loud = float(np.sqrt((data ** 2).mean())) > self.threshold
                if loud:
                    started, quiet = True, 0
                elif started:
                    quiet += 0.1
                else:
                    waited += 0.1
                if started:
                    frames.append(data.copy())
                    if quiet >= silence or len(frames) * 0.1 >= max_seconds:
                        break
                elif waited >= wait:
                    return None
        return np.concatenate(frames)[:, 0]

    def listen(self, wait: float = 30, prefix=None) -> str:
        audio = self.record(wait=wait, prefix=prefix)
        return "" if audio is None else self.transcribe(audio)

    def ambient_level(self, seconds: float = 1.5) -> float:
        """RMS of background noise, used to pick a sensible speech threshold."""
        data = self.sd.rec(int(RATE * seconds), samplerate=RATE, channels=1, dtype="float32")
        self.sd.wait()
        return float(self.np.sqrt((data ** 2).mean()))

    def transcribe(self, audio, fast: bool = False) -> str:
        """Text of the recording. With several languages enabled the language is detected (restricted to those you picked)
        and left in `last_language`."""
        model = self.wake if fast else self.model
        single = len(self.languages) == 1 or not self.multilingual_ready
        forced = self.languages[0] if single else None
        segs, info = model.transcribe(audio, language=forced, beam_size=1, vad_filter=True)
        text = " ".join(s.text for s in segs).strip()
        if forced is None:
            det = info.language if info.language in self.languages else self.languages[0]
            if det != info.language:                              # it guessed a language you don't use: redo in yours
                segs, _ = model.transcribe(audio, language=det, beam_size=1, vad_filter=True)
                text = " ".join(s.text for s in segs).strip()
            self.last_language = det
        else:
            self.last_language = forced
        return text
