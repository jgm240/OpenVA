"""Look at your screen or clipboard and answer questions about it.

"What's on my screen?" / "What's this error?"  -> the app takes a screenshot of everything except its own windows
(shown with a scanning overlay), a vision-capable model describes it. "Summarize what I copied" reads the clipboard.
The screenshot never leaves your Mac unless your configured model is a cloud one. For Ollama, pull a vision model
(e.g. `ollama pull llama3.2-vision`) and select it in Settings.
"""
from __future__ import annotations

import base64
import os
import re
import subprocess
import threading
import uuid
from typing import Optional

from . import config, lang as lang_mod, llm as llm_mod
from .shell import Tools
from .skills import note, skill

VISION_HINT = llm_mod.VISION_HINT
VISION_RANK = ["gemma3", "llama3.2-vision", "qwen2.5vl", "qwen3-vl", "minicpm", "llava", "granite3.2-vision", "pixtral", "bakllava", "moondream"]   # best first
SCREEN_SYSTEM = ("The user asked about their Mac screen. You get the text macOS read from the screen (reliable) and, sometimes, a short "
                 "description of the image from a small model (it can be wrong: ignore it wherever it disagrees with the text). Answer in two or "
                 "three short plain sentences. If it shows an error, say what it means and the likely fix. Be direct; don't apologize or hedge.")


def _pending(ctx) -> dict:
    if not hasattr(ctx, "captures"):
        ctx.captures = {}
    return ctx.captures


def capture_done(ctx, payload: str) -> None:
    """The app finished (or failed) a screenshot: payload is '<id> <path>' or '<id> -'."""
    cid, _, path = payload.partition(" ")
    c = _pending(ctx).get(cid)
    if c:
        c["path"] = None if path.strip() in ("", "-") else path.strip()
        c["evt"].set()


def take_screenshot(ctx, timeout: float = 15) -> Optional[str]:
    cid = uuid.uuid4().hex[:8]
    entry = {"evt": threading.Event(), "path": None}
    _pending(ctx)[cid] = entry
    ctx.emit("capture", id=cid)
    entry["evt"].wait(timeout)
    _pending(ctx).pop(cid, None)
    return entry["path"]


def pick_vision_model(cfg: dict) -> Optional[str]:
    """Which Ollama model to use for images (best installed one), "" if Ollama has none, None if the backend isn't Ollama."""
    if cfg.get("vision_model"):
        return cfg["vision_model"]
    try:
        models = llm_mod.ensure_ollama()      # starts `ollama serve` itself if it isn't running yet
    except Exception:
        return None
    cur = cfg.get("ollama_model")
    if cur and VISION_HINT.search(cur):
        return llm_mod.pick_model(models, cur)
    ranked = sorted((m for m in models if VISION_HINT.search(m)),
                    key=lambda m: next((i for i, k in enumerate(VISION_RANK) if k in m.lower()), 99))
    return ranked[0] if ranked else ""


def _caption(ctx, path: str, chosen: Optional[str]) -> str:
    """A one-or-two sentence description of the screenshot from the image model ('' if none is available)."""
    llm = ctx.llm
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    saved = llm._b
    if chosen:
        llm._b = (saved[0], saved[1], chosen, saved[3])
    try:
        out = llm.ask("Describe this screenshot briefly: which app or window is open and what it shows.", trace=None, images=[("image/jpeg", b64)],
                      system_extra="\nAnswer in one or two plain sentences.", remember=False)
    finally:
        llm._b = saved
    return (out or "").strip()


