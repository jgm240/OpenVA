from __future__ import annotations

import argparse

from . import __version__, config, lang as lang_mod, llm as llm_mod, modelbuild, shell, timers, vision
from .assistant import Assistant, make_wake, strip_wake


def text_mode():
    a = Assistant(lambda t: print(f"OpenVA: {t}"))
    def show(state, **kw):
        if state == "approval":
            print(f"  ⚠ approval needed: {kw['command']}   (type yes or no)")
        elif state == "tool" and kw["status"] != "running":
            print(f"  {'●' if kw['status'] == 'ok' else '✗'} {kw['title']}" + (f"\n    ⎿ {kw['detail']}" if kw["detail"] else ""))
    a.ctx.emit = show
    a.ctx.stream = lambda c: print(c, end='', flush=True)
    print(f"OpenVA {__version__} (text mode). Type 'bye' to quit.")
    while not a.ctx.quit:
        try:
            q = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if q:
            reply, steps = a.respond_traced(q)
            if config.load().get("verbose"):
                for st in steps:
                    print(("  💭 " if st["kind"] == "thought" else "  · ") + st["text"])
            print("OpenVA:", reply)


def voice_mode(args):
    import json
    import subprocess
    import sys
    import threading

    events = args.events
    out = sys.stdout
    if events:                      # stdout becomes a JSON event stream for the app
        sys.stdout = sys.stderr

    out_lock = threading.Lock()

    def emit(state, **kw):
        if events:
            with out_lock:
                out.write(json.dumps({"state": state, **kw}) + "\n")
                out.flush()

    emit("loading")
    from .audio import Listener, Speaker
    cfg = config.load()
    tts = cfg.get("tts", {})
    mic_thr = cfg.get("mic_threshold", 0.015)
    sp = Speaker(args.voice or cfg.get("voice") or None, engine=tts.get("engine", "system"), piper_model=tts.get("model", ""),
                 barge_threshold=max(0.06, mic_thr * 4))
    stop_evt = threading.Event()    # set by the app's Stop button

    def speak(text, trace=None, tools=None, interruptible=False):
        emit("speaking", text=text, trace=trace or [], tools=tools or [])
        interrupted, audio = sp.say(text.split("```")[0].strip() or "Done.",      # code/output blocks are shown, not read aloud
                                    listen_for_interrupt=interruptible and bool(config.load().get("barge_in", True)),
                                    lang=getattr(a.ctx, "lang", "en"))
        emit("idle")
        return interrupted, audio

    a = Assistant(lambda t: speak(t))
    phrases = config.wake_words(args.wake)
    wake = make_wake(phrases + config.wake_aliases())
    emit("config", wake=phrases[0])
    force = threading.Event()       # set by the app's "Listen now"
    respond_lock = threading.Lock()

    a.ctx.emit = emit

    def respond(q, via="typed", lang=None):
        """Reply plus (when Verbose is on) the steps taken, streamed live as `trace` events; text streams as `delta`s."""
        verbose = bool(config.load().get("verbose"))
        live = (lambda kind, text: emit("trace", kind=kind, text=text)) if verbose else None
        with respond_lock:
            stop_evt.clear()
            a.ctx.via = via
            reply, steps = a.respond_traced(q, live, on_delta=lambda c: emit("delta", text=c), stop=stop_evt, lang=lang)
        return reply, (steps if verbose else [])

    if events:
        def typed(q):
            reply, steps = respond(q)
            emit("reply", query=q, text=reply, trace=steps, tools=list(a.ctx.tools))

        def ask_context(payload):
            import base64
            try:
                d = json.loads(base64.b64decode(payload).decode("utf-8"))
            except Exception:
                return
            verbose = bool(config.load().get("verbose"))
            live = (lambda kind, text: emit("trace", kind=kind, text=text)) if verbose else None
            with respond_lock:
                stop_evt.clear()
                reply, steps = a.ask_with_context(d.get("q") or "Explain this.", d.get("context") or "", live,
                                                  on_delta=lambda c: emit("delta", text=c), stop=stop_evt)
            emit("reply", query=d.get("q", ""), text=reply, trace=steps if verbose else [], tools=[])

        def pull_model(name):
            def progress(ev):
                emit("modelpull", running=True, model=name, status=ev.get("status", ""),
                     completed=ev.get("completed"), total=ev.get("total"))
            emit("modelpull", running=True, model=name, status=f"Starting download of {name}…")
            ok, err = llm_mod.pull_model(name, on_progress=progress)
            emit("modelpull", running=False, ok=ok, model=name, error=err)

        def make_model(base):
            emit("modelbuild", running=True, base=base, line=f"Building openva-ai from {base}…")
            ok, err = modelbuild.build(base, on_line=lambda line: emit("modelbuild", running=True, base=base, line=line))
            emit("modelbuild", running=False, ok=ok, base=base, error=err)

        def decide(pid, ok):
            reply = shell.resolve(a.ctx, pid, ok)       # runs the command when approved (up to 30 s)
            if reply:
                emit("action", text=reply, tools=list(a.ctx.tools))

        def read_commands():        # commands from the app: listen, stop, type <text>, approve <id>, deny <id>
            for line in sys.stdin:
                line = line.strip()
                if line == "listen":
                    force.set()
                elif line == "stop":
                    stop_evt.set()
                    sp.stop()
                elif line.startswith("type "):
                    threading.Thread(target=typed, args=(line[5:].strip(),), daemon=True).start()
                elif line.startswith("askctx "):
                    threading.Thread(target=ask_context, args=(line[7:].strip(),), daemon=True).start()
                elif line.startswith(("approve ", "deny ")):
                    verb, _, pid = line.partition(" ")
                    threading.Thread(target=decide, args=(pid.strip(), verb == "approve"), daemon=True).start()
                elif line.startswith("canceltimer "):
                    timers.cancel_id(a.ctx, line.split(" ", 1)[1].strip())
                elif line.startswith("capture_done "):
                    vision.capture_done(a.ctx, line[len("capture_done "):])
                elif line.startswith("makemodel "):
                    threading.Thread(target=make_model, args=(line[len("makemodel "):].strip(),), daemon=True).start()
                elif line.startswith("pullmodel "):
                    threading.Thread(target=pull_model, args=(line[len("pullmodel "):].strip(),), daemon=True).start()
        threading.Thread(target=read_commands, daemon=True).start()

    ln = Listener(args.model or cfg.get("whisper_model", "base.en"), mic_thr, wake_model=cfg.get("wake_model") or None,
                  languages=lang_mod.enabled())
    if lang_mod.multilingual() and not ln.multilingual_ready:
        print("Other languages are on, but the multilingual speech model isn't downloaded yet (Settings → Languages).")
    a.ctx.listener = ln

    def chime():
        if events:
            subprocess.run(["afplay", "/System/Library/Sounds/Tink.aiff"])

    emit("idle")
    print(f'Say "Hey {phrases[0]}" followed by a request (or pass --no-wake).')
    follow, carry = False, None     # follow: next utterance needs no wake word; carry: audio spoken over a reply
    while not a.ctx.quit:
        forced = force.is_set()
        force.clear()
        in_follow = (follow or carry is not None) and bool(config.load().get("follow_up", True))
        if in_follow:
            emit("followup")
            audio = ln.record(wait=8, prefix=carry)
            carry, follow = None, False
            if audio is None:
                emit("idle")
                continue
            heard = ln.transcribe(audio)
        else:
            audio = ln.record()
            if audio is None:
                emit("idle")
                continue
            heard = ln.transcribe(audio, fast=True)         # the light wake model, when one is set
        if not heard:
            emit("idle")
            continue
        print(f"you: {heard}")
        cmd = strip_wake(heard, wake)      # "Hey OpenVA ..." works even in Listen Now mode
        if cmd is None and (args.no_wake or forced or in_follow):
            cmd = heard
        if cmd is None:
            emit("idle")
            continue
        if cmd and ln.fast_wake and not in_follow:          # wake word heard: redo the command with the accurate model
            better = strip_wake(ln.transcribe(audio), wake)
            if better is not None:
                cmd = better
        if cmd == "":                      # wake word alone: listen for the request
            emit("listening")
            if events:
                chime()
            else:
                sp.say("Yes?")
            cmd = ln.listen()
            print(f"you: {cmd}")
            if not cmd:
                emit("idle")
                continue
        emit("thinking", heard=cmd)
        reply, steps = respond(cmd, via="voice", lang=ln.last_language if lang_mod.multilingual() else None)
        interrupted, spoken_over = speak(reply, steps, list(a.ctx.tools), interruptible=True)
        if interrupted and spoken_over is not None:
            carry = spoken_over                              # you talked over it: take that as the next request
        elif not stop_evt.is_set() and not interrupted:
            follow = True
    emit("quit")


