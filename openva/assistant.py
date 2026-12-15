from __future__ import annotations

import re
from typing import Optional

from . import config, lang as lang_mod, phrasebook, router
from .llm import LLM
from . import agent, agenda, graph, media, memory, notes, people, shell, shortcuts, timers, utility, vision, watch, web  # noqa: F401  (register their skills)
from .skills import Context, dispatch

GREETING = r"(?:(?:hey|hi|okay|ok|hello)[\s,]*)?"


def make_wake(phrases) -> "re.Pattern":
    """Regex for wake phrases. Letters may be split by spaces, dots or dashes, so Whisper's
    "Open VA", "open V.A." and "openva" all match the phrase "OpenVA"."""
    alts = []
    for ph in phrases:
        chars = [re.escape(c) for c in ph.lower() if c.isalnum()]
        if chars:
            alts.append(r"[\s.\-]*".join(chars))
    return re.compile(GREETING + r"\b(?:" + "|".join(alts) + r")\b\.?", re.I)


WAKE = make_wake(["OpenVA"])


def strip_wake(text: str, pattern=None) -> Optional[str]:
    """Return the command after the wake word, '' if only the wake word, None if absent."""
    m = (pattern or WAKE).search(text)
    if not m:
        return None
    return text[m.end():].strip(" ,.!?")


class Assistant:
    def __init__(self, speak):
        self.ctx = Context(speak)
        self.llm = LLM()
        self.ctx.llm = self.llm

    def respond(self, text: str) -> str:
        return self.respond_traced(text)[0]

    def respond_traced(self, text: str, live=None, on_delta=None, stop=None, lang=None):
        """Returns (reply, steps). `live(kind, text)` is called as each step happens, for Verbose mode."""
        verbose = bool(config.load().get("verbose"))
        steps = []

        def trace(kind: str, msg: str):
            steps.append({"kind": kind, "text": msg})
            if live:
                live(kind, msg)

        self.ctx.trace = trace
        self.ctx.tools = []
        self.ctx.on_delta, self.ctx.stop = on_delta, stop
        caution = self.llm.current_model_caution()
        if caution:
            trace("step", caution)
        trace("step", f"Heard: “{text}”")
        allowed = lang_mod.enabled()
        code = lang if lang in allowed else (lang_mod.detect_text(text, allowed) if len(allowed) > 1 else "en")
        self.ctx.lang = code
        self.ctx.original, self.ctx.translated = text, False

        # --- the AI decides: a built-in skill, the web, a tool, or just an answer. No keyword matching across skills. ---
        yes_no = bool(self.ctx.pending) and bool(re.match(
            r"(?i)^(?:yes|yeah|yep|approve|approved|allow|go ahead|do it|run it|confirm|ok|okay|no|nope|deny|denied|cancel|don't|do not|never mind|nevermind|abort)\b", text))
        if config.answer_mode() == "ai" and self.llm.available and not yes_no:
            trace("step", f"The AI decides what to do ({self.llm.describe()})")
            reply = router.handle(self.ctx, text, code, trace, verbose, on_delta, stop)
            if reply is not None:
                return self._localize(reply, code, trace) or "Sorry, I couldn't work that out.", steps
            trace("step", "The model didn't answer, so the built-in keyword commands take over")

        # --- classic: keyword matching for built-in commands, then plain chat (instant; works with no model) ---
        work, extra = text, ""
        if code != "en":
            name = lang_mod.NAMES[code]
            if not self.llm.available:
                return f"I need an AI model to understand {name}. Turn one on in Settings.", steps
            english = lang_mod.to_english(self.llm, text, code)
            trace("step", f"Language: {name}. As an English command: “{english or text}”")
            work, extra = english or text, lang_mod.reply_instruction(code)
        reply = dispatch(work, self.ctx)
        if reply is not None:
            reply = self._localize(reply, code, trace)
        else:
            trace("step", "No built-in skill matched.")
            if self.llm.available:
                trace("step", f"Asking {self.llm.describe()}" + (" with thinking on…" if verbose else "…"))
                reply = self.llm.ask(text, trace=trace, think=verbose, on_delta=on_delta, stop=stop, system_extra=extra)
            else:
                trace("step", "No AI model is configured.")
        return reply or "Sorry, I don't know how to help with that yet.", steps

    def _localize(self, reply: str, code: str, trace) -> str:
        """Put a reply into the user's language (skill replies are English; the AI's own answers are usually already translated)."""
        if code == "en":
            return reply
        pend = self.ctx.pending
        fixed = lang_mod.confirm_phrase(code, pend.get("kind", ""), pend.get("who", ""), pend.get("say", "")) if pend else None
        if fixed:                                           # message/call/email approval: fixed phrase, the message itself stays as said
            trace("step", "Confirmation phrased in " + lang_mod.NAMES[code] + " (the message itself is left as you said it)")
            return fixed
        if lang_mod.detect_text(reply, [code, "en"]) == code or self.ctx.translated:
            return reply                                    # already in your language
        translated = phrasebook.translate(reply, code)      # exact wording for the common replies...
        if translated:
            trace("step", "Reply from the phrasebook")
            return translated
        translated = lang_mod.from_english(self.llm, reply, code)       # ...the AI model for everything else
        if translated:
            trace("step", f"Reply translated to {lang_mod.NAMES[code]}")
            return translated
        trace("step", "Couldn't translate the reply safely (a number would change), so it stays in English")
        self.ctx.lang = "en"
        return reply

    def ask_with_context(self, question: str, context: str, live=None, on_delta=None, stop=None):
        """A question about text the user selected elsewhere. Goes straight to the AI model (no skill matching, so
        words inside the selection can't trigger commands). Returns (reply, steps)."""
        verbose = bool(config.load().get("verbose"))
        steps = []

        def trace(kind: str, msg: str):
            steps.append({"kind": kind, "text": msg})
            if live:
                live(kind, msg)

        trace("step", f"Question about {len(context):,} characters of selected text: “{question}”")
        if not self.llm.available:
            return "I need an AI model to answer that. Turn one on in Settings.", steps
        trace("step", f"Asking {self.llm.describe()}" + (" with thinking on…" if verbose else "…"))
        prompt = f"{question}\n\nSelected text:\n\"\"\"\n{context[:6000]}\n\"\"\""
        reply = self.llm.ask(prompt, trace=trace, think=verbose, on_delta=on_delta, stop=stop)
        return reply or "I couldn't get an answer from the model.", steps
