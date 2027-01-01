# Free-form 3D visuals ("obj" cues from funmathics/visuals.py): solids with liquid, bar charts, curves,
# surfaces, dots, lines and labels. Run inside render_lesson.py's namespace (exec) so it can use its
# helpers (prim, new_mat, col, text_obj, easing functions, ...).
#
# Every object has: pos (base point; z = height above the stage top), rot (degrees), opacity, a grow-in
# style (pop / rise / fade / draw / none), a list of timed animations, and an end time t1.

OBJ_SMOOTH = {"cylinder", "cone", "sphere", "hemisphere", "torus", "disc"}

# extra colour names for objects ("yellow" is the theme's highlight colour, cyan in the space theme)
for _k, _v in {"gold": "#FFC531", "sky": "#7FD3FF", "water": "#2F8CFF", "mint": "#5CF2B0", "coral": "#FF7A5C",
               "violet": "#8C6CFF", "silver": "#C9D2E0", "magenta": "#FF3FA4"}.items():
    HEX.setdefault(_k, _v)


def _world(p):
    return Vector((p[0], p[1], STAGE_TOP + p[2]))


def obj_material(name, color, opacity=1.0, glow=0.0):
    """Solid or glass. Glass keeps a bright rim (Fresnel) so its outline reads against the sky."""
    m = new_mat(name, col(color), rough=0.3 if opacity >= 1 else 0.08,
                alpha=None if opacity >= 1 else opacity)
    sh = shader(m)
    nt = m.node_tree
    if opacity < 1:
        lw = nt.nodes.new("ShaderNodeLayerWeight")
        lw.inputs["Blend"].default_value = 0.25
        rim = nt.nodes.new("ShaderNodeMath")
        rim.operation = "MULTIPLY"
        rim.inputs[1].default_value = 2.2
        nt.links.new(lw.outputs["Facing"], rim.inputs[0])
        nt.links.new(rim.outputs[0], sh.inputs["Emission Strength"])
        sh.inputs["Emission Color"].default_value = col("white")
    elif glow:
        sh.inputs["Emission Strength"].default_value = glow
    try_set(m, "use_backface_culling", False)
    return m


def _set_alpha(m, a):
    sh = shader(m)
    if "Alpha" in sh.inputs:
        sh.inputs["Alpha"].default_value = a
    if a < 1:
        try_set(m, "surface_render_method", "BLENDED") or try_set(m, "blend_method", "BLEND")


def shape_mesh(kind, size, flip=False):
    """A mesh at its real size with its origin at the middle of its base (z = 0 is the bottom)."""
    sx, sy, sz = size
    if kind == "box":
        o = link(bpy.data.objects.new("Shape", rounded_box_mesh("ShapeBox", sx, sy, sz, radius=min(0.08, min(size) / 6))))
        o.data.transform(Matrix.Translation((0, 0, sz / 2)))
        return o
    if kind in ("cylinder", "disc", "prism"):
        verts = 3 if kind == "prism" else 96
        o = prim("cylinder", "Shape", vertices=verts, radius=sx / 2, depth=sz if kind != "disc" else max(sz, 0.06))
    elif kind in ("cone", "pyramid", "tetra"):
        verts = {"cone": 96, "pyramid": 4, "tetra": 3}[kind]
        r = sx / 2 * (math.sqrt(2) if kind == "pyramid" else 1)
        o = prim("cone", "Shape", vertices=verts, radius1=r, radius2=0, depth=sz,
                 rotation=(0, 0, math.pi / 4 if kind == "pyramid" else 0))
        bpy.ops.object.transform_apply(rotation=True)
        if flip:
            o.data.transform(Matrix.Rotation(math.pi, 4, "X"))
    elif kind in ("sphere", "hemisphere"):
        o = prim("uv_sphere", "Shape", segments=96, ring_count=48, radius=sx / 2)
        if kind == "hemisphere":
            bm = bmesh.new()
            bm.from_mesh(o.data)
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < -1e-4], context="VERTS")
            bmesh.ops.holes_fill(bm, edges=bm.edges)
            bm.to_mesh(o.data)
            bm.free()
            o.data.transform(Matrix.Translation((0, 0, -sx / 2)))
        if abs(sz - sx) > 1e-6 and kind == "sphere":
            o.data.transform(Matrix.Diagonal((1, 1, sz / sx, 1)))
    elif kind == "torus":
        minor = sz / 2
        o = prim("torus", "Shape", major_radius=sx / 2 - minor, minor_radius=minor, major_segments=96,
                 minor_segments=32)
    else:
        raise SystemExit(f"unknown shape kind {kind!r}")
    if abs(sy - sx) > 1e-6:
        o.data.transform(Matrix.Diagonal((1, sy / sx, 1, 1)))
    zmin = min(v.co.z for v in o.data.vertices)
    o.data.transform(Matrix.Translation((0, 0, -zmin)))
    if kind in OBJ_SMOOTH:
        for p in o.data.polygons:
            p.use_smooth = True
        try:
            o.data.set_sharp_from_angle(angle=math.radians(40))
        except Exception:
            pass
    return o