def train_mode(args):
    """Wake-word enrollment: say the wake phrase a few times. We calibrate the mic and learn
    how Whisper writes it for *your* voice, so those spellings also wake the assistant."""
    import json
    import re
    import subprocess
    import sys

    out = sys.stdout
    if args.events:
        sys.stdout = sys.stderr

    def emit(state, **kw):
        if args.events:
            out.write(json.dumps({"state": state, **kw}) + "\n")
            out.flush()
        else:
            print(kw.get("text", ""))

    def chime():
        subprocess.run(["afplay", "/System/Library/Sounds/Tink.aiff"])

    emit("loading")
    from .audio import Listener
    phrase = config.wake_words(args.wake)[0]
    main_pat = make_wake([phrase])
    ln = Listener(args.model or config.load().get("whisper_model", "base.en"))
    SAMPLES, STOP = 5, {"hello", "okay", "yeah", "yes", "what", "thanks", "thank you", "stop", "the", "you"}

    emit("training", text="Stay quiet for a moment…")
    ambient = ln.ambient_level()
    threshold = round(min(0.05, max(0.01, ambient * 3)), 4)

    good, aliases, misses = 0, [], 0
    while good < SAMPLES and misses < 4:
        emit("training", text=f"Say “Hey {phrase}”  ({good + 1} of {SAMPLES})")
        chime()
        ln.threshold = threshold
        audio = ln.record(wait=10)
        heard = ln.transcribe(audio) if audio is not None else ""
        print(f"heard: {heard!r}")
        norm = re.sub(r"[^a-z0-9 ]", "", re.sub(r"^\W*(hey|hi|okay|ok|hello)\b[\s,]*", "", heard.lower())).strip()
        if not norm or len(norm.split()) > 4:
            misses += 1
            emit("training", text="I didn't catch that — try again")
            continue
        good += 1
        if strip_wake(heard, main_pat) != "" and norm not in aliases \
                and sum(c.isalnum() for c in norm) >= 4 and norm not in STOP:
            aliases.append(norm)
    if good < 3:
        emit("trained", ok=False, text="Couldn't hear you clearly. Try again somewhere quieter.")
        return
    config.save({"wake_aliases": aliases[:8], "mic_threshold": threshold})
    extra = f"Learned {len(aliases)} spelling{'s' if len(aliases) != 1 else ''} of your voice." if aliases \
        else "Whisper already understands you perfectly."
    emit("trained", ok=True, text=f"All set! {extra}")


