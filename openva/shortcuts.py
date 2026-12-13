"""Run macOS Shortcuts by voice: "run my morning routine shortcut", "run the shortcut lights off"."""
from __future__ import annotations

import difflib
import re
import shlex
import subprocess
from typing import List, Optional

from . import shell
from .shell import Tools
from .skills import note, skill


def _names() -> List[str]:
    r = subprocess.run(["shortcuts", "list"], capture_output=True, text=True, timeout=15)
    return [l.strip() for l in r.stdout.splitlines() if l.strip()] if r.returncode == 0 else []


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", t.lower())


def _match(name: str, names: List[str]):
    """(exact_name | None, fuzzy_name | None)"""
    n = _norm(name)
    for s in names:
        if _norm(s) == n:
            return s, None
    close = difflib.get_close_matches(n, [_norm(s) for s in names], n=1, cutoff=0.8)
    if close:
        return None, next(s for s in names if _norm(s) == close[0])
    return None, None


def run(ctx, name: str) -> str:
    T = Tools(ctx)
    t = T.begin(f"Run shortcut {name}")
    try:
        r = subprocess.run(["shortcuts", "run", name], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        T.end(t, False, "took longer than 60 s")
        return f"{name} is taking too long, so I stopped waiting."
    out = (r.stdout + r.stderr).strip()
    if r.returncode != 0:
        T.end(t, False, out.splitlines()[0] if out else f"exit code {r.returncode}")
        return f"The shortcut {name} failed."
    T.end(t, True, out.splitlines()[0][:80] if out else "finished")
    return f"Ran {name}." + (f" It returned: {out[:120]}" if out and "\n" not in out and len(out) < 120 else "")


def _go(ctx, wanted: str, strict: bool) -> Optional[str]:
    try:
        names = _names()
    except (OSError, subprocess.TimeoutExpired):
        return "I couldn't reach the Shortcuts app." if strict else None
    exact, fuzzy = _match(wanted, names)
    if not strict and not exact and not fuzzy:
        return None                                   # just a guess ("run the numbers"): don't show a failed search row
    T = Tools(ctx)
    t = T.begin(f"Find shortcut “{wanted}”")
    if exact:
        T.end(t, True, exact)
        return run(ctx, exact)
    if fuzzy:
        T.end(t, True, f"closest match: {fuzzy}")
        label = f"Run shortcut {fuzzy}"
        return shell.request(ctx, f"shortcuts run {shlex.quote(fuzzy)}", fixit=False, summary=f"I'm not sure, but you may mean the shortcut {fuzzy}. Run it?", label=label)
    T.end(t, False, "no such shortcut")
    if not strict:
        ctx.tools.remove(t)                           # it was only a guess; don't clutter the chat
        return None
    return f"I couldn't find a shortcut called {wanted}."


@skill(r"^(?:please\s+)?(?:list|show)\s+(?:me\s+)?(?:all\s+)?(?:my\s+)?shortcuts$", first=True)
def list_shortcuts(m, ctx):
    try:
        names = _names()
    except (OSError, subprocess.TimeoutExpired):
        return "I couldn't reach the Shortcuts app."
    if not names:
        return "You don't have any shortcuts yet."
    note(f"{len(names)} shortcuts")
    return f"You have {len(names)} shortcuts, including " + ", ".join(names[:5]) + "." + "\n```\n" + "\n".join(names) + "\n```"


@skill(r"^(?:please\s+)?(?:run|start|launch|trigger)\s+(?:my\s+|the\s+)?(?P<n>.+?)\s+shortcut$|^(?:please\s+)?(?:run|start|launch|trigger)\s+(?:my\s+|the\s+)?shortcut\s+(?:called\s+|named\s+)?(?P<n2>.+)$", first=True, raw=True)
def run_shortcut(m, ctx):
    return _go(ctx, (m.group("n") or m.group("n2")).strip(), strict=True)


@skill(r"^(?:please\s+)?run\s+(?!(?:a\s+|the\s+)?command\b)(?:my\s+|the\s+)?(?P<n>[a-z0-9][a-z0-9 ]{2,})$", first=True, raw=True)
def run_named(m, ctx):
    """"run my morning routine": only acts when that really is one of your shortcuts, else other skills get a turn."""
    n = m.group("n").strip()
    if n.lower().startswith(("command", "a command", "the command")):
        return None
    return _go(ctx, n, strict=False)