def liquid_profile(kind, size, flip):
    """Radius of the inside of a container at height z (0..h), for lathe-built liquid."""
    sx, sy, sz = size
    r = sx / 2 * 0.94
    if kind in ("cone", "pyramid", "tetra"):
        return (lambda z: r * (z / sz)) if flip else (lambda z: r * (1 - z / sz))
    if kind == "sphere":
        R = sx / 2
        return lambda z: 0.96 * math.sqrt(max(0.0, R * R - (z - R) ** 2))
    if kind == "hemisphere":   # a bowl sitting on its rim... treat as dome: radius shrinks upward
        R = sx / 2
        return lambda z: 0.96 * math.sqrt(max(0.0, R * R - z * z))
    return lambda z: r


def build_liquid(me, kind, size, flip, level):
    """(Re)build the liquid mesh for a fill level 0..1 as a lathe of the container's inside profile."""
    sx, sy, sz = size
    h = max(1e-3, level * sz * 0.97)
    segs = {"pyramid": 4, "tetra": 3, "prism": 3, "box": 4}.get(kind, 64)
    rad = liquid_profile(kind, size, flip)
    rings = 2 if kind in ("cylinder", "box", "prism", "disc") else 16
    bm = bmesh.new()
    rows = []
    off = math.pi / 4 if kind in ("pyramid", "box") else 0.0
    for i in range(rings + 1):
        z = h * i / rings
        if kind == "box":
            rr = 1.0
        else:
            rr = max(rad(z), 1e-4)
        row = []
        for k in range(segs):
            a = off + 2 * math.pi * k / segs
            if kind == "box":
                x, y = (sx * 0.94 / 2) * math.copysign(1, math.cos(a)), (sy * 0.94 / 2) * math.copysign(1, math.sin(a))
            else:
                x, y = rr * math.cos(a), rr * math.sin(a) * (sy / sx)
            row.append(bm.verts.new((x, y, z + 0.01)))
        rows.append(row)
    for i in range(rings):
        for k in range(segs):
            bm.faces.new((rows[i][k], rows[i][(k + 1) % segs], rows[i + 1][(k + 1) % segs], rows[i + 1][k]))
    bm.faces.new(list(reversed(rows[0])))
    bm.faces.new(rows[-1])
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = kind not in ("box", "pyramid", "tetra", "prism")