def _answer_about_screen(ctx, question: str, path: str) -> str:
    cfg = config.load()
    llm = ctx.llm
    if not llm or not llm.available:
        return "I need an AI model to answer that. Set one up in Settings."
    ocr = ""
    try:
        with open(path + ".txt", encoding="utf-8") as f:
            ocr = f.read().strip()
    except OSError:
        pass
    use_ollama = bool(cfg.get("use_ollama"))
    chosen = pick_vision_model(cfg) if use_ollama else None
    caption = ""
    if chosen != "":                                        # "" means Ollama has no vision model at all
        note(f"Describing the screenshot with {chosen or llm.describe()}")
        try:
            caption = _caption(ctx, path, chosen)
        except Exception:
            caption = ""
    if not ocr and not caption:
        if chosen == "":
            return ("I couldn't read any text on the screen, and your local models can't look at images. Pull a vision model, for example "
                    "`ollama pull gemma3:4b`, then pick it under Settings → AI answers.")
        return "I couldn't make out anything on the screen."
    parts = [question]
    if caption:
        parts.append(f"Rough image description (may be wrong): {caption}")
    parts.append("Text read from the screen:\n" + ocr if ocr else "No text could be read from the screen.")
    note(f"Answering from {len(ocr):,} characters of screen text" + (" and an image description" if caption else ""))
    extra = "\n" + SCREEN_SYSTEM + lang_mod.reply_instruction(getattr(ctx, "lang", "en"))
    reply = llm.ask("\n\n".join(parts), trace=ctx.trace, on_delta=getattr(ctx, "on_delta", None), stop=getattr(ctx, "stop", None),
                    system_extra=extra, history_text=question, fresh=True)
    ctx.translated = getattr(ctx, "lang", "en") != "en"      # answered in your language directly; no second translation hop
    return reply or "I couldn't get an answer from the model about that."


@skill(r"\b(?:what(?:'s| is)|look at|read|explain|describe|summari[sz]e|translate|analy[sz]e|check)\b.*\b(?:my screen|the screen|this screen|on screen|on my screen|my display)\b"
       r"|\bwhat am i (?:looking at|seeing)\b|\bwhat(?:'s| is) (?:this|that|the) error\b|\bexplain this (?:error|page|code|window|screen)\b|\bwhat(?:'s| is) on screen\b|\bwhat(?:'s| is) wrong here\b", first=True)
def look_at_screen(m, ctx):
    T = Tools(ctx)
    t = T.begin("Capture the screen")
    path = take_screenshot(ctx)
    if not path or not os.path.exists(path):
        T.end(t, False, "no screenshot (Screen Recording permission?)")
        return ("I couldn't capture the screen. Allow OpenVA under System Settings → Privacy & Security → Screen Recording, "
                "then try again.")
    T.end(t, True, f"{os.path.getsize(path) // 1024} KB")
    t = T.begin("Read the screen and look at the screenshot")
    question = getattr(ctx, "original", None) or m.string.strip()
    reply = _answer_about_screen(ctx, question, path)
    ok = not reply.startswith(("Your local models", "I couldn't", "I need"))
    T.end(t, ok, "answered" if ok else reply[:60])
    for f in (path, path + ".txt"):
        try:
            os.remove(f)
        except OSError:
            pass
    return reply


@skill(r"\b(?:summari[sz]e|explain|translate|proofread|read|rewrite|what(?:'s| is) in|check)\b.*\b(?:what i (?:just )?copied|my clipboard|the clipboard|clipboard|what i have copied)\b", first=True)
def look_at_clipboard(m, ctx):
    T = Tools(ctx)
    t = T.begin("Read the clipboard")
    text = subprocess.run(["pbpaste"], capture_output=True, text=True).stdout.strip()
    if not text:
        T.end(t, False, "empty or not text")
        return "Your clipboard is empty, or it isn't text."
    T.end(t, True, f"{len(text):,} characters")
    if not ctx.llm or not ctx.llm.available:
        return "I need an AI model to work with that. Turn one on in Settings."
    snippet = text[:6000]
    reply = ctx.llm.ask(f"{m.string.strip()}\n\nClipboard text:\n{snippet}", trace=ctx.trace,
                        on_delta=getattr(ctx, "on_delta", None), stop=getattr(ctx, "stop", None))
    return reply or "I couldn't get an answer from the model."