def download_speech_model():
    """Fetches Whisper "base" (multilingual, ~145 MB) from Hugging Face into its usual cache. Used by
    Settings -> Languages -> Download so the app doesn't need a generic Python interpreter to do it."""
    from faster_whisper import WhisperModel
    WhisperModel("base", compute_type="int8")
    print("ok")


def main():
    p = argparse.ArgumentParser(prog="openva", description="OpenVA voice assistant")
    p.add_argument("--text", action="store_true", help="type instead of speaking")
    p.add_argument("--events", action="store_true", help="emit JSON state events (used by the app)")
    p.add_argument("--train", action="store_true", help="wake word training")
    p.add_argument("--no-wake", action="store_true", help="skip the wake word")
    p.add_argument("--wake", default="", help='wake word(s), comma-separated, e.g. "jarvis,hey computer"')
    p.add_argument("--model", default=None, help="Whisper model size (default: config or base.en)")
    p.add_argument("--voice", help="macOS voice name (see `say -v ?`)")
    p.add_argument("--download-speech-model", action="store_true", help="fetch the multilingual Whisper model, then exit")
    args = p.parse_args()
    if args.download_speech_model:
        download_speech_model()
    elif args.train:
        train_mode(args)
    elif args.text:
        text_mode()
    else:
        voice_mode(args)


main()