def build_obj(i, c):
    k = c["kind"]
    ex = {"mats": []}
    if k == "shape":
        root = link(bpy.data.objects.new(f"Obj_{c['id']}", None))
        body = shape_mesh(c["shape"], c["size"], c.get("flip"))
        m = obj_material(f"ObjMat{i}", c["color"], c["opacity"])
        set_material(body, m)
        body.parent = root
        if c["opacity"] < 0.6:
            try_set(body, "visible_shadow", False)
        ex.update(body=body, mats=[m])
        if c.get("liquid"):
            me = bpy.data.meshes.new(f"Liquid{i}")
            liq = link(bpy.data.objects.new(f"Liquid_{c['id']}", me))
            lm = obj_material(f"LiqMat{i}", c["liquid"]["color"], 1.0, glow=0.25)
            _set_alpha(lm, 0.9)
            liq.data.materials.append(lm)
            liq.parent = root
            ex.update(liquid=liq, level=-1.0)
        return root, ex
    if k == "bars":
        root = link(bpy.data.objects.new(f"Obj_{c['id']}", None))
        bars = []
        for j, b in enumerate(c["bars"]):
            h = max(b["h"], 0.02)
            me = rounded_box_mesh(f"Bar{i}_{j}", c["width"], c["width"], h, radius=min(0.06, c["width"] / 6))
            me.transform(Matrix.Translation((0, 0, h / 2)))
            o = link(bpy.data.objects.new(f"Bar{i}_{j}", me))
            m = obj_material(f"BarMat{i}_{j}", b["color"], 1.0, glow=0.15)
            set_material(o, m)
            o.parent = root
            o.location = (b["x"], b["y"], 0)
            lab = None
            if c.get("show_values"):
                lab = text_obj(f"BarVal{i}_{j}", str(b["value"]), 0.55, fill=new_mat(f"BV{i}{j}", col("white"),
                                                                                       emission=True), outline=0.12)
            bars.append((o, b, lab))
        names = []
        if c.get("labels"):
            n = len(c["labels"])
            for j, txt in enumerate(c["labels"]):
                x = c["bars"][j]["x"] if j < len(c["bars"]) else 0
                names.append((text_obj(f"BarLbl{i}_{j}", txt, 0.5, fill=new_mat(f"BL{i}{j}", col("white"),
                                                                              emission=True), outline=0.12), x))
        ex.update(bars=bars, names=names)
        return root, ex
    if k == "curve":
        cd = bpy.data.curves.new(f"Curve{i}", "CURVE")
        cd.dimensions = "3D"
        sp = cd.splines.new("POLY")
        pts = c["points"]
        sp.points.add(len(pts) - 1)
        for p, q in zip(sp.points, pts):
            p.co = (q[0], q[1], q[2], 1)
        cd.bevel_depth = c["width"]
        cd.bevel_resolution = 4
        cd.use_fill_caps = True
        try_set(cd, "bevel_factor_mapping_end", "SPLINE")
        root = link(bpy.data.objects.new(f"Obj_{c['id']}", cd))
        m = glow_mat(f"CurveMat{i}", HEX.get(c["color"], c["color"]), 2.2)
        cd.materials.append(m)
        pen = prim("uv_sphere", "Pen", segments=16, ring_count=8, radius=c["width"] * 2.4)
        set_material(pen, glow_mat(f"Pen{i}", "#FFFFFF", 4.0))
        pen.parent = root
        seg = [0.0]
        for a, b in zip(pts, pts[1:]):
            seg.append(seg[-1] + math.dist(a, b))
        ex.update(curve=cd, pen=pen, cum=[s / (seg[-1] or 1) for s in seg], pts=pts)
        return root, ex
    if k == "surface":
        xs, ys, Z = c["xs"], c["ys"], c["z"]
        n = len(xs)
        me = bpy.data.meshes.new(f"Surf{i}")
        verts = [(xs[a], ys[b], Z[b][a]) for b in range(n) for a in range(n)]
        faces = [(b * n + a, b * n + a + 1, (b + 1) * n + a + 1, (b + 1) * n + a)
                 for b in range(n - 1) for a in range(n - 1)]
        me.from_pydata(verts, [], faces)
        for p in me.polygons:
            p.use_smooth = True
        root = link(bpy.data.objects.new(f"Obj_{c['id']}", me))
        m = bpy.data.materials.new(f"SurfMat{i}")
        try_set(m, "use_nodes", True)
        nt = m.node_tree
        bsdf = nt.nodes.get("Principled BSDF") or nt.nodes.new("ShaderNodeBsdfPrincipled")
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = col(c["colors"][0])
        ramp.color_ramp.elements[1].color = col(c["colors"][-1])
        nt.links.new(tc.outputs["Generated"], sep.inputs[0])
        nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 0.35
        bsdf.inputs["Roughness"].default_value = 0.35
        try_set(m, "use_backface_culling", False)
        me.materials.append(m)
        if c.get("wire"):
            w = link(bpy.data.objects.new(f"SurfWire{i}", me.copy()))
            mod = w.modifiers.new("Wire", "WIREFRAME")
            mod.thickness = 0.012
            w.data.materials.clear()
            w.data.materials.append(glow_mat(f"SurfWireMat{i}", "#FFFFFF", 0.9))
            w.parent = root
        return root, ex
    if k == "dots":
        root = link(bpy.data.objects.new(f"Obj_{c['id']}", None))
        proto = bpy.data.meshes.new(f"DotMesh{i}")
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=c["size"])
        bm.to_mesh(proto)
        bm.free()
        for p in proto.polygons:
            p.use_smooth = True
        mats = {}
        dots = []
        for j, (p, cl) in enumerate(zip(c["points"], c["colors"])):
            if cl not in mats:
                mats[cl] = glow_mat(f"Dot{i}{cl}", HEX.get(cl, cl), 1.6)
            if not proto.materials:
                proto.materials.append(mats[cl])
            o = link(bpy.data.objects.new(f"Dot{i}_{j}", proto))
            o.material_slots[0].link = "OBJECT"
            o.material_slots[0].material = mats[cl]
            o.parent = root
            o.location = p
            dots.append(o)
        ex.update(dots=dots)
        return root, ex
    if k == "line":
        root = link(bpy.data.objects.new(f"Obj_{c['id']}", None))
        m = glow_mat(f"LineMat{i}", HEX.get(c["color"], c["color"]), 1.6)
        bar = prim("cylinder", "LineBar", vertices=16, radius=c["width"], depth=1.0)
        set_material(bar, m)
        bar.parent = root
        caps = []
        for s in (0, 1):
            cap = prim("uv_sphere", "LineCap", segments=16, ring_count=8, radius=c["width"] * 1.6)
            set_material(cap, m)
            cap.parent = root
            caps.append(cap)
        a, b = Vector(c["a"]), Vector(c["b"])
        ex.update(bar=bar, caps=caps, a=a, b=b)
        return root, ex
    if k == "label":
        root = text_obj(f"Lbl3d{i}", c["text"], c["size"] * 1.5, fill=new_mat(f"L3{i}", col(c["color"]), emission=True),
                        outline=0.14, font=FONT_BODY)
        return root, ex
    raise SystemExit(f"unknown visual {k!r}")


