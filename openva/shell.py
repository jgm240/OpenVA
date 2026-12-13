"""Run shell commands, but only after you approve the exact command.

  "run command ls -la"                      -> shows the command; nothing runs yet
  "run a command to show my disk space"     -> the AI model proposes a command; you still approve it
  "yes" / "approve"  (or the Allow button)  -> runs it (30 s limit); output is shown in the chat
  "no" / "deny"      (or the Deny button)   -> drops it

Risky-looking commands (sudo, rm, mv, git push, ...) can only be approved with the button or by typing, never
by a spoken "yes", so a mis-heard word can't trigger them. Every decision is logged to
~/.config/openva/commands.log. Turn the whole feature off with {"commands_enabled": false} (Settings).
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import threading
import time
import uuid
from typing import Optional

from . import cmdfix, config
from .skills import note, skill

LOG = os.path.expanduser("~/.config/openva/commands.log")
TIMEOUT = 30
APPROVAL_SECONDS = 120
MAX_OUTPUT = 3000

RISKY = [r"\bsudo\b", r"\brm\b", r"\bdd\b", r"\bmkfs", r"diskutil\s+(erase|partition|unmount)", r"\b(shutdown|reboot|halt)\b",
         r"\bchmod\s+-R", r"\bchown\s+-R", r"\bkillall\b", r"\bkill\s+-9", r"\blaunchctl\b", r"\|\s*(ba|z)?sh\b",
         r">\s*/(etc|usr|System|bin|sbin|dev)", r"\bmv\b", r"\bdefaults\s+write", r"\bnetworksetup\b",
         r"\bgit\s+(push|reset\s+--hard|clean)", r"\bbrew\s+(uninstall|remove)", r"\b(pip3?|npm)\s+(uninstall|publish)",
         r"\bosascript\b", r">\s*\S", r"\bcurl\b.*\s-[a-zA-Z]*[oO]\b"]

PROPOSE_SYSTEM = ("You write one macOS zsh command that does what the user asks. Output only the command on a single "
                  "line: no explanation, no markdown. Use ~ for the home folder. Prefer read-only commands. To delete "
                  "files or folders, move them to the Trash with mv ... ~/.Trash/ instead of using rm. If it needs "
                  "several steps, or you can't, output exactly: NONE")


def is_risky(command: str) -> bool:
    return any(re.search(p, command) for p in RISKY)


def _log(line: str) -> None:
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line.replace("\n", " ") + "\n")
    except OSError:
        pass


def _spoken_to_shell(text: str) -> str:
    """Speech recognisers write 'ls dash la'; turn the common spoken symbols back into characters."""
    out = text.strip().strip("`").strip()
    for spoken, sym in [(" dash dash ", " --"), (" dash ", " -"), (" slash ", "/"), (" tilde ", "~"), (" pipe ", " | "),
                        (" dot ", "."), (" star ", "*")]:
        out = out.replace(spoken, sym)
    return out


# ---------- tool-call rows (shown in the chat like Claude Code's tool calls) ----------
class Tools:
    """Each step is a row: a title, a status (running/ok/error) and a short detail. Rows stream to the app as they change."""

    def __init__(self, ctx):
        self.ctx = ctx

    def begin(self, title: str) -> dict:
        t = {"id": uuid.uuid4().hex[:8], "title": title, "status": "running", "detail": ""}
        self.ctx.tools.append(t)
        self.ctx.emit("tool", **t)
        return t

    def end(self, t: dict, ok: bool, detail: str = "") -> None:
        t.update(status="ok" if ok else "error", detail=detail)
        self.ctx.emit("tool", **t)
        time.sleep(0.3)                                   # long enough to read each step as it lands


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1000
    return ""


def tree_size(path: str, limit: int = 50000) -> int:
    """Total bytes under path (stops counting after `limit` files so a huge folder can't stall the reply)."""
    if os.path.isfile(path) or os.path.islink(path):
        try:
            return os.lstat(path).st_size
        except OSError:
            return 0
    total = seen = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
            seen += 1
            if seen >= limit:
                return total
    return total


# ---------- pending approval ----------
def request(ctx, command: str, summary: str = "", label: str = "", done: str = "", verify=None, wait: bool = False,
            fixit: bool = True, title: str = "", detail: str = "", button: str = "", risky: Optional[bool] = None,
            kind: str = "", who: str = "", say: str = "") -> str:
    """Park a command and ask the user. Replaces any command still waiting.
    `fixit` repairs/validates the command first (see cmdfix). `title`/`detail`/`button` give the card a human description
    (for messages, calls...) instead of just the command; `risky` overrides the automatic risk check."""
    original = command
    if fixit:
        fixed, notes, err = cmdfix.fix(command)
        if notes or err:
            T = Tools(ctx)
            t = T.begin("Check the command")
            T.end(t, err is None, err or ("adjusted for macOS: " + "; ".join(notes)))
        if err:
            _log(f"REJECTED  {original} ({err})")
            return err
        command = fixed
    old = ctx.pending
    if old:
        old["timer"].cancel()
        ctx.emit("approval_done", id=old["id"], result="replaced")
        if old.get("wait"):
            old["result"] = "The request was replaced by a newer one."
            old["wait"].set()
    pid = uuid.uuid4().hex[:8]
    p = {"id": pid, "command": command, "risky": is_risky(command) if risky is None else risky, "label": label, "done": done, "verify": verify,
         "wait": threading.Event() if wait else None, "result": "", "kind": kind, "who": who, "say": say}
    t = threading.Timer(APPROVAL_SECONDS, lambda: _expire(ctx, pid))
    t.daemon = True
    p["timer"] = t
    ctx.pending = p
    t.start()
    _log(f"REQUESTED [{pid}] {command}" + (f"   (model wrote: {original})" if original != command else ""))
    note(f"Waiting for approval to run: {command}" + (" (risky: button or typed approval only)" if p["risky"] else ""))
    ctx.emit("approval", id=pid, command=command, risky=p["risky"], title=title, detail=detail, button=button)
    btn = button or "Allow"
    how = f"Tap {btn} to go ahead." if p["risky"] else (f"Say yes, or tap {btn}." if button else "Say yes, or tap Allow, to run it.")
    risk = " It looks risky." if p["risky"] else ""
    what = summary or f"I can run: {command}"            # long generated commands aren't read aloud word for word
    what = what.rstrip(".") if what.endswith("?") else what.rstrip(".") + "."
    return f"{what}{risk} {how}"


def _expire(ctx, pid: str) -> None:
    p = ctx.pending
    if p and p["id"] == pid:
        ctx.pending = None
        if p.get("wait"):
            p["result"] = "The user didn't answer in time, so it was not run."
            p["wait"].set()
        _log(f"EXPIRED   [{pid}] {p['command']}")
        ctx.emit("approval_done", id=pid, result="expired")


def resolve(ctx, pid: Optional[str], approve: bool) -> Optional[str]:
    """Approve or deny the waiting command (pid must match when given). Returns the reply, or None if nothing waits."""
    p = ctx.pending
    if not p or (pid and p["id"] != pid):
        return None
    ctx.pending = None
    ctx.tools = []
    p["timer"].cancel()
    ctx.emit("approval_done", id=p["id"], result="approved" if approve else "denied")
    if not approve:
        _log(f"DENIED    [{p['id']}] {p['command']}")
        if p.get("wait"):
            p["result"] = "The user denied it. Do not run it."
            p["wait"].set()
            return None
        return "Okay, I won't run it."
    reply = execute(ctx, p)
    if p.get("wait"):                        # an agent is waiting for the outcome; it will write the final reply
        p["result"] = reply
        p["wait"].set()
        return None
    return reply


def execute(ctx, p: dict) -> str:
    pid, command = p["id"], p["command"]
    _log(f"APPROVED  [{pid}] {command}")
    T = Tools(ctx)
    short = command if len(command) <= 60 else command[:57] + "…"
    row = T.begin(p.get("label") or f"Run {short}")
    env = dict(os.environ)
    env["PATH"] = env.get("PATH", "") + ":/opt/homebrew/bin:/usr/local/bin"
    note(f"Running in zsh: {command}")
    try:
        r = subprocess.run(["/bin/zsh", "-c", command], capture_output=True, text=True, timeout=TIMEOUT,
                           stdin=subprocess.DEVNULL, cwd=os.path.expanduser("~"), env=env)
    except subprocess.TimeoutExpired:
        _log(f"TIMEOUT   [{pid}]")
        T.end(row, False, f"stopped after {TIMEOUT} s")
        return f"That took longer than {TIMEOUT} seconds, so I stopped it."
    except OSError as e:
        T.end(row, False, str(e))
        return f"I couldn't start it: {e}"
    out = (r.stdout + r.stderr).strip()
    if len(out) > MAX_OUTPUT:
        out = out[:MAX_OUTPUT] + "\n… (output truncated)"
    _log(f"EXIT {r.returncode} [{pid}] {len(out)} chars of output")
    block = f"\n```\n{out}\n```" if out else ""
    if r.returncode != 0:
        T.end(row, False, f"exit code {r.returncode}")
        return f"It failed with exit code {r.returncode}." + block
    T.end(row, True, "exit code 0" + (f" · {len(out.splitlines())} lines of output" if out else ""))
    if p.get("verify"):
        title, check = p["verify"]
        v = T.begin(title)
        ok, detail = check()
        T.end(v, ok, detail)
        if not ok:
            return "It ran, but I couldn't confirm it worked."
    if p.get("done"):
        return p["done"]
    if not out:
        return "Done."
    if "\n" not in out and len(out) <= 80:
        return f"Done. It printed: {out}"
    return "Done." + block


# ---------- skills ----------
def _enabled() -> bool:
    return bool(config.load().get("commands_enabled", True))


def _propose(ctx, goal: str) -> str:
    if not _enabled():
        return "Running commands is turned off in Settings."
    if not ctx.llm or not ctx.llm.available:
        return "I can do that with a command, but I need an AI model to write it. Say the exact command instead, like: run command ls ~/Downloads."
    note(f"Asking the model for a command to: {goal}")
    cmd = ctx.llm.once(PROPOSE_SYSTEM, goal)
    if not cmd:
        return "I couldn't get a command from the model."
    cmd = re.sub(r"^```\w*\s*|\s*```$", "", cmd.strip()).strip().strip("`")
    cmd = cmd.splitlines()[0].strip() if cmd else ""
    if not cmd or cmd.upper() == "NONE":
        return "I don't have a single safe command for that. Say the exact command instead: run command ..."
    return request(ctx, cmd)


# Requests like "delete the old-installers folder" are things this assistant can only do through a command,
# so they go to the approval flow instead of the chat model (which might just claim it did them).
@skill(r"^(?:please\s+|can you\s+|could you\s+|i want you to\s+)?(?:remove|delete|trash|erase|create|make|move|rename|copy|duplicate|"
       r"list|show|find|count|zip|compress|unzip|empty|clean(?:\s+up)?)\b.*\b(?:folders?|files?|director(?:y|ies)|downloads|desktop|"
       r"documents|trash|disk space|storage)\b", first=True, raw=True)
def natural_action(m, ctx):
    if config.answer_mode() != "chat":
        return None                       # the agent handles open-ended computer tasks step by step (look first, then ask)
    return _propose(ctx, m.string.strip())


@skill(r"^(?:please\s+)?(?:run|execute)\s+(?:a\s+|the\s+)?(?:shell\s+|terminal\s+)?command\s+(?:to|that|which|for)\s+(?P<goal>.+)$"
       r"|^(?:please\s+)?(?:use|open)\s+the\s+terminal\s+to\s+(?P<goal2>.+)$", first=True, raw=True)
def propose(m, ctx):
    return _propose(ctx, (m.group("goal") or m.group("goal2")).strip())


# "execute notify-send", "run ls -la ~/Downloads", or just "notify-send": a program name is clearly a command. Needs a real
# program (or a Linux one the fixer can translate) so ordinary sentences like "run the numbers" aren't treated as shell.
@skill(r"^(?:please\s+)?(?:run|execute|exec)\s+(?P<cmd>[^\s].*)$|^(?P<bare>[a-z][a-z0-9_.+-]*(?:\s+.+)?)$", first=True, raw=True)
def run_bare(m, ctx):
    cmd = (m.group("cmd") or m.group("bare") or "").strip()
    first = cmd.split()[0] if cmd else ""
    if m.group("bare") and not (first in cmdfix.LINUX_ONLY or "-" in first and cmdfix.is_command_word(first)):
        return None                                  # a bare word is only a command if it can't be English
    if not cmdfix.is_command_word(first):
        return None
    if not _enabled():
        return "Running commands is turned off in Settings."
    return request(ctx, _spoken_to_shell(cmd) if ctx.via == "voice" else cmd)


@skill(r"^(?:please\s+)?(?:run|execute|type)\s+(?:the\s+)?(?:(?:shell|terminal|bash|zsh)\s+)?command\s*[:,]?\s*(?P<cmd>.+)$"
       r"|^(?:terminal|shell|bash|zsh)\s*[:,]\s*(?P<cmd2>.+)$"
       r"|^(?:in|using)\s+(?:the\s+)?terminal,?\s*(?:run\s+)?(?P<cmd3>.+)$"
       r"|^(?:please\s+)?(?:run|execute)\s+(?P<cmd4>.+?)\s+in\s+(?:the\s+)?(?:terminal|shell)$", first=True, raw=True)
def run_command(m, ctx):
    if not _enabled():
        return "Running commands is turned off in Settings."
    cmd = (m.group("cmd") or m.group("cmd2") or m.group("cmd3") or m.group("cmd4") or "").strip()
    if not cmd:
        return "Which command should I run?"
    return request(ctx, _spoken_to_shell(cmd) if ctx.via == "voice" else cmd)


@skill(r"^(?:yes|yeah|yep|approve|approved|allow|go ahead|do it|run it|confirm|ok|okay)(?:\s+(?:please|run it|do it))?$", first=True)
def approve(m, ctx):
    p = ctx.pending
    if not p:
        return None                                   # not about a command: let other skills handle it
    if p["risky"] and ctx.via == "voice":
        return "That one looks risky, so I need you to tap Allow, or type yes."
    return resolve(ctx, p["id"], True)


@skill(r"^(?:no|nope|deny|denied|cancel|don't|do not|never mind|nevermind|abort)(?:\s+(?:it|that|please))?$", first=True)
def deny(m, ctx):
    if not ctx.pending:
        return None
    return resolve(ctx, ctx.pending["id"], False)


# ---------- common file jobs, built in code (small models write garbled commands) ----------
LOCATIONS = {"downloads": "~/Downloads", "desktop": "~/Desktop", "documents": "~/Documents", "pictures": "~/Pictures",
             "movies": "~/Movies", "music": "~/Music", "home": "~"}
_LOC = r"(?P<loc>downloads|desktop|documents|pictures|movies|music|home)(?:\s+folder)?"


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", t.lower())


def _strip_name(name: str) -> str:
    name = re.sub(r"^(?:the\s+|my\s+)?(?:folder|file|directory)?\s*(?:called|named)?\s*", "", name.strip(), flags=re.I)
    return re.sub(r"\s+(?:folder|file|directory)$", "", name, flags=re.I).strip(" \"'")


@skill(rf"^(?:please\s+|can you\s+|could you\s+)?(?:remove|delete|trash)\s+(?P<name>.+?)\s+(?:in|from|on|inside)\s+(?:my\s+|the\s+)?{_LOC}$", first=True, raw=True)
def trash_item(m, ctx):
    """check the folder -> find the item -> look inside -> tell the user what's in it -> ask -> move to Trash -> verify."""
    if not _enabled():
        return "Running commands is turned off in Settings."
    name, loc = _strip_name(m.group("name")), m.group("loc").lower()
    nice = LOCATIONS[loc]
    folder = os.path.expanduser(nice)
    T = Tools(ctx)

    t = T.begin(f"Check {nice}")
    try:
        entries = os.listdir(folder)
    except OSError:
        T.end(t, False, "can't read it")
        return f"I can't read your {loc} folder."
    T.end(t, True, f"exists · {len(entries)} items")

    t = T.begin(f"Find {name}")
    exact = [e for e in entries if _norm(e) == _norm(name)]
    near = [e for e in entries if _norm(name) and _norm(name) in _norm(e)]
    hit = exact[0] if exact else (near[0] if len(near) == 1 else None)
    if not hit:
        T.end(t, False, "no match" if not near else "several matches: " + ", ".join(near[:4]))
        return f"I couldn't find {name} in {loc}." if not near else f"More than one item in {loc} matches {name}. Be more specific."
    path = os.path.join(folder, hit)
    is_dir = os.path.isdir(path) and not os.path.islink(path)
    T.end(t, True, f"{nice}/{hit} ({'folder' if is_dir else 'file'})")

    if is_dir:
        t = T.begin(f"List contents of {hit}")
        try:
            inside = os.listdir(path)
        except OSError:
            T.end(t, False, "can't read it")
            return f"I can't look inside {hit}."
        sized = sorted(((tree_size(os.path.join(path, e)), e) for e in inside), reverse=True)
        total = sum(sz for sz, _ in sized)
        lines = [f"{e}{'/' if os.path.isdir(os.path.join(path, e)) else ''}  {human_size(sz)}" for sz, e in sized[:8]]
        if len(sized) > 8:
            lines.append(f"… and {len(sized) - 8} more")
        T.end(t, True, (f"{len(inside)} items · {human_size(total)}\n" + "\n".join(lines)) if inside else "empty")
        if inside:
            top = ", ".join(e for _, e in sized[:3]) + (f" and {len(inside) - 3} more" if len(inside) > 3 else "")
            facts = f"{hit} has {len(inside)} item{'s' if len(inside) != 1 else ''}, {human_size(total)} in total: {top}."
        else:
            facts = f"{hit} is empty."
    else:
        t = T.begin(f"Inspect {hit}")
        size = tree_size(path)
        T.end(t, True, human_size(size))
        facts = f"{hit} is a file of {human_size(size)}."

    if '"' in path or "\\" in path:
        return "That name has characters I can't handle safely. Use: run command ..."
    script = f'tell application "Finder" to delete POSIX file "{path}"'
    note(f"Moving {path} to the Trash through Finder so it can be put back")
    return request(ctx, "osascript -e " + shlex.quote(script) + " >/dev/null", fixit=False,
                   summary=f"{facts} Move it to the Trash?", label=f"Move {hit} to the Trash",
                   done=f"Done. {hit} is in the Trash, and you can put it back from there.",
                   verify=(f"Check {hit} is gone from {nice}", lambda: (not os.path.exists(path), "no longer there" if not os.path.exists(path) else "still there")))


@skill(rf"^(?:please\s+)?(?:create|make)\s+(?:a\s+|new\s+)*(?:folder|directory)\s+(?:called\s+|named\s+)?(?P<name>.+?)\s+(?:in|on|inside)\s+(?:my\s+|the\s+)?{_LOC}$", first=True, raw=True)
def make_folder(m, ctx):
    if not _enabled():
        return "Running commands is turned off in Settings."
    name, loc = m.group("name").strip(" \"'"), m.group("loc").lower()      # keep the name exactly as given ("My Test")
    if not name or "/" in name:
        return "What should the folder be called?"
    nice = LOCATIONS[loc]
    folder = os.path.expanduser(nice)
    target = os.path.join(folder, name)
    T = Tools(ctx)
    t = T.begin(f"Check {nice}")
    if not os.path.isdir(folder):
        T.end(t, False, "doesn't exist")
        return f"Your {loc} folder doesn't exist."
    T.end(t, True, "exists")
    t = T.begin(f"Check {name} doesn't exist yet")
    if os.path.exists(target):
        T.end(t, False, "already there")
        return f"There's already something called {name} in {loc}."
    T.end(t, True, "name is free")
    return request(ctx, f"mkdir -p {nice}/{shlex.quote(name)}", fixit=False, summary=f"I can create a folder called {name} in {loc}",
                   label=f"Create folder {name}", done=f"Done. {name} is in {loc}.",
                   verify=(f"Check {name} exists", lambda: (os.path.isdir(target), "folder created" if os.path.isdir(target) else "not found")))


@skill(rf"^(?:please\s+)?(?:list|show)\s+(?:me\s+)?(?:all\s+)?(?:the\s+|my\s+)?(?:files|folders|contents)\s+(?:in|of|on)\s+(?:my\s+|the\s+)?{_LOC}$", first=True, raw=True)
def list_folder(m, ctx):
    if not _enabled():
        return "Running commands is turned off in Settings."
    loc = m.group("loc").lower()
    return request(ctx, f"ls -la {LOCATIONS[loc]}", fixit=False, summary=f"I can list the files in {loc}")
