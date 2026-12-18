"""The AI decides what to do with a request. Two small, constrained model calls (small models do badly with one big prompt):

  1. ROUTE  - pick exactly one of: a built-in skill, "chat", "web" or "files". The reply is forced into that list (structured output),
              so it can't be an invented name, and the same model reads any language.
  2. DETAILS- for a skill: write the command in that skill's example form; for the web: write the search query.

Then the chosen thing runs. No keyword matching across skills happens here; the skill's own pattern is only used to pull the details
(names, times, numbers) out of the command the AI wrote. If the model can't be reached, the classic keyword commands take over.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from typing import Optional

from . import agent, lang as lang_mod, web
from .catalog import CATALOG
from .skills import run_skill

EXTRA_ROUTES = {
    "chat": "just talk: conversation, opinions, advice, writing, explanations and facts that don't change (answer from your own knowledge)",
    "web": "needs the Internet: news, sports results, scores, prices, who currently holds an office or job, recent events, anything after 2024, or facts you are unsure of",
    "files": "work with files, folders or the shell on this Mac: find, read, organize, delete, or run a command",
}
ROUTES = list(CATALOG) + list(EXTRA_ROUTES)
_ROUTE_SCHEMA = {"type": "object", "properties": {"route": {"type": "string", "enum": ROUTES}}, "required": ["route"]}
_ROUTE_SYSTEM = ("You route requests for a voice assistant on a Mac. The user may write in any language. Choose the ONE route that fits the MEANING of their latest "
                 "request. Prefer a built-in skill whenever one fits. Use the conversation to understand follow-ups.\nRoutes:\n{lines}\n"
                 "Examples of tricky choices:\n"
                 "  \"open Calculator\" -> open_app (launching an app)   \"what is 12 times 7\" -> calc (maths)\n"
                 "  \"why is the sky blue\" -> chat (a question to explain)   \"define serendipity\" -> define (one word's meaning)\n"
                 "  \"tell Mama I'm late\" -> send_message   \"translate hello to French\" -> translate\n"
                 "  \"how was my HR throughout the day\" -> heart_rate_day   \"my pulse now\" -> heart_rate   \"plot sin(x)\" -> graph\n"
                 "  \"who won the cup in 2026\" -> web   \"find my invoice pdf\" -> files   \"good morning\" -> briefing\n"
                 "  \"df -h my pc\" or \"check disk space\" -> files (a shell/system check, not a briefing)\n"
                 "Answer with JSON: {{\"route\": \"<name>\"}}.")


def _route_lines() -> str:
    lines = [f"  {n}: {d}" for n, (d, _ex) in CATALOG.items()] + [f"  {n}: {d}" for n, d in EXTRA_ROUTES.items()]
    return "\n".join(lines)


def _context(ctx, n: int = 4) -> str:
    h = [m for m in (ctx.llm.history[-n:] if ctx.llm else []) if isinstance(m.get("content"), str)]
    return "".join(f"{'User' if m['role'] == 'user' else 'Assistant'}: {m['content'][:160]}\n" for m in h)


def _json(text: Optional[str]) -> dict:
    try:
        m = re.search(r"\{.*\}", text or "", re.S)
        return json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}


def decide(ctx, text: str) -> Optional[str]:
    """Step 1: the route name, or None if the model couldn't be reached."""
    prior = _context(ctx)
    user = (f"Conversation so far:\n{prior}\n" if prior else "") + f'Latest request: "{text}"'
    out = ctx.llm.chat(_ROUTE_SYSTEM.format(lines=_route_lines()), [{"role": "user", "content": user}], 24, 0, schema=_ROUTE_SCHEMA)
    route = _json(out).get("route")
    return route if route in ROUTES else None


def skill_request(ctx, name: str, text: str, retry: bool = False) -> Optional[str]:
    """Step 2 for a skill: the command in the skill's example form."""
    desc, example = CATALOG[name]
    system = (f'The user wants the built-in skill "{name}" ({desc}). Write the command for it in English, in exactly this form: "{example}". '
              "Fill in the user's details (names, times, numbers, places) and keep names exactly as written. For messages, notes and reminders keep "
              "the text to send or save in the user's own words and language, word for word. Include ONLY details the user actually said: never copy the "
              "example's details and never invent a place, name, number or time. If the user gave no place, leave it out (\"what's the weather\"). "
              + ("Your last attempt didn't fit the skill; follow the example form more closely. " if retry else "") + 'Answer with JSON: {"request": "..."}.')
    prior = _context(ctx, 2)
    user = (f"Conversation so far:\n{prior}\n" if prior else "") + f'Latest request: "{text}"'
    out = ctx.llm.chat(system, [{"role": "user", "content": user}], 80, 0,
                       schema={"type": "object", "properties": {"request": {"type": "string"}}, "required": ["request"]})
    req = _json(out).get("request")
    return req.strip() if isinstance(req, str) and req.strip() else None


def search_query(ctx, text: str) -> str:
    """Step 2 for the web: a good search query (uses the conversation to resolve "the 2026 one")."""
    system = (f"Write ONE web search query (English, 3 to 8 words) that finds the answer to the user's latest question. Keep the actual names, years and proper "
              f"nouns the user used; don't drop or change them, and don't copy words from this instruction itself. Use the conversation only to resolve references "
              f"like \"it\" or \"that one\". Today is {dt.date.today():%A, %B %-d, %Y}: use that ONLY if the question needs a relative date worked out "
              f"(\"this year\", \"next week\"), never add the year or date to a query that didn't ask for one. Answer with JSON: {{\"query\": \"...\"}}.")
    prior = _context(ctx, 4)
    out = ctx.llm.chat(system, [{"role": "user", "content": (f"Conversation so far:\n{prior}\n" if prior else "") + f'Latest question: "{text}"'}], 40, 0,
                       schema={"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]})
    q = _json(out).get("query")
    return q.strip() if isinstance(q, str) and q.strip() else text


def handle(ctx, text: str, code: str, trace, verbose: bool, on_delta=None, stop=None) -> Optional[str]:
    """Decide and carry out. Returns the reply, or None when the model couldn't be reached (the caller then falls back to keyword commands)."""
    route = decide(ctx, text)
    if route is None:
        return None
    trace("step", f"The AI chose: {route}")
    llm = ctx.llm
    fell_back = False

    if route in CATALOG:
        for attempt in (0, 1):
            req = skill_request(ctx, route, text, retry=bool(attempt))
            if not req:
                break
            trace("step", f"Skill request: “{req}”")
            status, reply = run_skill(route, req, ctx)
            if status == "ok" and reply is not None:
                llm.history += [{"role": "user", "content": text}, {"role": "assistant", "content": reply}]
                return reply
            if status == "unknown":
                break
        trace("step", "That skill couldn't read the request, so the AI answers directly instead")
        route, fell_back = "chat", True

    if route == "web":
        if not web.enabled():
            return "Web search is turned off in Settings → Internet."
        return web.answer(ctx, search_query(ctx, text), question=text if code != "en" else None)

    if route == "files":
        return agent.run(ctx, text, lang=code, skills=False)

    trace("step", f"Answering with {llm.describe()}" + (" (thinking on)" if verbose else ""))
    extra = lang_mod.reply_instruction(code) + (" You cannot see the user's watch, files, apps or system status, and no action has been taken. Never claim something was done or completed; say you can't tell." if fell_back else "")
    return llm.ask(text, trace=trace, think=verbose, on_delta=on_delta, stop=stop, system_extra=extra)