def obj_state(c, t):
    """Position, rotation (deg), scale, opacity and liquid level after the timed animations."""
    pos = list(c["pos"])
    rot = list(c["rot"])
    scl = [1.0, 1.0, 1.0]
    op = c["opacity"]
    level = (c.get("liquid") or {}).get("level", 0.0)
    for a in c["anims"]:
        if t < a["t0"]:
            continue
        k = smooth(clamp01((t - a["t0"]) / max(a["dur"], 1e-3)))
        if a["type"] == "move":
            if "to" in a:
                pos = [p + (q - p) * k for p, q in zip(pos, a["to"])]
            if "rot" in a:
                rot = [p + (q - p) * k for p, q in zip(rot, a["rot"])]
            if "scale" in a:
                scl = [p + (q - p) * k for p, q in zip(scl, a["scale"])]
        elif a["type"] == "path":
            pts = a["points"]
            u = clamp01((t - a["t0"]) / max(a["dur"], 1e-3)) * (len(pts) - 1)
            j = min(int(u), len(pts) - 2)
            f = u - j
            pos = [pts[j][d] + (pts[j + 1][d] - pts[j][d]) * f for d in range(3)]
            rot = [r + s * clamp01((t - a["t0"]) / max(a["dur"], 1e-3)) for r, s in zip(rot, a["spin"])]
        elif a["type"] == "fade":
            op = op + (a["to"] - op) * k
        elif a["type"] == "fill":
            level = level + (a["to"] - level) * k
    return pos, rot, scl, op, level


