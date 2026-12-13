"""Repairs shell commands that an AI model wrote before you are asked to approve them.

Small models often write Linux commands (xdg-open, apt, sed -i, md5sum ...), forget to quote paths with spaces, or invent
tools. `fix()` rewrites what it safely can for macOS, then refuses commands with a syntax error or a program that
isn't installed, so the approval card only ever shows something that has a chance of working.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from typing import List, Optional, Tuple

PATH = os.environ.get("PATH", "") + ":/opt/homebrew/bin:/usr/local/bin:/usr/sbin:/sbin"

# (pattern, replacement, note). Applied in order. Replacement may be a function.
_REWRITES = [
    (r"\b(?:xdg-open|gnome-open|kde-open|gio open|nautilus|dolphin|thunar)\b", "open", "Linux opener → macOS `open`"),
    (r"\bsudo\s+(apt|apt-get|yum|dnf)\b", r"\1", "dropped sudo (Homebrew doesn't use it)"),
    (r"\b(?:apt|apt-get)\s+(?:-y\s+)?install\b", "brew install", "apt → Homebrew"),
    (r"\b(?:apt|apt-get)\s+(?:-y\s+)?(?:remove|purge)\b", "brew uninstall", "apt → Homebrew"),
    (r"\b(?:apt|apt-get)\s+update\b", "brew update", "apt → Homebrew"),
    (r"\b(?:apt|apt-get)\s+(?:-y\s+)?(?:upgrade|dist-upgrade)\b", "brew upgrade", "apt → Homebrew"),
    (r"\b(?:yum|dnf)\s+(?:-y\s+)?install\b", "brew install", "yum/dnf → Homebrew"),
    (r"\bpacman\s+-S\b", "brew install", "pacman → Homebrew"),
    (r"\bmd5sum\b", "md5 -r", "md5sum → md5 -r"),
    (r"\bsha256sum\b", "shasum -a 256", "sha256sum → shasum -a 256"),
    (r"\bsha512sum\b", "shasum -a 512", "sha512sum → shasum -a 512"),
    (r"\bsha1sum\b", "shasum", "sha1sum → shasum"),
    (r"\btac\b", "tail -r", "tac → tail -r"),
    (r"\blsb_release\b[^|;&]*|\bcat\s+/etc/os-release\b", "sw_vers", "OS info → sw_vers"),
    (r"\bhostnamectl\b[^|;&]*", "scutil --get ComputerName", "hostnamectl → scutil"),
    (r"\bip\s+(?:-[a-z]\s+)?a(?:ddr(?:ess)?)?\b(?:\s+show(?:\s+\S+)?)?", "ifconfig", "ip addr → ifconfig"),
    (r"\bip\s+r(?:oute)?\b", "netstat -rn", "ip route → netstat -rn"),
    (r"\bss\s+-[a-z]+\b", "netstat -an", "ss → netstat"),
    (r"\bfree\s+-[a-z]+\b|\bfree\b(?=\s*(?:$|[|;&]))", "vm_stat", "free → vm_stat"),
    (r"\bxclip\s+-(?:selection|sel)\s+c\w*\s+-o\b|\bxclip\s+-o\b|\bxsel\s+-o\b", "pbpaste", "clipboard read → pbpaste"),
    (r"\bxclip\b[^|;&]*|\bxsel\b[^|;&]*", "pbcopy", "clipboard write → pbcopy"),
    (r"\bps\s+(aux|-ef)\s+--sort[= ]\S+", r"ps \1", "dropped --sort (unsupported on macOS)"),
    (r"\bdu\s+([^|;&]*?)--max-depth[= ](\d+)", r"du \1-d \2", "--max-depth → -d"),
    (r"(\bls\b[^|;&]*?)\s--color(?:=\w+)?", r"\1 -G", "--color → -G"),
    (r"(\bls\b[^|;&]*?)\s--group-directories-first", r"\1", "dropped --group-directories-first"),
    (r"(\bls\b[^|;&]*?)\s--sort=size", r"\1 -S", "--sort=size → -S"),
    (r"(\bls\b[^|;&]*?)\s--sort=time", r"\1 -t", "--sort=time → -t"),
    (r"\bsed\s+-i(?![.'\"a-zA-Z])\s+(?!'')", "sed -i '' ", "BSD sed needs an empty backup suffix after -i"),
    (r"\bsed\s+-r\b", "sed -E", "sed -r → sed -E"),
    (r"\bgrep\s+-([a-zA-Z]*)P\b", r"grep -\1E", "grep -P (PCRE) → -E"),
    (r"\breadlink\s+-f\b", "realpath", "readlink -f → realpath"),
    (r"\bstat\s+-c\s+%s\b", "stat -f %z", "stat -c %s → stat -f %z"),
    (r"\bbase64\s+-w\s*0\b", "base64", "dropped -w 0"),
    (r"\btop\s+-b(?:\s*-?n\s*\d+)?", "top -l 1", "top -b → top -l 1"),
    (r"\bwget\s+(-q\s+)?(?:-O\s*(\S+)\s+)?(\S+)", lambda m: f"curl -L{'sS' if m.group(1) else ''} -o {m.group(2)} {m.group(3)}" if m.group(2) else f"curl -L{'sS' if m.group(1) else ''}O {m.group(3)}", "wget → curl"),
    (r"\bnotify-send\s*$", "osascript -e 'display notification \"Hello from OpenVA\" with title \"OpenVA\"'", "notify-send → display notification"),
    (r"\bnotify-send\s+(?:['\"]([^'\"]*)['\"]|(\S+))(?:\s+['\"]?([^'\"]*)['\"]?)?",
     lambda m: "osascript -e " + shlex.quote(f'display notification "{(m.group(3) or m.group(2) or "").replace(chr(34), "")}" with title "{(m.group(1) or "OpenVA").replace(chr(34), "")}"'),
     "notify-send → display notification"),
    (r"(?<![\w/.-])python(?!3)(?=\s|$)", "python3", "python → python3"),
    (r"(?<![\w/.-])pip(?!3)(?=\s|$)", "pip3", "pip → pip3"),
    (r"(?<![\w/.-])timeout\s+(\d+)\s+", "", "dropped `timeout` (not on macOS; OpenVA already stops long commands)"),
    (r"^\s*(?:less|more)\s+(\S+)\s*$", r"head -n 200 \1", "less is interactive → head"),
    (r"^\s*man\s+(\S+)\s*$", r"man \1 | col -b | head -n 80", "man is interactive → piped"),
    (r"^\s*top\s*$", "top -l 1 | head -n 15", "top is interactive → one snapshot"),
]

# Names that only exist on Linux: a bare "notify-send" or "execute xdg-open ..." is clearly a command, not English.
LINUX_ONLY = {"xdg-open", "gnome-open", "kde-open", "notify-send", "apt", "apt-get", "yum", "dnf", "pacman", "systemctl", "journalctl", "md5sum",
              "sha256sum", "sha1sum", "sha512sum", "tac", "xclip", "xsel", "lsb_release", "hostnamectl", "nautilus", "dolphin", "ufw", "iptables",
              "dpkg", "snap", "free", "apt-cache", "service"}


def is_command_word(word: str) -> bool:
    """True when `word` is a program on this Mac or a well-known Linux command we can translate."""
    w = word.strip()
    return bool(w) and (w in LINUX_ONLY or shutil.which(w, path=PATH) is not None or w.startswith(("./", "/", "~/")))


# Things with no macOS equivalent we can substitute safely.
_UNSUPPORTED = [
    (r"\bsystemctl\b|\bjournalctl\b", "systemctl and journalctl don't exist on macOS (try `launchctl` or `brew services`)"),
    (r"\bdate\s+-d\b", "`date -d` doesn't exist on macOS (it uses `date -v`)"),
    (r"\bfind\b[^|;&]*-printf\b", "BSD find has no -printf"),
    (r"/proc/", "/proc doesn't exist on macOS"),
    (r"(?:^|[|;&]\s*|&&\s*)(?:sudo\s+)?(?:vim|vi|nano|emacs|htop|watch)\b", "interactive programs can't run here"),
    (r"\bapt-cache\b|\bdpkg\b|\bsnap\b", "that package tool doesn't exist on macOS"),
    (r"\bufw\b|\biptables\b", "that firewall tool doesn't exist on macOS"),
]

_BUILTINS = {"cd", "echo", "export", "alias", "unset", "source", ".", "set", "test", "[", "[[", "true", "false", "if", "then", "else", "fi",
             "for", "do", "done", "while", "case", "esac", "printf", "pwd", "read", "exit", "return", "eval", "exec", "type", "wait", "time",
             "command", "builtin", "noglob", "nocorrect", "local", "typeset", "unalias", "history", "jobs", "kill", "umask", "ulimit", "trap", "cd.."}
_PATH_CMDS = {"open", "cat", "ls", "rm", "mv", "cp", "head", "tail", "mkdir", "touch", "du", "stat", "file", "qlmanage", "code", "less", "wc",
              "unzip", "zip", "tar", "chmod", "ln", "cd", "rmdir", "sort", "diff", "shasum", "md5", "xattr", "mdls", "textutil", "say", "afplay"}


def _quote_spaced_paths(cmd: str, notes: List[str]) -> str:
    """`open /Users/me/Screenshot 2026-12-12.png` → quote the path when the words together are a real file."""
    parts = re.split(r"(\|\||&&|\||;)", cmd)
    out = []
    for seg in parts:
        if seg in ("||", "&&", "|", ";") or not seg.strip():
            out.append(seg)
            continue
        if any(c in seg for c in "\"'`$()<>"):         # already quoted / complex: leave it alone
            out.append(seg)
            continue
        toks = seg.split()
        if not toks or toks[0] not in _PATH_CMDS:
            out.append(seg)
            continue
        res, i, changed = [toks[0]], 1, False
        while i < len(toks):
            t = toks[i]
            if t.startswith(("/", "~")):
                hit = None
                for j in range(len(toks), i + 1, -1):  # longest run of words that together name an existing path
                    cand = " ".join(toks[i:j])
                    if os.path.exists(os.path.expanduser(cand)):
                        hit = (cand, j)
                        break
                if hit:
                    cand, j = hit
                    q = shlex.quote(cand)
                    if cand.startswith("~/"):          # keep ~ working: use $HOME in a double-quoted string
                        q = '"$HOME/' + cand[2:].replace('"', '\\"') + '"'
                    res.append(q)
                    notes.append(f"quoted a path with spaces: {cand}")
                    changed = True
                    i = j
                    continue
            res.append(t)
            i += 1
        if changed:
            lead, trail = seg[:len(seg) - len(seg.lstrip())], seg[len(seg.rstrip()):]
            out.append(lead + " ".join(res) + trail)
        else:
            out.append(seg)
    return "".join(out)


def _first_words(cmd: str) -> List[str]:
    words = []
    for seg in re.split(r"\|\||&&|\||;|\n|\(|\)", cmd):
        toks = seg.split()
        while toks and (re.match(r"^\w+=", toks[0]) or toks[0] in ("sudo", "env", "nohup", "time", "exec", "command")):
            toks = toks[1:]
        if toks:
            words.append(toks[0].strip("`$({"))
    return words


def fix(cmd: str) -> Tuple[str, List[str], Optional[str]]:
    """Returns (fixed_command, notes_about_what_changed, error_or_None)."""
    notes: List[str] = []
    c = cmd.strip()
    c = re.sub(r"^```\w*\s*|\s*```$", "", c).strip()
    c = re.sub(r"^\$\s+", "", c)                              # a pasted "$ " prompt
    c = c.strip("`").strip()
    lines = [l.strip() for l in c.splitlines() if l.strip() and not l.strip().startswith("#")]
    if len(lines) > 1:
        if any(re.search(r"<<|\\$", l) for l in lines):
            return c, notes, "That is a multi-line script; I only run single commands."
        c = " && ".join(lines)
        notes.append("joined several lines with &&")
    if not c:
        return c, notes, "The model didn't write a command."

    for pat, why in _UNSUPPORTED:
        if re.search(pat, c):
            return c, notes, f"I can't run that on a Mac: {why}."

    for pat, rep, why in _REWRITES:
        new = re.sub(pat, rep, c, flags=re.M)
        if new != c:
            notes.append(why)
            c = new
    c = _quote_spaced_paths(c, notes)
    c = re.sub(r"\s{2,}", " ", c).strip()
    if re.search(r"(\|\||&&|\||\\)\s*$", c) or re.match(r"^\s*(\|\||&&|\|)", c):
        return c, notes, "The command is cut off (it ends or starts with an operator)."

    r = subprocess.run(["/bin/zsh", "-n", "-c", c], capture_output=True, text=True)
    if r.returncode != 0:
        return c, notes, "The command has a syntax error: " + (r.stderr.strip().splitlines() or ["unknown"])[0][:120]

    for w in _first_words(c):
        if w in _BUILTINS or w.startswith(("/", "./", "~", "$")) or w == "!":
            continue
        if shutil.which(w, path=PATH) is None:
            probe = subprocess.run(["/bin/zsh", "-c", f"whence -w -- {shlex.quote(w)}"], capture_output=True, text=True, env={**os.environ, "PATH": PATH})
            if "none" in probe.stdout or probe.returncode != 0:
                hint = f" (try `brew install {w}`)" if re.fullmatch(r"[a-z][a-z0-9-]*", w) else ""
                return c, notes, f"`{w}` isn't installed on this Mac{hint}."
    return c, notes, None
