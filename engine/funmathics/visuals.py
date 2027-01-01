"""Free-form 3D visuals for lessons (everything that is not a grid of blocks).

A lesson can place and animate objects with these verbs (inside a beat's `show:` list):

  shape:   a solid. kind: box | cylinder | cone | sphere | hemisphere | pyramid | prism | tetra | torus | disc
           {id, kind, size: [sx, sy, sz], pos: [x, y, z], rot: [deg, deg, deg], color, opacity (1 = solid,
            lower = glass), grow: pop | rise | fade | none, flip: true (cone/pyramid point down),
            liquid: {color, level: 0..1}}      (a liquid inside that `fill` can raise or lower)
  fill:    {id, level: 0..1, dur}              set the liquid level of a shape
  move:    {id, to: [x, y, z], rot: [...], scale: k, dur}  or  {id, path: ["expr(t)", ...], t: [a, b], dur}
  fade:    {id, to: opacity, dur}
  remove:  {ids: [...]}                        shrink objects away
  bars:    a 3D bar chart {id, values: [..] or [[..], [..]], pos, spacing, width, height, colors, labels, dur}
  curve:   {id, fn: "sin(x)", x: [a, b]} (y = f(x), drawn in the x-z plane facing the camera)
           or {id, xyz: ["cos(t)", "sin(t)", "t/4"], t: [a, b]}; pos, scale: [sx, sy, sz], color, width, dur
  surface: {id, fn: "x**2 - y**2", x: [a, b], y: [a, b], res, pos, scale, colors: [low, high], dur}
  dots:    {id, count, seed, box: [[x0, x1], [y0, y1], [z0, z1]] | points: [[x, y, z], ...],
            rule: "x*x + z*z < 1", color, color_true, color_false, size, dur}   (appear one by one)
  line:    {id, from: [x, y, z], to: [x, y, z], color, width, dur}
  label:   {id, text, pos, size, color}         3D text that always faces the camera

Any object can take `face: true`: it (and its position) turns toward the camera around the stage centre, so a
flat graph, its axis lines and labels line up as seen by the viewer. Curves from `fn` face by default.

Positions are world units with the origin at the middle of the stage top, z up, x to the right and y away
from the camera. `scene: {frame: [w, h]}` tells the camera how big the action is (default 3 x 3).

Formulas are evaluated here, in Python, by a small whitelist evaluator (numbers, x / y / t, arithmetic and
math functions only), so the Blender side only receives plain numbers.
"""
from __future__ import annotations

import ast
import math
import random

import numpy as np

VERBS = {"shape", "fill", "move", "fade", "remove", "bars", "curve", "surface", "dots", "line", "label"}

_FUNCS = {n: getattr(np, n) for n in ("sin", "cos", "tan", "arcsin", "arccos", "arctan", "arctan2", "sqrt",
                                       "exp", "log", "log2", "log10", "abs", "floor", "ceil", "minimum",
                                       "maximum", "sinh", "cosh", "tanh", "sign", "where")}
_FUNCS.update({"asin": np.arcsin, "acos": np.arccos, "atan": np.arctan, "atan2": np.arctan2, "min": np.minimum,
               "max": np.maximum, "ln": np.log})
_CONSTS = {"pi": math.pi, "e": math.e, "tau": 2 * math.pi}
_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name, ast.Load, ast.Constant, ast.Compare,
          ast.BoolOp, ast.IfExp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod, ast.FloorDiv, ast.USub,
          ast.UAdd, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq, ast.And, ast.Or, ast.BitAnd, ast.BitOr)


class VisualError(ValueError):
    pass


def formula(expr, **vars):
    """Evaluate a math formula over numpy arrays. Only numbers, the given variables, pi/e/tau,
    arithmetic, comparisons and whitelisted math functions are allowed."""
    if isinstance(expr, (int, float)):
        return np.full_like(next(iter(vars.values()), np.zeros(1)), float(expr), dtype=float)
    src = str(expr).replace("^", "**")
    tree = ast.parse(src, mode="eval")
    for node in ast.walk(tree):
        if not isinstance(node, _NODES):
            raise VisualError(f"not allowed in a formula: {type(node).__name__} in {expr!r}")
        if isinstance(node, ast.Name) and node.id not in vars and node.id not in _FUNCS and node.id not in _CONSTS:
            raise VisualError(f"unknown name {node.id!r} in formula {expr!r}")
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and node.func.id in _FUNCS):
            raise VisualError(f"only math functions can be called in {expr!r}")
    with np.errstate(all="ignore"):
        out = eval(compile(tree, "<formula>", "eval"), {"__builtins__": {}}, {**_FUNCS, **_CONSTS, **vars})
    out = np.asarray(out, dtype=float)
    if out.shape == ():
        out = np.full_like(next(iter(vars.values())), float(out), dtype=float)
    return out