def update_obj(c, o, ex, t, cam_rot):
    t0, t1 = c["t0"], c["t1"]
    alive = t0 <= t <= t1 + 0.35
    o.hide_render = not alive
    for ch in o.children_recursive:
        ch.hide_render = not alive
    if not alive:
        for bo, b, lab in ex.get("bars", []):
            if lab is not None:
                set_scale(lab, 0)
        for lab, x in ex.get("names", []):
            set_scale(lab, 0)
        return
    out = 1 - smooth((t - t1) / 0.35) if t > t1 else 1.0
    pos, rot, scl, op, level = obj_state(c, t)
    face = Matrix.Rotation(math.radians(BASE_AZ), 3, "Z") if c.get("face") else None
    if face is not None:
        pos = list(face @ Vector(pos))
        rot = [rot[0], rot[1], rot[2] + BASE_AZ]
    p = clamp01((t - t0) / 0.6)
    grow = c.get("grow", "pop")
    g = {"pop": out_back(p, 1.8), "rise": out_cubic(p), "fade": 1.0, "none": 1.0, "draw": 1.0}.get(grow, out_back(p))
    k = c["kind"]
    o.location = _world(pos)
    o.rotation_euler = Euler([math.radians(r) for r in rot])
    if k == "shape":
        sx = sy = (g if grow == "pop" else 1.0) * out
        sz = g * out if grow in ("pop", "rise") else out
        o.scale = (max(sx * scl[0], 1e-4), max(sy * scl[1], 1e-4), max(sz * scl[2], 1e-4))
        a = op * (p if grow == "fade" else 1.0)
        for m in ex["mats"]:
            _set_alpha(m, min(a, 1.0) if c["opacity"] < 1 or a < 1 else 1.0)
        if "liquid" in ex:
            if abs(level - ex["level"]) > 1e-3:
                build_liquid(ex["liquid"].data, c["shape"], c["size"], c.get("flip"), level)
                ex["level"] = level
            ex["liquid"].hide_render = level <= 1e-3 or not alive
    elif k == "bars":
        n = len(ex["bars"])
        for j, (bo, b, lab) in enumerate(ex["bars"]):
            q = clamp01((t - t0 - j * c["dur"] / max(n, 1) * 0.8) / 0.7)
            h = out_back(q, 1.4) * out
            bo.scale = (max(out, 1e-4), max(out, 1e-4), max(h, 1e-4))
            bo.hide_render = q <= 0
            if lab is not None:
                lab.location = o.matrix_world @ Vector((b["x"], b["y"], b["h"] * h + 0.35))
                lab.rotation_euler = cam_rot.to_euler()
                set_scale(lab, appear(t, t0 + j * c["dur"] / max(n, 1) * 0.8 + 0.4, t1) * out)
        for lab, x in ex["names"]:
            lab.location = o.matrix_world @ Vector((x, -0.75, 0.05))
            lab.rotation_euler = cam_rot.to_euler()
            set_scale(lab, appear(t, t0 + 0.3, t1) * out)
        o.scale = (scl[0], scl[1], scl[2])
    elif k == "curve":
        q = clamp01((t - t0) / max(c["dur"], 1e-3)) if grow == "draw" else 1.0
        ex["curve"].bevel_factor_end = max(q, 1e-3)
        o.hide_render = q <= 0
        cum, pts = ex["cum"], ex["pts"]
        j = next((n for n, s in enumerate(cum) if s >= q), len(pts) - 1)
        ex["pen"].location = pts[j]
        ex["pen"].hide_render = not (0 < q < 1) or not alive
        o.scale = tuple(s * out for s in scl)
    elif k == "surface":
        q = out_cubic(clamp01((t - t0) / max(c["dur"], 1e-3))) if grow == "rise" else g
        o.scale = (scl[0] * out, scl[1] * out, max(q * scl[2] * out, 1e-4))
    elif k == "dots":
        n = len(ex["dots"])
        for j, d in enumerate(ex["dots"]):
            q = clamp01((t - t0 - j * c["dur"] / max(n, 1)) / 0.3)
            set_scale(d, out_back(q, 2.0) * out)
        o.scale = tuple(scl)
    elif k == "line":
        q = out_cubic(clamp01((t - t0) / max(c["dur"], 1e-3))) if grow == "draw" else 1.0
        a, b = ex["a"], ex["b"]
        if face is not None:
            a, b = face @ a, face @ b
        a, b = a + Vector((0, 0, 0)), b + Vector((0, 0, 0))
        d = b - a
        ln = max(d.length * q, 1e-3)
        u = d.normalized()
        ex["bar"].location = a + u * (ln / 2)
        ex["bar"].rotation_euler = u.to_track_quat("Z", "Y").to_euler()
        ex["bar"].scale = (out, out, ln)
        ex["caps"][0].location = a
        ex["caps"][1].location = a + u * ln
        o.location = _world((0, 0, 0))
        o.rotation_euler = Euler((0, 0, 0))
    elif k == "label":
        o.rotation_euler = cam_rot.to_euler()
        set_scale(o, appear(t, t0, t1) * scl[0])
        o.location = _world(pos) + Vector((0, 0, 0.05 * math.sin(t * 2.5)))
