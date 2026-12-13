"""Display Graph: draws a chart in the chat.

  graph my heart rate today / stress yesterday / steps / body battery / calories / distance
  plot sin(x)  /  graph x^2 from -5 to 5
  chart 3, 5, 9, 2

The reply carries a fenced ```chart block holding JSON; the app turns it into a real chart (it is never read aloud).
"""
from __future__ import annotations

import ast
import datetime as dt
import json
import math
import operator
import os
import re
import time

from . import watch
from .skills import note, skill

_EPOCH = 978307200
_MAX_POINTS = 160
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod,
        ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {n: getattr(math, n) for n in ("sin", "cos", "tan", "asin", "acos", "atan", "sqrt", "exp", "log", "log10", "fabs")}
_FUNCS["abs"] = abs
_CONST = {"pi": math.pi, "e": math.e}

METRICS = {  # name -> (title, unit, kind, json path)
    "heart": ("Heart rate", "bpm", "line"), "stress": ("Stress", "", "line"), "steps": ("Steps", "steps", "line"),
    "battery": ("Body Battery", "", "line"), "calories": ("Calories", "kcal", "line"), "distance": ("Distance", "m", "line"),
}
_WORDS = [("heart", r"heart\s*rate|pulse|\bhr\b|bpm"), ("stress", r"stress"), ("steps", r"steps?"), ("battery", r"body\s*battery|energy"),
          ("calories", r"calor"), ("distance", r"distance|how far")]


def _eval(node, x):
    if isinstance(node, ast.Expression):
        return _eval(node.body, x)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.Name):
        if node.id == "x":
            return x
        if node.id in _CONST:
            return _CONST[node.id]
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        a, b = _eval(node.left, x), _eval(node.right, x)
        if isinstance(node.op, ast.Pow) and abs(b) > 12:
            raise ValueError("exponent too large")
        return _OPS[type(node.op)](a, b)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand, x))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and len(node.args) == 1 and not node.keywords:
        return _FUNCS[node.func.id](_eval(node.args[0], x))
    raise ValueError("unsupported expression")


def _compile(expr: str):
    expr = expr.replace("^", "**").replace("π", "pi")
    expr = re.sub(r"(\d)\s*(x|pi|\()", r"\1*\2", expr)          # 2x -> 2*x
    expr = re.sub(r"\)\s*(x|\()", r")*\1", expr)
    tree = ast.parse(expr.strip(), mode="eval")
    _eval(tree, 1.0)                                              # validates the whole expression
    return tree


def _thin(rows, limit=_MAX_POINTS):
    """Average into at most `limit` buckets so the chart stays light."""
    if len(rows) <= limit:
        return rows
    size = len(rows) / limit
    out = []
    for i in range(limit):
        part = rows[int(i * size):int((i + 1) * size)]
        if part:
            out.append((sum(p[0] for p in part) / len(part), sum(p[1] for p in part) / len(part)))
    return out


def _series(metric: str):
    try:
        with open(watch.HEALTH) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    if metric == "heart":
        return [(float(r["date"]) + _EPOCH, float(r["bpm"])) for r in d.get("heartRate", []) if r.get("bpm")]
    if metric == "stress":
        return [(float(r["date"]) + _EPOCH, float(r["value"])) for r in d.get("stress", [])]
    if metric == "steps":
        return [(float(r["date"]) + _EPOCH, float(r["cumulative"])) for r in d.get("steps", [])]
    key = {"battery": "bodyBattery", "calories": "calories", "distance": "distance"}[metric]
    return [(float(r["date"]) + _EPOCH, float(r["value"])) for r in d.get("metrics", {}).get(key, [])]


def _block(chart: dict) -> str:
    return "```chart\n" + json.dumps(chart, separators=(",", ":")) + "\n```"


def _numbers(text: str):
    nums = re.findall(r"-?\d+(?:\.\d+)?", text)
    return [float(n) for n in nums]


@skill(r"\b(?:graph|plot|chart|draw a graph|visuali[sz]e|display a graph|show (?:me )?a (?:graph|chart|plot))\b", first=True,
       examples=["graph my heart rate today", "plot sin(x)", "chart my steps", "graph 3, 5, 9, 2", "plot x^2 from -5 to 5"])
def graph(m, ctx):
    text = m.string
    low = text.lower()
    body = re.sub(r"^.*?\b(?:graph|plot|chart|visuali[sz]e)\b(?:\s+of)?\s*", "", text, count=1, flags=re.I).strip(" ?.!")
    body = re.sub(r"^(?:a\s+)?(?:graph|chart|plot)\s+(?:of\s+)?", "", body, flags=re.I)

    # 1) watch data
    for metric, pat in _WORDS:
        if re.search(pat, low):
            title, unit, _ = METRICS[metric]
            start, end, label = watch._period(low, time.time())
            rows = [(t, v) for t, v in _series(metric) if start <= t <= end]
            if len(rows) < 3:
                return f"I only have {len(rows)} {title.lower()} readings {label}. Sync your watch first, or try another period."
            rows = _thin(rows)
            vals = [v for _, v in rows]
            note(f"Charting {len(rows)} points of {title.lower()} {label}")
            chart = {"title": f"{title} {label}", "unit": unit, "kind": "time", "points": [[round(t), round(v, 1)] for t, v in rows]}
            if metric == "steps":
                return f"You've taken {max(vals):.0f} steps {label}.\n" + _block(chart)
            return (f"Here's your {title.lower()} {label}: lowest {min(vals):.0f}, highest {max(vals):.0f}, average {sum(vals) / len(vals):.0f}"
                    f"{(' ' + unit) if unit and unit != 'steps' else ''}.\n" + _block(chart))

    # 2) a function of x
    rng = re.search(r"from\s+(-?\d+(?:\.\d+)?)\s+to\s+(-?\d+(?:\.\d+)?)", body, re.I)
    lo, hi = (float(rng.group(1)), float(rng.group(2))) if rng else (-10.0, 10.0)
    expr = re.sub(r"\s+from\s+.*$", "", body, flags=re.I)
    expr = re.sub(r"^(?:y|f\(x\))\s*=\s*", "", expr.strip(), flags=re.I)
    if re.search(r"(?<![a-z])x(?![a-z])", expr, re.I) and lo < hi:
        try:
            tree = _compile(expr)
            pts = []
            for i in range(161):
                x = lo + (hi - lo) * i / 160
                try:
                    y = _eval(tree, x)
                except (ZeroDivisionError, ValueError, OverflowError):
                    continue
                if isinstance(y, complex) or not math.isfinite(y) or abs(y) > 1e9:
                    continue
                pts.append([round(x, 4), round(y, 4)])
            if len(pts) >= 5:
                return f"Here's y = {expr.strip()} from {lo:g} to {hi:g}.\n" + _block({"title": f"y = {expr.strip()}", "unit": "", "kind": "number", "points": pts})
        except (SyntaxError, ValueError, TypeError):
            pass
        return "I couldn't read that formula. Try something like: plot sin(x), or graph x^2 from -5 to 5."

    # 3) a list of numbers
    nums = _numbers(body)
    if len(nums) >= 2:
        pts = [[i + 1, n] for i, n in enumerate(nums[:200])]
        return f"Here are your {len(pts)} numbers.\n" + _block({"title": "Your numbers", "unit": "", "kind": "bars" if len(pts) <= 12 else "number", "points": pts})

    return "What should I graph? Try: graph my heart rate today, plot sin(x), or chart 3, 5, 9, 2."
