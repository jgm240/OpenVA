"""Fallback brain for open-ended questions. Works with:

* Ollama           - free, fully local, uses models you've already pulled. Turn on with
                     {"use_ollama": true} (menu: "Use Ollama"); optional "ollama_model".
* Any OpenAI-compatible API - Groq, OpenRouter, Google Gemini, Mistral... many have free tiers
* Anthropic        - if ANTHROPIC_API_KEY is set

Configure in ~/.config/openva/config.json, e.g.
  {"llm": {"base_url": "https://api.groq.com/openai/v1", "model": "llama-3.3-70b-versatile",
           "api_key": "gsk_..."}}
"""
from __future__ import annotations

import datetime as dt
import itertools
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from typing import List, Optional, Tuple

from . import config, memory

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_SYSTEM_FILE = os.path.join(_HERE, "system_prompt.txt")
CUSTOM_SYSTEM_FILE = os.path.expanduser("~/.config/openva/system_prompt.txt")
_FALLBACK_SYSTEM = ("You are OpenVA, a voice assistant. Reply in one or two short, plain spoken sentences. No markdown, "
                    "lists, or emoji. You can only talk: you cannot change files or run commands in this chat, so never "
                    "say or imply that you did something.")


def default_system_prompt() -> str:
    try:
        with open(DEFAULT_SYSTEM_FILE) as f:
            return f.read().strip() or _FALLBACK_SYSTEM
    except OSError:
        return _FALLBACK_SYSTEM


def system_prompt() -> str:
    """The chat model's instructions: your custom prompt (Settings → Edit System Prompt) or the built-in default."""
    try:
        with open(CUSTOM_SYSTEM_FILE) as f:
            custom = f.read().strip()
        if custom:
            return custom
    except OSError:
        pass
    return default_system_prompt()


KNOWLEDGE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "knowledge.md")
USER_KNOWLEDGE_FILE = os.path.expanduser("~/.config/openva/knowledge.md")      # your own facts, appended to the built-in pack


def knowledge() -> str:
    """The reference pack that goes into every chat answer's prompt (built-in facts + your own ~/.config/openva/knowledge.md). Off: config "knowledge": false."""
    if config.load().get("knowledge", True) is False:
        return ""
    parts = []
    for path in (KNOWLEDGE_FILE, USER_KNOWLEDGE_FILE):
        try:
            with open(path) as f:
                parts.append(f.read().strip())
        except OSError:
            pass
    return "\n\n" + "\n\n".join(p for p in parts if p) if parts else ""


_RECENCY = ("\n\nREMINDER: ONLY if the question asks about the news, a recent sports result, an election, a price, a release, or who holds a job or title right now, "
            "reply: \"I'd need to look that up on the web.\" For every other question (science, geography, history, how-to, definitions, maths, advice, chat) answer it normally and directly.")


OLLAMA = "http://127.0.0.1:11434"


def _get(url: str, timeout: float = 0.5):
    return json.load(urllib.request.urlopen(url, timeout=timeout))