def _vec(v, default=(0.0, 0.0, 0.0)):
    if v is None:
        return list(default)
    if isinstance(v, (int, float)):
        return [float(v)] * 3
    v = [float(a) for a in v]
    return (v + list(default[len(v):]))[:3]


def _num(v, default=0.0):
    return float(default if v is None else v)


def _round(a, nd=4):
    return np.round(np.asarray(a, dtype=float), nd).tolist()


def expand(verb, params, at, dur, cues, sfx, objects, bi):
    """Turn one visual action into timeline cues. `objects` maps id -> cue (open objects)."""

    def need(key):
        if key not in params:
            raise VisualError(f"beat {bi}: {verb} needs '{key}'")
        return params[key]

    def new(kind, oid, **extra):
        if oid in objects:
            objects[oid]["t1"] = at   # same id again replaces the old object
        c = {"type": "obj", "kind": kind, "id": oid, "t0": at, "t1": None, "anims": [],
             "pos": _vec(params.get("pos")), "rot": _vec(params.get("rot")),
             "color": params.get("color", "orange"), "opacity": _num(params.get("opacity"), 1.0),
             "grow": params.get("grow", "pop"),
             # face: turn toward the camera (around the stage centre), for flat graphs and their labels
             "face": bool(params.get("face", verb == "curve" and "fn" in params)), **extra}
        cues.append(c)
        objects[oid] = c
        return c

    def target(oid):
        if oid not in objects:
            raise VisualError(f"beat {bi}: {verb} refers to unknown id {oid!r}")
        return objects[oid]

    oid = str(params.get("id", f"{verb}{len(cues)}"))
    if verb == "shape":
        kind = params.get("kind", "box")
        size = params.get("size", [1, 1, 1])
        size = [float(size)] * 3 if isinstance(size, (int, float)) else _vec(size, (1, 1, 1))
        liquid = params.get("liquid")
        c = new("shape", oid, shape=kind, size=size, flip=bool(params.get("flip", False)),
                liquid={"color": liquid.get("color", "blue"), "level": _num(liquid.get("level"), 0.0)}
                if liquid else None)
        sfx.append({"t": at, "name": "pop" if c["grow"] == "pop" else "swish"})
    elif verb == "fill":
        c = target(need("id"))
        if not c.get("liquid"):
            raise VisualError(f"beat {bi}: fill target {c['id']!r} has no liquid")
        c["anims"].append({"type": "fill", "t0": at, "dur": float(params.get("dur", dur)),
                           "to": _num(need("level"))})
        sfx.append({"t": at, "name": "pour"})
    elif verb == "move":
        c = target(need("id"))
        d = float(params.get("dur", min(dur, 1.6)))
        if "path" in params:
            ta, tb = params.get("t", [0, 1])
            ts = np.linspace(float(ta), float(tb), 120)
            pts = np.stack([formula(e, t=ts) for e in params["path"]], axis=1)
            c["anims"].append({"type": "path", "t0": at, "dur": d, "points": _round(pts),
                               "spin": _vec(params.get("spin"))})
        else:
            a = {"type": "move", "t0": at, "dur": d}
            if "to" in params:
                a["to"] = _vec(params["to"])
            if "rot" in params:
                a["rot"] = _vec(params["rot"])
            if "scale" in params:
                a["scale"] = _vec(params["scale"], (1, 1, 1)) if not isinstance(params["scale"], (int, float)) \
                    else [float(params["scale"])] * 3
            c["anims"].append(a)
        sfx.append({"t": at, "name": "whoosh"})
    elif verb == "fade":
        c = target(need("id"))
        c["anims"].append({"type": "fade", "t0": at, "dur": float(params.get("dur", 0.8)),
                           "to": _num(params.get("to"), 0.25)})
    elif verb == "remove":
        for r in params.get("ids", [params.get("id")]):
            if r in objects:
                objects.pop(r)["t1"] = at
    elif verb == "bars":
        vals = need("values")
        rows = vals if isinstance(vals[0], (list, tuple)) else [vals]
        height = _num(params.get("height"), 3.0)
        top = max(max(r) for r in rows) or 1.0
        width = _num(params.get("width"), 0.7)
        spacing = _num(params.get("spacing"), 1.0)
        colors = params.get("colors", ["orange", "purple", "teal", "pink", "yellow", "lime"])
        labels = params.get("labels")
        bars = []
        n = len(rows[0])
        for r, row in enumerate(rows):
            for k, v in enumerate(row):
                bars.append({"x": (k - (n - 1) / 2) * spacing, "y": (r - (len(rows) - 1) / 2) * spacing * 1.2,
                             "h": float(v) / top * height, "value": v,
                             "color": colors[r % len(colors)] if len(rows) > 1 else colors[k % len(colors)]})
        new("bars", oid, bars=bars, width=width, dur=float(params.get("dur", dur)),
            labels=[str(x) for x in labels] if labels else None, show_values=bool(params.get("show_values", False)))
        sfx.append({"t": at, "name": "swish"})
    elif verb == "curve":
        n = int(params.get("samples", 160))
        if "fn" in params:
            xa, xb = params.get("x", [-3, 3])
            xs = np.linspace(float(xa), float(xb), n)
            ys = formula(params["fn"], x=xs)
            pts = np.stack([xs, np.zeros_like(xs), ys], axis=1)
        else:
            ta, tb = params.get("t", [0, 2 * math.pi])
            ts = np.linspace(float(ta), float(tb), n)
            pts = np.stack([formula(e, t=ts) for e in need("xyz")], axis=1)
        pts = pts * np.asarray(_vec(params.get("scale"), (1, 1, 1)) if not isinstance(params.get("scale"), (int, float))
                               else [float(params["scale"])] * 3)
        pts = pts[np.isfinite(pts).all(axis=1)]
        new("curve", oid, points=_round(pts), width=_num(params.get("width"), 0.06),
            dur=float(params.get("dur", dur)), grow=params.get("grow", "draw"))
        sfx.append({"t": at, "name": "swish"})
    elif verb == "surface":
        res = int(params.get("res", 40))
        xa, xb = params.get("x", [-2, 2])
        ya, yb = params.get("y", [-2, 2])
        X, Y = np.meshgrid(np.linspace(float(xa), float(xb), res), np.linspace(float(ya), float(yb), res))
        Z = formula(need("fn"), x=X, y=Y)
        sc = _vec(params.get("scale"), (1, 1, 1))
        Z = np.nan_to_num(Z)
        new("surface", oid, res=res, xs=_round(X[0] * sc[0]), ys=_round(Y[:, 0] * sc[1]), z=_round(Z * sc[2]),
            colors=params.get("colors", ["#3D5AFE", "#FF4FA8"]), wire=bool(params.get("wire", True)),
            dur=float(params.get("dur", dur)), grow=params.get("grow", "rise"))
        sfx.append({"t": at, "name": "swish"})
    elif verb == "dots":
        if "points" in params:
            pts = np.asarray(params["points"], dtype=float)
        else:
            rng = random.Random(int(params.get("seed", 1)))
            box = params.get("box", [[-1, 1], [0, 0], [-1, 1]])
            pts = np.asarray([[rng.uniform(*box[0]), rng.uniform(*box[1]), rng.uniform(*box[2])]
                              for _ in range(int(params.get("count", 100)))])
        if "rule" in params:
            inside = formula(params["rule"], x=pts[:, 0], y=pts[:, 1], z=pts[:, 2]).astype(bool)
            colors = [params.get("color_true", "teal") if k else params.get("color_false", "pink") for k in inside]
        else:
            inside = np.ones(len(pts), bool)
            colors = [params.get("color", "teal")] * len(pts)
        sc = _vec(params.get("scale"), (1, 1, 1))
        new("dots", oid, points=_round(pts * np.asarray(sc)), colors=colors, size=_num(params.get("size"), 0.08),
            dur=float(params.get("dur", dur)), count_true=int(inside.sum()), count=len(pts))
        sfx.append({"t": at, "name": "sparkle"})
    elif verb == "line":
        new("line", oid, a=_vec(need("from")), b=_vec(need("to")), width=_num(params.get("width"), 0.05),
            dur=float(params.get("dur", 0.6)), grow=params.get("grow", "draw"))
        sfx.append({"t": at, "name": "whoosh"})
    elif verb == "label":
        new("label", oid, text=str(need("text")), size=_num(params.get("size"), 0.6))
    else:  # pragma: no cover
        raise VisualError(f"unknown visual verb {verb!r}")