def _stream(url: str, body: dict, headers: dict, stop=None, timeout: float = 90):
    """Yields the JSON payload of each server-sent event; stops early when `stop` is set."""
    req = urllib.request.Request(url, json.dumps({**body, "stream": True}).encode(),
                                 {"content-type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            if stop is not None and stop.is_set():
                return
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                return
            try:
                yield json.loads(data)
            except ValueError:
                continue


_NO_THINK: set = set()            # models that rejected thinking mode, so we stop asking
OLLAMA_CTX = 8192                 # one fixed context size for every call: changing it makes Ollama reload the model (seconds)


def _ollama_body(model: str, messages: list, stream: bool, temperature=None, schema=None, max_tokens: int = 300, think: bool = False) -> dict:
    body = {"model": model, "messages": messages, "stream": stream, "keep_alive": "30m",
            "options": {"num_ctx": config.load().get("num_ctx", OLLAMA_CTX), "num_predict": max_tokens}}
    if temperature is not None:
        body["options"]["temperature"] = temperature
    if schema is not None:
        body["format"] = schema                                  # structured output: the reply must fit this JSON schema
    if think:
        body["think"] = True
    return body


def _iter(gen):
    for x in gen:
        yield x


def _ndjson(url: str, body: dict, stop=None, timeout: float = 120):
    """Ollama's native streaming: one JSON object per line."""
    req = urllib.request.Request(url, json.dumps(body).encode(), {"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            if stop is not None and stop.is_set():
                return
            line = raw.decode("utf-8", "replace").strip()
            if line:
                try:
                    yield json.loads(line)
                except ValueError:
                    continue


class _ThinkFilter:
    """Passes text through but sets <think>…</think> sections aside (as thoughts) while streaming."""

    def __init__(self):
        self.buf, self.inside, self.thought = "", False, ""

    def feed(self, chunk: str) -> str:
        self.buf += chunk
        out = ""
        while True:
            if not self.inside:
                i = self.buf.find("<think>")
                if i < 0:
                    keep = len(self.buf) - 6 if "<" in self.buf[-6:] else len(self.buf)   # may be a partial tag
                    out += self.buf[:max(0, keep)]
                    self.buf = self.buf[max(0, keep):]
                    return out
                out += self.buf[:i]
                self.buf = self.buf[i + 7:]
                self.inside = True
            else:
                j = self.buf.find("</think>")
                if j < 0:
                    self.thought += self.buf
                    self.buf = ""
                    return out
                self.thought += self.buf[:j]
                self.buf = self.buf[j + 8:]
                self.inside = False

    def flush(self) -> str:
        rest, self.buf = ("" if self.inside else self.buf), ""
        return rest


def _post(url: str, body: dict, headers: dict, timeout: float = 25):
    req = urllib.request.Request(url, json.dumps(body).encode(),
                                 {"content-type": "application/json", **headers})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


VISION_HINT = re.compile(r"llava|vision|[-:]vl\b|vl:|minicpm|moondream|gemma3|qwen2\.5vl|qwen3-vl|bakllava|pixtral|granite3.2-vision", re.I)


def pick_model(models: List[str], want: Optional[str]) -> str:
    """The chosen model if installed (Ollama lists names as 'name:latest'), else the first model that is good at chat.
    Image-only models like moondream are skipped for chat unless they are all there is."""
    if want:
        base = want.split(":")[0]
        for m in models:
            if m == want or (":" not in want and m.split(":")[0] == base):
                return m
    chat = [m for m in models if not VISION_HINT.search(m)]
    return (chat or models)[0]


ANTHROPIC_KEY_FILE = os.path.expanduser("~/.config/openva/anthropic_key")


def anthropic_key() -> str:
    """Your Anthropic API key: the ANTHROPIC_API_KEY variable, or the file Settings → Model writes (readable only by you)."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return os.environ["ANTHROPIC_API_KEY"]
    try:
        with open(ANTHROPIC_KEY_FILE) as f:
            return f.read().strip()
    except OSError:
        return ""


def ollama_models() -> List[str]:
    return [m["name"] for m in _get(OLLAMA + "/api/tags").get("models", [])]


def _total_ram_bytes() -> Optional[int]:
    try:
        if sys.platform == "darwin":
            return int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=1).stdout.strip())
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")      # Linux
    except Exception:
        return None


def memory_caution(model: str) -> Optional[str]:
    """A plain warning if `model`'s own size alone is already a large share of this Mac's total RAM — running it can
    make the whole computer swap heavily and feel frozen while it loads, not just OpenVA. None if it looks safe, or
    if the size/RAM can't be read. Checks the model's size on disk, not what it needs loaded (inference needs more,
    for its context window), so this is a floor, not a precise estimate."""
    try:
        tags = _get(OLLAMA + "/api/tags").get("models", [])
        size = next((m.get("size") for m in tags if m.get("name") == model), None)
        ram = _total_ram_bytes()
        if not size or not ram:
            return None
        if size >= ram * 0.85:
            return (f"⚠️ {model} is {size / 1e9:.0f} GB, close to or more than this Mac's {ram / 1e9:.0f} GB of memory. "
                     "Loading it can make the whole computer freeze or swap heavily, not just OpenVA.")
        if size >= ram * 0.55:
            return (f"⚠️ {model} is {size / 1e9:.0f} GB on a Mac with {ram / 1e9:.0f} GB of memory — on the large side; "
                     "it may load slowly or make things feel sluggish while it runs.")
        return None
    except Exception:
        return None


def pull_model(name: str, on_progress=None) -> Tuple[bool, str]:
    """Downloads an Ollama model (what `ollama pull <name>` does), streaming progress to `on_progress({status, completed, total})`.
    Starts the server itself if it isn't running. Returns (ok, error)."""
    name = name.strip()
    if not name:
        return False, "No model name given."
    try:
        ensure_ollama()
    except Exception:
        pass
    try:
        for ev in _ndjson(OLLAMA + "/api/pull", {"name": name, "stream": True}, timeout=3600):
            if ev.get("error"):
                return False, ev["error"]
            if on_progress:
                on_progress(ev)
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode()).get("error", "")
        except Exception:
            msg = ""
        return False, msg or f"Ollama couldn't find a model named \"{name}\"."
    except Exception as e:
        return False, str(e)
    return True, ""


def ollama_binary() -> str:
    """Prefers the Ollama build bundled in the app (Contents/Resources/ollama/ollama, MIT-licensed, see
    Contents/Resources/ollama/LICENSE) so OpenVA works without the user installing Ollama themselves; falls back to
    one already on PATH. It must stay next to its .dylib/.so files (the same folder they were extracted into), so
    this never copies just the binary elsewhere."""
    if getattr(sys, "frozen", False):
        here = os.path.dirname(os.path.abspath(sys.executable))   # .../OpenVA.app/Contents/Resources/backend
    else:
        here = os.path.dirname(os.path.abspath(__file__))         # .../OpenVA.app/Contents/Resources/openva (dev/venv layout)
    bundled = os.path.join(here, "..", "ollama", "ollama")
    return bundled if os.path.isfile(bundled) else "ollama"


def ensure_ollama() -> List[str]:
    """Names of already-pulled models; starts `ollama serve` if the server is down (the bundled copy if there is one)."""
    try:
        return ollama_models()
    except Exception:
        pass
    try:
        subprocess.Popen([ollama_binary(), "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError:
        raise RuntimeError("Ollama isn't installed.")
    for _ in range(16):
        time.sleep(0.25)
        try:
            return ollama_models()
        except Exception:
            pass
    raise RuntimeError("I couldn't reach Ollama.")


class LLM:
    def __init__(self):
        self.history: List[dict] = []
        self.error = ""
        self._stamp = None
        self._done = False
        self._b: Optional[Tuple[str, str, str, str]] = None   # kind, base_url, model, key

    def _resolve(self):
        try:                                      # re-resolve when the config file changes
            stamp = os.stat(config.PATH).st_mtime
        except OSError:
            stamp = None
        if self._done and stamp == self._stamp and not self.error:
            return self._b
        self._done = True
        self._stamp, self._b, self.error = stamp, None, ""
        self._mem_warned_for = None                           # which model we've already shown the RAM caution for
        cfg = config.load()
        llm = cfg.get("llm", {})
        provider = cfg.get("provider") or ("ollama" if cfg.get("use_ollama") else "")     # "" = automatic (older behaviour)
        key = llm.get("api_key") or os.environ.get("OPENVA_LLM_KEY", "")

        if provider == "ollama":
            try:
                models = ensure_ollama()
                if not models:
                    self.error = "Ollama has no models pulled yet."
                else:
                    self._b = ("ollama", OLLAMA, pick_model(models, cfg.get("ollama_model")), "")
            except RuntimeError as e:
                self.error = str(e)
            return self._b
        if provider == "anthropic":
            akey = anthropic_key()
            if not akey:
                self.error = "No Anthropic API key yet. Add it in Settings → Model."
            else:
                self._b = ("anthropic", "https://api.anthropic.com", llm.get("model") or os.environ.get("OPENVA_MODEL", "claude-haiku-5-5"), akey)
            return self._b
        if provider == "custom":
            if not llm.get("base_url"):
                self.error = "No server address yet. Add it in Settings → Model."
            else:
                self._b = ("openai", llm["base_url"].rstrip("/"), llm.get("model", ""), key)
            return self._b

        # automatic: a configured server, else an Anthropic key if there is one
        if llm.get("base_url"):
            self._b = ("openai", llm["base_url"].rstrip("/"), llm.get("model", ""), key)
        elif anthropic_key():
            self._b = ("anthropic", "https://api.anthropic.com", llm.get("model") or os.environ.get("OPENVA_MODEL", "claude-haiku-5-5"), anthropic_key())
        return self._b

    @property
    def available(self) -> bool:
        return self._resolve() is not None or bool(self.error)

    def current_model_caution(self) -> Optional[str]:
        """A RAM-size warning for whichever model is active right now (if it's Ollama), shown once per model per
        process — see memory_caution()."""
        b = self._resolve()
        if not b or b[0] != "ollama" or b[2] == self._mem_warned_for:
            return None
        self._mem_warned_for = b[2]
        return memory_caution(b[2])

    def once(self, system: str, user: str, max_tokens: int = 150, temperature: Optional[float] = None) -> Optional[str]:
        """A single stateless completion (no chat history)."""
        return self.chat(system, [{"role": "user", "content": user}], max_tokens, temperature)

    def chat(self, system: str, messages: list, max_tokens: int = 400, temperature: Optional[float] = None, json_mode: bool = False, schema: Optional[dict] = None) -> Optional[str]:
        """A stateless multi-turn completion (used by the agent loop)."""
        b = self._resolve()
        if not b:
            return None
        kind, base, model, key = b
        try:
            if kind == "ollama":
                body = _ollama_body(model, [{"role": "system", "content": system}] + messages, False, temperature, schema or ("json" if json_mode else None), max_tokens)
                r = _post(base + "/api/chat", body, {}, timeout=120)
                return re.sub(r"<think>.*?</think>", "", r["message"].get("content") or "", flags=re.S).strip()
            if kind == "anthropic":
                body = {"model": model, "max_tokens": max_tokens, "system": system, "messages": messages}
                if temperature is not None:
                    body["temperature"] = temperature
                r = _post(base + "/v1/messages", body, {"x-api-key": key, "anthropic-version": "2023-06-01"}, timeout=60)
                return "".join(blk.get("text", "") for blk in r["content"]).strip()
            hdr = {"Authorization": "Bearer " + key} if key else {}
            body = {"model": model, "max_tokens": max_tokens, "messages": [{"role": "system", "content": system}] + messages}
            if temperature is not None:
                body["temperature"] = temperature
            if json_mode:
                body["response_format"] = {"type": "json_object"}          # the model must answer with valid JSON
            r = _post(base + "/chat/completions", body, hdr, timeout=60)
            return re.sub(r"<think>.*?</think>", "", r["choices"][0]["message"].get("content") or "", flags=re.S).strip()
        except Exception:
            return None

    def describe(self) -> str:
        b = self._resolve()
        if not b:
            return "no model"
        kind, base, model, _ = b
        where = "Ollama" if kind == "ollama" or "11434" in base else "Anthropic" if kind == "anthropic" else base.split("//")[-1].split("/")[0]
        return f"{where} · {model or 'default model'}"

    def ask(self, text: str, trace=None, think: bool = False, on_delta=None, stop=None, images=None, system_extra: str = "",
            remember: bool = True, history_text: Optional[str] = None, fresh: bool = False) -> Optional[str]:
        """One chat turn. `on_delta(chunk)` gets the reply as it is written; set `stop` to cut it short.
        `images` is a list of (media_type, base64) for vision-capable models."""
        b = self._resolve()
        if not b:
            return self.error or None
        kind, base, model, key = b
        if kind == "ollama" and trace and model != self._mem_warned_for:
            self._mem_warned_for = model                       # once per model per process, not every message
            caution = memory_caution(model)
            if caution:
                trace("step", caution)
        user_content: object = text
        if images and kind != "ollama":
            if kind == "anthropic":
                user_content = [{"type": "image", "source": {"type": "base64", "media_type": mt, "data": d}} for mt, d in images] + [{"type": "text", "text": text}]
            else:
                user_content = [{"type": "text", "text": text}] + [{"type": "image_url", "image_url": {"url": f"data:{mt};base64,{d}"}} for mt, d in images]
        self.history.append({"role": "user", "content": user_content})
        msgs = self.history[-1:] if fresh else self.history[-10:]      # fresh: a self-contained question, don't mix in earlier chat
        system = system_prompt() + f"\nToday is {dt.date.today():%A, %B %-d, %Y}." + knowledge() + memory.prompt() + _RECENCY + system_extra
        reply, thoughts = "", []
        try:
            if kind == "ollama":
                native = [{"role": "system", "content": system}] + [dict(m) for m in msgs]
                if images:
                    native[-1]["images"] = [d for _mt, d in images]
                think = think and model not in _NO_THINK
                body = _ollama_body(model, native, True, None, None, 1500 if think else 250, think)
                reasoning = []
                try:
                    stream = _ndjson(base + "/api/chat", body, stop)
                    first = next(stream, None)                           # raises early if the model rejects "think"
                    for ev in itertools.chain([first] if first else [], stream):
                        msg = ev.get("message") or {}
                        if msg.get("thinking"):
                            reasoning.append(msg["thinking"])
                        piece = msg.get("content") or ""
                        if piece:
                            reply += piece
                            if on_delta:
                                on_delta(piece)
                except Exception:
                    if not think or reply:
                        raise
                    if trace:
                        trace("step", "This model didn't accept thinking mode; retrying without it.")
                    body.pop("think", None)
                    _NO_THINK.add(model)
                    for ev in _ndjson(base + "/api/chat", body, stop):
                        piece = (ev.get("message") or {}).get("content") or ""
                        if piece:
                            reply += piece
                            if on_delta:
                                on_delta(piece)
                thoughts = ["".join(reasoning)] if reasoning else []
            elif kind == "anthropic":
                body = {"model": model, "max_tokens": 200 if not think else 1500, "system": system, "messages": msgs}
                hdr = {"x-api-key": key, "anthropic-version": "2023-06-01"}
                if think:
                    body["thinking"] = {"type": "enabled", "budget_tokens": 1024}
                try:
                    for ev in _stream(base + "/v1/messages", body, hdr, stop):
                        d = ev.get("delta") or {}
                        if d.get("type") == "text_delta":
                            reply += d["text"]
                            if on_delta:
                                on_delta(d["text"])
                        elif d.get("type") == "thinking_delta":
                            thoughts.append(d.get("thinking", ""))
                except Exception:
                    if not think or reply:
                        raise
                    if trace:
                        trace("step", "This model didn't accept extended thinking; retrying without it.")
                    body.pop("thinking"); body["max_tokens"] = 200
                    for ev in _stream(base + "/v1/messages", body, hdr, stop):
                        d = ev.get("delta") or {}
                        if d.get("type") == "text_delta":
                            reply += d["text"]
                            if on_delta:
                                on_delta(d["text"])
                thoughts = ["".join(thoughts)] if thoughts else []
            else:
                hdr = {"Authorization": "Bearer " + key} if key else {}
                body = {"model": model, "max_tokens": 1500 if think else 250,
                        "messages": [{"role": "system", "content": system}] + msgs}
                flt, reasoning = _ThinkFilter(), []
                for ev in _stream(base + "/chat/completions", body, hdr, stop):
                    ch = (ev.get("choices") or [{}])[0].get("delta") or {}
                    for f in ("reasoning", "reasoning_content", "thinking"):
                        if ch.get(f):
                            reasoning.append(ch[f])
                    piece = flt.feed(ch.get("content") or "")
                    if piece:
                        reply += piece
                        if on_delta:
                            on_delta(piece)
                tail = flt.flush()
                if tail:
                    reply += tail
                    if on_delta:
                        on_delta(tail)
                thoughts = ["".join(reasoning)] if reasoning else []
                if flt.thought.strip():
                    thoughts.append(flt.thought)
            reply = reply.strip()
        except Exception as e:
            self.history.pop()
            if trace:
                trace("step", f"The model request failed: {type(e).__name__}")
            return None
        stopped = bool(stop is not None and stop.is_set())
        if trace:
            for t in thoughts:
                if t.strip():
                    trace("thought", t.strip())
            if think and not thoughts:
                trace("step", "This model didn't share any reasoning.")
            trace("step", "Stopped by you." if stopped else "Reply received.")
        # history keeps text only (images would bloat every later request)
        if not remember:
            self.history.pop()
            return reply
        self.history[-1] = {"role": "user", "content": history_text or text}
        self.history.append({"role": "assistant", "content": reply})
        return reply
