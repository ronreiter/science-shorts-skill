"""Blender side of funmathics: build a kid-friendly 3D world and render a timeline.

Run by funmathics/cli.py:
  blender -b --factory-startup -P blender/render_lesson.py -- --timeline t.json --out frames/ [--times 1.5 8]

Everything is evaluated procedurally per frame from the timeline cues (no
keyframes), which keeps the Blender-version surface tiny and makes any frame
renderable on its own (used for stills and for resuming a crashed render).
"""
import argparse
import hashlib
import json
import math
import random
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

# ------------------------------------------------------------------ args

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--timeline", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--times", type=float, nargs="*")
args = ap.parse_args(argv)
TL = json.loads(Path(args.timeline).read_text())
OUT = Path(args.out)
OUT.mkdir(parents=True, exist_ok=True)
PREVIEW = TL.get("preview", False)
ROOT = Path(__file__).resolve().parent.parent

# ------------------------------------------------------------------ colours

HEX = {
    "red": "#FF4B4B", "blue": "#3D8BFF", "green": "#34C759", "orange": "#FF9F1C",
    "purple": "#A66BFF", "teal": "#14C8C8", "pink": "#FF6FB5", "yellow": "#FFD60A",
    "lime": "#A6E22E", "white": "#FFFFFF", "dark": "#1B1035", "cream": "#FFF3D6",
    "grey": "#7A7A8C",
}


TH = TL.get("theme", {})
HEX.update(TH.get("colors", {}))
PLAYFUL = TH.get("playful", True)


def srgb(hexstr, a=1.0):
    h = hexstr.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return (*lin, a)


def col(name, a=1.0):
    return srgb(HEX.get(name, name), a)


# ------------------------------------------------------------------ easing


def clamp01(x):
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def smooth(x):
    x = clamp01(x)
    return x * x * (3 - 2 * x)


def out_back(x, s=1.9):
    x = clamp01(x) - 1
    return 1 + (s + 1) * x ** 3 + s * x ** 2


def out_cubic(x):
    return 1 - (1 - clamp01(x)) ** 3


def out_bounce(x):
    x = clamp01(x)
    n, d = 7.5625, 2.75
    if x < 1 / d:
        return n * x * x
    if x < 2 / d:
        x -= 1.5 / d
        return n * x * x + 0.75
    if x < 2.5 / d:
        x -= 2.25 / d
        return n * x * x + 0.9375
    x -= 2.625 / d
    return n * x * x + 0.984375


def appear(t, t0, t1, rise=0.35, fall=0.22):
    """Scale factor for something that pops in at t0 and out at t1."""
    if t < t0 or t > t1 + fall:
        return 0.0
    a = out_back((t - t0) / rise)
    if t > t1:
        a *= 1 - smooth((t - t1) / fall)
    return max(0.0, a)


# ------------------------------------------------------------------ scene setup

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def try_set(obj, attr, value):
    try:
        setattr(obj, attr, value)
        return True
    except (AttributeError, TypeError, ValueError):
        return False


for engine in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
    if try_set(scene.render, "engine", engine):
        break
scene.render.resolution_x = TL["width"]
scene.render.resolution_y = TL["height"]
scene.render.resolution_percentage = 100
scene.render.fps = TL["fps"]
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.compression = 15
scene.view_settings.view_transform = "Standard"
try_set(scene.view_settings, "look", "None")
ee = scene.eevee
import os
try_set(ee, "taa_render_samples", int(os.environ.get("FUNMATHICS_SAMPLES", 12 if PREVIEW else 16)))
try_set(ee, "use_shadows", True)
try_set(ee, "shadow_ray_count", 2)
try_set(ee, "shadow_step_count", 6)
try_set(ee, "use_raytracing", False)
try_set(scene.render, "film_transparent", False)


def link(obj):
    scene.collection.objects.link(obj)
    return obj


def new_mat(name, color, rough=0.5, emission=False, alpha=None):
    m = bpy.data.materials.new(name)
    try_set(m, "use_nodes", True)
    nt = m.node_tree
    nt.nodes.clear()
    outp = nt.nodes.new("ShaderNodeOutputMaterial")
    if emission:
        sh = nt.nodes.new("ShaderNodeEmission")
        sh.inputs["Color"].default_value = color
        sh.inputs["Strength"].default_value = 1.0
        nt.links.new(sh.outputs[0], outp.inputs["Surface"])
    else:
        sh = nt.nodes.new("ShaderNodeBsdfPrincipled")
        sh.inputs["Base Color"].default_value = color
        sh.inputs["Roughness"].default_value = rough
        for nm in ("Specular IOR Level", "Specular"):
            if nm in sh.inputs:
                sh.inputs[nm].default_value = 0.35
        if "Emission Color" in sh.inputs:
            sh.inputs["Emission Color"].default_value = color
        if alpha is not None:
            sh.inputs["Alpha"].default_value = alpha
            try_set(m, "surface_render_method", "BLENDED") or try_set(m, "blend_method", "BLEND")
            try_set(m, "use_backface_culling", False)
            try_set(m, "show_transparent_back", True)
        nt.links.new(sh.outputs[0], outp.inputs["Surface"])
    m.diffuse_color = color
    m["shader"] = sh.name
    return m


def shader(m):
    return m.node_tree.nodes[m["shader"]]


def set_material(obj, mat):
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def rounded_box_mesh(name, sx, sy, sz, radius=0.08, segments=4):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= sx
        v.co.y *= sy
        v.co.z *= sz
    bmesh.ops.bevel(bm, geom=list(bm.edges) + list(bm.verts), offset=radius, segments=segments,
                    affect="EDGES", profile=0.5)
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(me)
    bm.free()
    try:
        me.set_sharp_from_angle(angle=math.radians(35))
    except Exception:
        pass
    return me


def prim(kind, name, **kw):
    getattr(bpy.ops.mesh, f"primitive_{kind}_add")(**kw)
    o = bpy.context.active_object
    o.name = name
    return o


# --- world: gradient sky
SKY = TH.get("sky", ["#DFF3FF", "#5DB2FF"])
world = bpy.data.worlds.new("Sky")
scene.world = world
try_set(world, "use_nodes", True)
wn = world.node_tree.nodes
wl = world.node_tree.links
wn.clear()
tc = wn.new("ShaderNodeTexCoord")
sep = wn.new("ShaderNodeSeparateXYZ")
ramp = wn.new("ShaderNodeValToRGB")
bg = wn.new("ShaderNodeBackground")
wo = wn.new("ShaderNodeOutputWorld")
ramp.color_ramp.elements[0].position = 0.0
ramp.color_ramp.elements[0].color = srgb(SKY[0])
ramp.color_ramp.elements[1].position = 0.45
ramp.color_ramp.elements[1].color = srgb(SKY[1])
wl.new(tc.outputs["Generated"], sep.inputs[0])
wl.new(sep.outputs["Z"], ramp.inputs["Fac"])
wl.new(ramp.outputs["Color"], bg.inputs["Color"])
bg.inputs["Strength"].default_value = TH.get("sky_strength", 0.9)
wl.new(bg.outputs[0], wo.inputs["Surface"])

if TH.get("world") == "space":
    def wnode(kind, **inputs):
        n = wn.new(kind)
        for k, v in inputs.items():
            n.inputs[k].default_value = v
        return n

    def mix_add(a, b, fac=1.0):
        m = wn.new("ShaderNodeMix")
        m.data_type = "RGBA"
        m.blend_type = "ADD"
        m.inputs["Factor"].default_value = fac
        wl.new(a, m.inputs["A"])
        wl.new(b, m.inputs["B"])
        return m.outputs["Result"]

    d = tc.outputs["Generated"]   # world: view direction
    # milky-way band: brightest where the direction is close to a tilted great circle
    dot = wn.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = (0.62, 0.33, 0.71)
    wl.new(d, dot.inputs[0])
    ab = wnode("ShaderNodeMath")
    ab.operation = "ABSOLUTE"
    wl.new(dot.outputs["Value"], ab.inputs[0])
    band = wn.new("ShaderNodeMapRange")
    band.inputs["From Min"].default_value = 0.0
    band.inputs["From Max"].default_value = 0.55
    band.inputs["To Min"].default_value = 1.0
    band.inputs["To Max"].default_value = 0.0
    wl.new(ab.outputs[0], band.inputs["Value"])
    # nebula clouds: two noise layers, coloured purple -> magenta -> teal
    nz = wnode("ShaderNodeTexNoise", Scale=1.6, Detail=10.0, Roughness=0.62)
    nz2 = wnode("ShaderNodeTexNoise", Scale=4.5, Detail=8.0, Roughness=0.55)
    wl.new(d, nz.inputs["Vector"])
    wl.new(d, nz2.inputs["Vector"])
    nr = wn.new("ShaderNodeValToRGB")
    els = nr.color_ramp.elements
    els[0].position, els[0].color = 0.42, (0, 0, 0, 1)
    NEB = TH.get("nebula", ["#4B1C8F", "#C2368F", "#25C8FF"])
    els[1].position, els[1].color = 0.78, srgb(NEB[2])
    e = els.new(0.55); e.color = srgb(NEB[0])
    e = els.new(0.66); e.color = srgb(NEB[1])
    wl.new(nz.outputs["Fac"], nr.inputs["Fac"])
    mul = wnode("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    wl.new(band.outputs["Result"], mul.inputs[0])
    wl.new(nz2.outputs["Fac"], mul.inputs[1])
    neb = wn.new("ShaderNodeMix")
    neb.data_type = "RGBA"
    neb.blend_type = "MULTIPLY"
    neb.inputs["B"].default_value = (0, 0, 0, 1)
    wl.new(nr.outputs["Color"], neb.inputs["A"])
    # scale nebula by band*noise so it forms wispy clouds along the band
    scale = wn.new("ShaderNodeVectorMath")
    scale.operation = "SCALE"
    wl.new(nr.outputs["Color"], scale.inputs[0])
    m2 = wnode("ShaderNodeMath")
    m2.operation = "MULTIPLY"
    m2.inputs[1].default_value = TH.get("nebula_strength", 3.2)
    wl.new(mul.outputs[0], m2.inputs[0])
    wl.new(m2.outputs[0], scale.inputs["Scale"])
    # pinprick stars: voronoi cells with a tiny bright core, denser in the band
    vor = wnode("ShaderNodeTexVoronoi", Scale=260.0)
    wl.new(d, vor.inputs["Vector"])
    sr = wn.new("ShaderNodeValToRGB")
    sr.color_ramp.elements[0].position, sr.color_ramp.elements[0].color = 0.0, (6, 6, 6, 1)
    sr.color_ramp.elements[1].position, sr.color_ramp.elements[1].color = 0.07, (0, 0, 0, 1)
    wl.new(vor.outputs["Distance"], sr.inputs["Fac"])
    sky_col = mix_add(ramp.outputs["Color"], scale.outputs["Vector"])
    sky_col = mix_add(sky_col, sr.outputs["Color"])
    wl.new(sky_col, bg.inputs["Color"])

# --- sun (or moon light)
SUN = TH.get("sun", {})
sun_data = bpy.data.lights.new("Sun", "SUN")
sun_data.energy = SUN.get("energy", 3.2)
sun_data.color = tuple(SUN.get("color", (1.0, 0.96, 0.9)))
sun_data.angle = math.radians(SUN.get("angle", 6))
sun = link(bpy.data.objects.new("Sun", sun_data))
sun.rotation_euler = Euler((math.radians(48), 0, math.radians(25)))

rng = random.Random(42)
WORLD = TH.get("world", "meadow")
floaters = []   # (obj, base, amp, speed, phase, twinkle) animated in update()
spinners = []   # (obj, radians per second)
meteors = []    # (obj, start, velocity, t_start, duration)
clouds = []

# --- ground
GROUND = TH.get("ground", ["#58B83C", "#86DB5E"])
ground = prim("circle", "Ground", vertices=96, radius=80, fill_type="NGON")
gmat = new_mat("Ground", srgb(GROUND[0]), rough=0.95)
nt = gmat.node_tree
noise = nt.nodes.new("ShaderNodeTexNoise")
noise.inputs["Scale"].default_value = 0.35 if WORLD != "space" else 1.4
gr = nt.nodes.new("ShaderNodeValToRGB")
gr.color_ramp.elements[0].color = srgb(GROUND[0])
gr.color_ramp.elements[1].color = srgb(GROUND[1])
nt.links.new(noise.outputs["Fac"], gr.inputs["Fac"])
nt.links.new(gr.outputs["Color"], shader(gmat).inputs["Base Color"])
set_material(ground, gmat)

# --- stage the cube stands on
stage = prim("cylinder", "Stage", vertices=64, radius=3.4, depth=0.16, location=(0, 0, 0.08))
set_material(stage, new_mat("Stage", srgb(TH.get("stage", "#F6C67E")), rough=0.6))
bpy.ops.object.shade_smooth()
STAGE_TOP = 0.16
if TH.get("stage_glow"):
    ring = prim("torus", "StageGlow", major_radius=3.42, minor_radius=0.05, major_segments=96,
                location=(0, 0, STAGE_TOP))
    set_material(ring, new_mat("StageGlow", srgb(TH["stage_glow"]), emission=True))


def glow_mat(name, hexcol, strength=1.0):
    m = new_mat(name, srgb(hexcol), emission=True)
    shader(m).inputs["Strength"].default_value = strength
    return m


def view_dir_point(dist, az_off_deg, z):
    """A point roughly in the background of the camera's view."""
    a = math.radians(BASE_VIEW_AZ + az_off_deg)
    return Vector((-math.sin(a) * dist, math.cos(a) * dist, z))


BASE_VIEW_AZ = 28.0  # matches the camera's base azimuth


def hills(colors, n=9):
    for i in range(n):
        a = math.radians(-120 + i * 32 + rng.uniform(-8, 8))
        r = rng.uniform(38, 55)
        h = prim("uv_sphere", f"Hill{i}", segments=24, ring_count=12, radius=1,
                 location=(r * math.sin(a), r * math.cos(a), -2))
        h.scale = (rng.uniform(10, 16), rng.uniform(8, 12), rng.uniform(5, 9))
        set_material(h, new_mat(f"Hill{i}", srgb(colors[i % len(colors)]), rough=0.95))
        bpy.ops.object.shade_smooth()


def scatter(fn, count, rmin=7, rmax=30):
    """Place props around the stage but out of the camera's side so nothing blocks the view."""
    placed = 0
    while placed < count:
        a = rng.uniform(-180, 180)
        r = rng.uniform(rmin, rmax)
        if -30 < a < 100 and r < 20:
            continue
        fn(r * math.sin(math.radians(a)), r * math.cos(math.radians(a)), rng.uniform(0.9, 1.6))
        placed += 1


def stars(n, size=(0.25, 0.6), color="#FFFFFF", elev=(0.5, 14), dist=140):
    m = glow_mat("Star", color, 1.0)
    proto = prim("ico_sphere", "StarProto", subdivisions=1, radius=1)
    set_material(proto, m)
    for i in range(n):
        a = math.radians(BASE_VIEW_AZ + rng.uniform(-70, 70))
        e = math.radians(rng.uniform(*elev))
        o = proto.copy()
        link(o)
        o.location = (-math.sin(a) * math.cos(e) * dist, math.cos(a) * math.cos(e) * dist, math.sin(e) * dist)
        sc = rng.uniform(*size)
        o.scale = (sc, sc, sc)
        floaters.append((o, o.location.copy(), 0.0, 0.0, rng.uniform(0, 6.28), sc))
    bpy.data.objects.remove(proto)


def particles(n, colors, rmin=2.5, rmax=12, zmin=0.4, zmax=5.5, size=0.06, strength=1.0):
    mats = [glow_mat(f"P{c}", c, strength) for c in colors]
    proto = prim("ico_sphere", "PProto", subdivisions=2, radius=1)
    for i in range(n):
        a = rng.uniform(0, 2 * math.pi)
        r = rng.uniform(rmin, rmax)
        o = proto.copy()
        o.data = proto.data.copy()
        link(o)
        set_material(o, rng.choice(mats))
        o.location = (r * math.cos(a), r * math.sin(a), rng.uniform(zmin, zmax))
        sc = size * rng.uniform(0.6, 1.4)
        o.scale = (sc, sc, sc)
        floaters.append((o, o.location.copy(), rng.uniform(0.15, 0.4), rng.uniform(0.5, 1.2),
                         rng.uniform(0, 6.28), sc))
    bpy.data.objects.remove(proto)


def moon(dist, az_off, z, radius, color, strength=1.0):
    m = prim("uv_sphere", "Moon", segments=48, ring_count=24, radius=radius,
             location=view_dir_point(dist, az_off, z))
    set_material(m, glow_mat("Moon", color, strength))
    bpy.ops.object.shade_smooth()
    return m


def make_trees(leaf_cols, trunk_col, count=26):
    trunk_mat = new_mat("Trunk", srgb(trunk_col), rough=0.9)
    leaf_mats = [new_mat(f"Leaf{i}", srgb(c), rough=0.8) for i, c in enumerate(leaf_cols)]

    def tree(x, y, s):
        t = prim("cylinder", "Trunk", vertices=8, radius=0.18 * s, depth=1.4 * s, location=(x, y, 0.7 * s))
        set_material(t, trunk_mat)
        for k in range(rng.randint(2, 3)):
            f = prim("ico_sphere", "Leaves", subdivisions=1, radius=(0.9 - 0.18 * k) * s,
                     location=(x + rng.uniform(-0.2, 0.2) * s, y + rng.uniform(-0.2, 0.2) * s, (1.6 + 0.65 * k) * s))
            set_material(f, rng.choice(leaf_mats))

    def pine(x, y, s):
        t = prim("cylinder", "Trunk", vertices=6, radius=0.14 * s, depth=0.8 * s, location=(x, y, 0.4 * s))
        set_material(t, trunk_mat)
        for k in range(3):
            c = prim("cone", "Pine", vertices=8, radius1=(0.9 - 0.22 * k) * s, depth=1.1 * s,
                     location=(x, y, (1.1 + 0.55 * k) * s))
            set_material(c, leaf_mats[-1])

    scatter(lambda x, y, s: (tree if rng.random() < 0.65 else pine)(x, y, s), count)


def flowers(cols, n=140, size=0.09, emission=0.0):
    mats = [new_mat(f"Flower{i}", srgb(c), rough=0.6) for i, c in enumerate(cols)]
    for m in mats:
        shader(m).inputs["Emission Strength"].default_value = emission
    proto = prim("ico_sphere", "FlowerProto", subdivisions=1, radius=size)
    for i in range(n):
        a = rng.uniform(0, 2 * math.pi)
        r = rng.uniform(3.8, 18)
        o = proto.copy()
        o.data = proto.data.copy()
        o.location = (r * math.cos(a), r * math.sin(a), size * 0.8)
        set_material(o, rng.choice(mats))
        link(o)
    bpy.data.objects.remove(proto)


def make_clouds(color="#FFFFFF", n=7):
    cloud_mat = new_mat("Cloud", srgb(color), rough=1.0)
    shader(cloud_mat).inputs["Emission Strength"].default_value = 0.35
    for i in range(n):
        a = math.radians(rng.uniform(-60, 140))
        r = rng.uniform(25, 45)
        root = link(bpy.data.objects.new(f"Cloud{i}", None))
        root.location = (r * math.sin(a), r * math.cos(a), rng.uniform(13, 22))
        for k in range(5):
            sp = prim("uv_sphere", "Puff", segments=16, ring_count=8, radius=rng.uniform(1.4, 2.4),
                      location=(k * 1.6 - 3.2, rng.uniform(-0.6, 0.6), rng.uniform(-0.4, 0.6) - abs(k - 2) * 0.3))
            set_material(sp, cloud_mat)
            bpy.ops.object.shade_smooth()
            sp.parent = root
        root.scale = (1.0, 0.8, 0.6)
        clouds.append((root, root.location.copy(), rng.uniform(0.15, 0.35)))


def crystal(x, y, s, mats):
    for k in range(rng.randint(2, 4)):
        h = rng.uniform(1.0, 2.6) * s
        r = rng.uniform(0.18, 0.35) * s
        tilt = (rng.uniform(-0.35, 0.35), rng.uniform(-0.35, 0.35), rng.uniform(0, 6.28))
        c = prim("cone", "Crystal", vertices=6, radius1=r, radius2=0, depth=h,
                 location=(x + rng.uniform(-0.4, 0.4) * s, y + rng.uniform(-0.4, 0.4) * s, h / 2), rotation=tilt)
        set_material(c, rng.choice(mats))
        b = prim("cone", "CrystalBase", vertices=6, radius1=r, radius2=0, depth=h * 0.25,
                 location=c.location, rotation=(tilt[0] + math.pi, tilt[1], tilt[2]))
        set_material(b, c.data.materials[0])


if WORLD == "meadow":
    hills(TH.get("hills", ["#4FAE3A", "#5CC044", "#45A035", "#69C94F"]))
    make_trees(TH.get("leaves", ["#2FA84F", "#3DBE5A", "#27944A"]), TH.get("trunk", "#8B5A2B"))
    flowers(["#FF6FB5", "#FFD60A", "#FFFFFF", "#A66BFF", "#FF4B4B"])
    make_clouds()
elif WORLD == "night":
    hills(TH["hills"])
    make_trees(TH["leaves"], TH["trunk"])
    stars(260, size=(0.2, 0.55), color="#DCE8FF")
    moon(150, 22, 10, 6.5, "#F4F1DE", 1.0)
    particles(45, ["#FFE27A", "#FFD04D"], rmin=4, rmax=16, zmin=0.3, zmax=3.0, size=0.045, strength=1.0)  # fireflies
elif WORLD == "mystic":
    hills(TH["hills"])
    cmats = [glow_mat("CrystalA", "#7DF9FF", 0.9), glow_mat("CrystalB", "#FF7AE6", 0.9),
             glow_mat("CrystalC", "#B28CFF", 0.9)]
    scatter(lambda x, y, s: crystal(x, y, s, cmats), 22, rmin=6, rmax=28)
    for k in range(6):  # small crystals near the stage
        a = math.radians(140 + k * 35)
        crystal(4.3 * math.cos(a), 4.3 * math.sin(a), 0.45, cmats)
    stars(140, size=(0.15, 0.4), color="#FFE9FF", elev=(3, 14))
    moon(160, -18, 12, 9, "#FFD9F2", 1.0)
    particles(90, ["#7DF9FF", "#FFE27A", "#FF9EF0"], rmin=2.5, rmax=12, zmin=0.4, zmax=6, size=0.05)
    flowers(["#7DF9FF", "#FF7AE6", "#B28CFF"], n=90, size=0.07, emission=0.8)
elif WORLD == "space":
    _ss = ROOT / "blender" / "space_scenes.py"
    exec(compile(_ss.read_text(), str(_ss), "exec"))
elif WORLD == "candy":
    hills(TH["hills"])
    stick = new_mat("Stick", srgb("#FFFFFF"), rough=0.5)
    pops = [new_mat(f"Pop{i}", srgb(c), rough=0.25) for i, c in
            enumerate(["#FF5C8A", "#5EB8FF", "#FFB347", "#C08CFF", "#6FE08A"])]

    def lollipop(x, y, s):
        h = 2.4 * s
        st = prim("cylinder", "Stick", vertices=10, radius=0.07 * s, depth=h, location=(x, y, h / 2))
        set_material(st, stick)
        head = prim("cylinder", "Pop", vertices=32, radius=0.8 * s, depth=0.28 * s, location=(x, y, h + 0.6 * s),
                    rotation=(math.pi / 2, 0, rng.uniform(0, 6.28)))
        set_material(head, rng.choice(pops))
        bpy.ops.object.shade_smooth()
        sw = prim("torus", "Swirl", major_radius=0.5 * s, minor_radius=0.06 * s, location=head.location,
                  rotation=head.rotation_euler)
        set_material(sw, stick)

    def gumdrop(x, y, s):
        g = prim("cone", "Gumdrop", vertices=24, radius1=0.6 * s, radius2=0.3 * s, depth=0.7 * s,
                 location=(x, y, 0.35 * s))
        set_material(g, rng.choice(pops))
        bpy.ops.object.shade_smooth()
        top = prim("uv_sphere", "GumTop", segments=24, ring_count=12, radius=0.3 * s, location=(x, y, 0.7 * s))
        set_material(top, g.data.materials[0])
        bpy.ops.object.shade_smooth()

    scatter(lambda x, y, s: (lollipop if rng.random() < 0.55 else gumdrop)(x, y, s), 30)
    flowers(["#FFFFFF", "#FF5C8A", "#5EB8FF", "#FFE29A"], n=160, size=0.08)  # sprinkles
    make_clouds("#FFFFFF")

_post = ROOT / "blender" / "post.py"
exec(compile(_post.read_text(), str(_post), "exec"))   # bloom, vignette, rim light, ground relief (space)

# ------------------------------------------------------------------ camera + HUD

cam_data = bpy.data.cameras.new("Cam")
cam_data.lens = 28
cam_data.sensor_fit = "VERTICAL"
cam_data.sensor_height = 24
cam_data.clip_start = 0.05
cam_data.clip_end = 400
cam = link(bpy.data.objects.new("Cam", cam_data))
scene.camera = cam

HUD_D = 2.0
HUD_H = HUD_D * (cam_data.sensor_height / 2) / cam_data.lens   # half screen height in metres
hud = link(bpy.data.objects.new("HUD", None))
hud.parent = cam
hud.location = (0, 0, -HUD_D)
hud.scale = (HUD_H, HUD_H, HUD_H)   # children use screen units: y in [-1, 1], x in [-0.5625, 0.5625]
ASPECT = TL["width"] / TL["height"]

def _font_path(p):
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


FONT = None
for cand in [*([_font_path(TH["font"])] if TH.get("font") else []),
             *sorted((ROOT / "assets" / "fonts").glob("*.[ot]tf")),
             Path("/System/Library/Fonts/Supplemental/Arial Rounded Bold.ttf"),
             Path("/Library/Fonts/Arial Rounded Bold.ttf")]:
    if cand.exists():
        FONT = bpy.data.fonts.load(str(cand))
        break
FONT_BODY = FONT   # captions, equations, small print; headlines use FONT
if TH.get("font_body") and _font_path(TH["font_body"]).exists():
    FONT_BODY = bpy.data.fonts.load(str(_font_path(TH["font_body"])))
TRACKING = TH.get("tracking", 1.0)   # letter spacing for headlines

TXT = TH.get("text", {})
TEXT_WHITE = new_mat("TextWhite", srgb(TXT.get("fill", "#FFFFFF")), emission=True)
TEXT_YELLOW = new_mat("TextYellow", srgb(TXT.get("accent", HEX["yellow"])), emission=True)
TEXT_DARK = new_mat("TextDark", srgb(TXT.get("outline", HEX["dark"])), emission=True)
OUTLINE = TH.get("outline", 0.13)


def wrap(text, width):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for w in para.split():
            if cur and len(cur.replace("*", "")) + 1 + len(w.replace("*", "")) > width:
                lines.append(cur)
                cur = w
            else:
                cur = f"{cur} {w}".strip()
        lines.append(cur)
    return "\n".join(lines)


def parse_highlight(text):
    """'*VOLUME* of' -> ('VOLUME of', {0..5})"""
    out, hi, on = [], set(), False
    for ch in text:
        if ch == "*":
            on = not on
            continue
        if on:
            hi.add(len(out))
        out.append(ch)
    return "".join(out), hi


PANEL = TH.get("text_panel")   # {"color": "#..", "alpha": 0.5, "pad": 0.35, "radius": 0.3}
_panel_mat = None


def panel_material():
    global _panel_mat
    if _panel_mat is None:
        m = bpy.data.materials.new("TextPanel")
        try_set(m, "use_nodes", True)
        nt = m.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Color"].default_value = srgb(PANEL.get("color", "#070A18"))
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.inputs["Fac"].default_value = PANEL.get("alpha", 0.55)
        nt.links.new(tr.outputs[0], mix.inputs[1])
        nt.links.new(em.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
        try_set(m, "surface_render_method", "BLENDED") or try_set(m, "blend_method", "BLEND")
        _panel_mat = m
    return _panel_mat


def rounded_rect(name, w, h, r, seg=8):
    r = min(r, w / 2, h / 2)
    pts = []
    for cx, cy, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90),
                       (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for k in range(seg + 1):
            a = math.radians(a0 + 90 * k / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a), 0.0))
    me = bpy.data.meshes.new(name)
    me.from_pydata(pts, [], [list(range(len(pts)))])
    return me


def text_obj(name, raw, size, fill=TEXT_WHITE, accent=TEXT_YELLOW, outline=None, parent=None,
             max_w=None, extrude=0.0, font=None, tracking=1.0, panel=False):
    """Big readable text: coloured fill + dark outline copy behind. Returns a root empty."""
    outline = OUTLINE if outline is None else outline
    body, hi = parse_highlight(raw)
    root = link(bpy.data.objects.new(name, None))
    root.parent = parent
    objs = []
    for layer in ("outline", "fill"):
        cu = bpy.data.curves.new(f"{name}_{layer}", "FONT")
        cu.body = body
        if font or FONT:
            cu.font = font or FONT
        cu.size = size
        cu.space_character = tracking
        cu.align_x = "CENTER"
        cu.align_y = "CENTER"
        cu.space_line = 0.92
        cu.extrude = extrude
        o = link(bpy.data.objects.new(f"{name}_{layer}", cu))
        o.parent = root
        if layer == "outline":
            cu.offset = size * outline * 0.5
            cu.materials.append(TEXT_DARK)
            o.location = (0.0, -size * 0.035, -0.002 - extrude)
        else:
            cu.materials.append(fill)
            cu.materials.append(accent)
            for i in hi:
                if i < len(cu.body_format):
                    cu.body_format[i].material_index = 1
        objs.append(o)
    if max_w or (panel and PANEL):
        bpy.context.view_layer.update()
        w = max(o.dimensions.x for o in objs)
        h = max(o.dimensions.y for o in objs)
        if max_w and w > max_w:
            root["fit"] = max_w / w
        if panel and PANEL:
            fill_o = objs[-1]
            xs = [v[0] for v in fill_o.bound_box]
            ys = [v[1] for v in fill_o.bound_box]
            w, h = max(xs) - min(xs), max(ys) - min(ys)
            cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
            pad = size * PANEL.get("pad", 0.35)
            pl = link(bpy.data.objects.new(f"{name}_panel", rounded_rect(f"{name}_panel", w + 2.4 * pad,
                                                                         h + 2.6 * pad, size * PANEL.get("radius", 0.3))))
            pl.data.materials.append(panel_material())
            pl.parent = root
            pl.location = (cx, cy - size * 0.02, -0.006)
    return root


# HUD styles: (size, wrap chars, y position, max width) in screen units
HALF_W = ASPECT
STYLES = {
    "question": (0.150, 14, 0.58, HALF_W * 1.75),
    "caption": (0.135, 15, 0.50, HALF_W * 1.7),
    "big": (0.42, 6, 0.24, HALF_W * 1.4),
    "equation": (0.15, 18, 0.74, HALF_W * 1.75),
    "small": (0.08, 24, -0.55, HALF_W * 1.6),
}

# ------------------------------------------------------------------ build cues

cues = TL["cues"]
GRID = TL["grid"]
gx, gy, gz = GRID
HX, HY = gx / 2, gy / 2

block_mesh = rounded_box_mesh("Block", 0.93, 0.93, 0.93, radius=0.1, segments=4)
block_mats = {}


def block_mat(name):
    if name not in block_mats:
        block_mats[name] = new_mat(f"Block_{name}", col(name), rough=0.32)
        shader(block_mats[name]).inputs["Emission Strength"].default_value = TH.get("block_emission", 0.0)
    return block_mats[name]


def cell_pos(cell):
    x, y, z = cell
    return Vector((x - (gx - 1) / 2, y - (gy - 1) / 2, STAGE_TOP + z + 0.5))


_objs = ROOT / "blender" / "objects.py"
exec(compile(_objs.read_text(), str(_objs), "exec"))   # free-form visuals: build_obj / update_obj

items = []  # (cue, object, extra)
for i, c in enumerate(cues):
    kind = c["type"]
    if kind == "obj":
        o, ex = build_obj(i, c)
        items.append((c, o, ex))
    elif kind == "block":
        if not block_mesh.materials:
            block_mesh.materials.append(block_mat(c["color"]))
        o = link(bpy.data.objects.new(f"Block{c['id']}", block_mesh))
        o.material_slots[0].link = "OBJECT"
        o.material_slots[0].material = block_mat(c["color"])
        items.append((c, o, {"base": cell_pos(c["cell"])}))
    elif kind == "box":
        sx, sy, sz = c["size"]
        me = rounded_box_mesh("Box", sx + 0.12, sy + 0.12, sz + 0.12, radius=0.12, segments=4)
        mat = new_mat(f"Box{i}", col(c.get("color", "orange")), rough=0.3, alpha=1.0)
        o = link(bpy.data.objects.new("Box", me))
        set_material(o, mat)
        # wire frame that appears once the box turns see-through
        frame = link(bpy.data.objects.new("Frame", None))
        fmat = new_mat("Frame", col("white"), rough=0.4)
        shader(fmat).inputs["Emission Strength"].default_value = 0.4
        hx, hy, hz = (sx + 0.14) / 2, (sy + 0.14) / 2, (sz + 0.14) / 2
        for a in (-1, 1):
            for b in (-1, 1):
                for axis in range(3):
                    loc = [0, 0, 0]
                    rot = [0, 0, 0]
                    ln = [sx, sy, sz][axis] + 0.14
                    others = [k for k in range(3) if k != axis]
                    loc[others[0]] = a * [hx, hy, hz][others[0]]
                    loc[others[1]] = b * [hx, hy, hz][others[1]]
                    if axis == 0:
                        rot = [0, math.pi / 2, 0]
                    elif axis == 1:
                        rot = [math.pi / 2, 0, 0]
                    e = prim("cylinder", "FrameEdge", vertices=10, radius=0.035, depth=ln,
                             location=loc, rotation=rot)
                    set_material(e, fmat)
                    e.parent = frame
        items.append((c, o, {"mat": mat, "frame": frame, "h": sz}))
    elif kind == "edge":
        axis = c["axis"]
        mat = new_mat(f"Edge{i}", col(c["color"]), rough=0.4)
        shader(mat).inputs["Emission Strength"].default_value = 0.5
        length = {"x": gx, "y": gy, "z": gz}[axis]
        root = link(bpy.data.objects.new(f"Edge{i}", None))
        bar = prim("cylinder", "Bar", vertices=16, radius=0.07, depth=1.0)
        set_material(bar, mat)
        bar.parent = root
        caps = []
        for s in (-1, 1):
            cap = prim("uv_sphere", "Cap", segments=16, ring_count=8, radius=0.14)
            set_material(cap, mat)
            bpy.ops.object.shade_smooth()
            cap.parent = root
            caps.append((cap, s))
        label = text_obj(f"Label{i}", c["label"], 0.85, fill=new_mat(f"Lbl{i}", col(c["color"]), emission=True),
                         outline=0.16)
        # placement: x along the front bottom edge, y along the right bottom edge,
        # z up the front-left corner
        off = 0.45
        if axis == "x":
            start, direction = Vector((-HX, -HY - off, STAGE_TOP + 0.08)), Vector((1, 0, 0))
            lab = Vector((0, -HY - off - 0.55, STAGE_TOP + 0.75))
        elif axis == "y":
            start, direction = Vector((HX + off, -HY, STAGE_TOP + 0.08)), Vector((0, 1, 0))
            lab = Vector((HX + off + 0.35, 0.2, STAGE_TOP + 0.95))
        else:
            start, direction = Vector((-HX - off * 0.8, -HY, STAGE_TOP)), Vector((0, 0, 1))
            lab = Vector((-HX - off - 0.5, -HY - 0.3, STAGE_TOP + gz / 2 + 0.3))
        items.append((c, root, {"bar": bar, "caps": caps, "label": label, "start": start,
                                "dir": direction, "len": length, "lab": lab}))
    elif kind == "hud":
        size, wr, y, mw = STYLES.get(c["style"], STYLES["caption"])
        headline = c["style"] in ("question", "big")
        o = text_obj(f"Hud{i}", wrap(c["text"], wr), size, parent=hud, max_w=mw,
                     font=FONT if headline else FONT_BODY, tracking=TRACKING if headline else 1.0,
                     panel=c["style"] != "big")
        o.location = (0, y, 0.02 * i / len(cues))
        items.append((c, o, {"y": y}))
    elif kind == "confetti":
        rr = random.Random(c.get("seed", 0))
        pieces = []
        cols = ["red", "blue", "green", "yellow", "pink", "purple", "orange", "teal"]
        cmats = [new_mat(f"Conf{k}", col(k), emission=True) for k in cols]
        for k in range(110 if not PREVIEW else 60):
            p = prim("plane", "Confetti", size=1)
            p.parent = hud
            set_material(p, rr.choice(cmats))
            pieces.append((p, {
                "x": rr.uniform(-0.6, 0.6), "y": rr.uniform(1.05, 1.6), "vx": rr.uniform(-0.15, 0.15),
                "vy": rr.uniform(-0.9, -0.45), "spin": rr.uniform(4, 10), "ph": rr.uniform(0, 6.28),
                "w": rr.uniform(0.025, 0.04), "h": rr.uniform(0.012, 0.022), "delay": rr.uniform(0, 0.5)}))
        items.append((c, None, {"pieces": pieces}))
    elif kind == "follow":
        root = link(bpy.data.objects.new("Follow", None))
        root.parent = hud
        title = text_obj("FollowTitle", c.get("text", "FOLLOW ME!"), 0.17, fill=TEXT_YELLOW, parent=root,
                         max_w=HALF_W * (1.5 if PANEL else 1.8), tracking=TRACKING)
        title.location = (0, 0.63, 0.01)
        sub = text_obj("FollowSub", c.get("sub", "for more fun math!"), 0.085, parent=root, max_w=HALF_W * 1.8,
                       font=FONT_BODY, panel=True)
        sub.location = (0, 0.48, 0.01)
        btn_red = new_mat("BtnRed", col(TH.get("button", "#FF2D55")), emission=True)
        btn_green = new_mat("BtnFlash", col(TH.get("button_flash", "#FF7A96")), emission=True)  # tap flash
        BW, BH = 0.6, 0.165
        btn = link(bpy.data.objects.new("Button", rounded_rect("Btn", BW, BH, BH / 2, seg=16)))
        btn.data.materials.append(btn_red)
        btn.parent = root
        btn.location = (0, 0.05, 0)
        btn_shadow = link(bpy.data.objects.new("BtnShadow", rounded_rect("BtnS", BW + 0.02, BH + 0.02,
                                                                          (BH + 0.02) / 2, seg=16)))
        btn_shadow.data.materials.append(TEXT_DARK)
        btn_shadow.parent = root
        btn_shadow.location = (0, 0.038, -0.004)
        lbl1 = text_obj("BtnLabel1", "FOLLOW", 0.082, parent=root, outline=0.0, font=FONT, tracking=1.08)
        bpy.context.view_layer.update()
        f_o = [ch for ch in lbl1.children if ch.name.endswith("_fill")][0]
        ys = [v[1] for v in f_o.bound_box]
        lbl1.location = (0, 0.05 - (max(ys) + min(ys)) / 2, 0.006)   # optically centred in the pill
        lbl2 = None
        # arrow pointing at the button: one clean polygon (pivot at the tip) + outline
        arrow = link(bpy.data.objects.new("Arrow", None))
        arrow.parent = root
        hw, hl, sw, sl, d = 0.075, 0.085, 0.027, 0.11, 0.016
        fill_pts = [(0, 0), (hw, hl), (sw, hl), (sw, hl + sl), (-sw, hl + sl), (-sw, hl), (-hw, hl)]
        out_pts = [(0, -d * 1.9), (hw + d * 1.9, hl + d * 0.7), (sw + d, hl + d * 0.7), (sw + d, hl + sl + d),
                   (-sw - d, hl + sl + d), (-sw - d, hl + d * 0.7), (-hw - d * 1.9, hl + d * 0.7)]
        for nm, pts, mat, z in (("ArrowOutline", out_pts, TEXT_DARK, -0.003), ("ArrowFill", fill_pts, TEXT_WHITE, 0.0)):
            me = bpy.data.meshes.new(nm)
            me.from_pydata([(x, y, 0) for x, y in pts], [], [list(range(len(pts)))])
            o = link(bpy.data.objects.new(nm, me))
            o.data.materials.append(mat)
            o.parent = arrow
            o.location = (0, 0, z)
        # tap ripple rings
        ripples = []
        seg = 48
        for k in range(2):
            verts = [(math.cos(2 * math.pi * q / seg) * r, math.sin(2 * math.pi * q / seg) * r, 0)
                     for r in (1.0, 0.8) for q in range(seg)]
            faces = [[q, (q + 1) % seg, seg + (q + 1) % seg, seg + q] for q in range(seg)]
            me = bpy.data.meshes.new("Ripple")
            me.from_pydata(verts, [], faces)
            rp = link(bpy.data.objects.new("Ripple", me))
            rp.data.materials.append(TEXT_WHITE)
            rp.parent = root
            ripples.append(rp)
        items.append((c, root, {"title": title, "sub": sub, "btn": btn, "btn_red": btn_red,
                                "btn_green": btn_green, "lbl1": lbl1, "lbl2": lbl2, "arrow": arrow,
                                "ripples": ripples}))

flashes = [c for c in cues if c["type"] == "flash"]
follow_cue = next((c for c in cues if c["type"] == "follow"), None)

# ------------------------------------------------------------------ camera choreography

PRESETS = {  # radius, elevation(deg), target z, sway amplitude(deg), azimuth offset(deg)
    "far": (26, 14, 4.5, 4, -50),
    "front": (13.5, 15, 3.1, 8, 0),
    "swoop": (13.5, 15, 3.1, 8, 0),
    "wide": (14, 17, 3.2, 10, 0),
    "close": (12, 19, 2.9, 8, 4),
    "high": (14, 28, 2.9, 8, -4),
    "top": (12, 60, 2.0, 6, 0),
    "orbit": (14.5, 20, 3.2, 24, 0),
}
cam_cues = sorted([c for c in cues if c["type"] == "camera"], key=lambda c: c["t0"])
BASE_AZ = 28.0


def cam_state(t):
    state = list(PRESETS["far"] if cam_cues and cam_cues[0]["preset"] == "swoop" else PRESETS["wide"])
    for c in cam_cues:
        if t < c["t0"]:
            break
        dur = 2.4 if c["preset"] == "swoop" else c.get("dur", 1.4)
        k = smooth((t - c["t0"]) / dur)
        tgt = PRESETS.get(c["preset"], PRESETS["wide"])
        state = [a + (b - a) * k for a, b in zip(state, tgt)]
    return state


CAM = TH.get("camera", {})
SIZE = max(0.78, max(GRID[0], GRID[1], GRID[2] * 0.9) / 3.0)  # pull back for big grids, closer for small
if TL.get("frame"):
    # free-form scenes: fit the action (w wide, h tall) into the narrow 9:16 view below the captions
    _fw, _fh = TL["frame"]
    SIZE = max(0.55, _fw / 6.0, _fh / 5.0)


def update_camera(t):
    r, elev, tz, sway, azo = cam_state(t)
    r *= SIZE
    tz = tz * (0.6 + 0.4 * SIZE) + (GRID[2] - 3) * 0.3
    lift = CAM.get("lift", 0.0)
    if TL.get("frame"):   # aim at the middle of the action, not above it
        tz = TL["frame"][1] * 0.55 + 0.4
        lift *= 0.35
    az = math.radians(BASE_AZ + azo + sway * math.sin(2 * math.pi * t / 12.0))
    e = math.radians(elev * CAM.get("elev_scale", 1.0))
    target = Vector((0, 0, tz + lift))
    pos = target + Vector((r * math.cos(e) * math.sin(az), -r * math.cos(e) * math.cos(az), r * math.sin(e)))
    rot = (target - pos).to_track_quat("-Z", "Y")
    cam.matrix_world = Matrix.Translation(pos) @ rot.to_matrix().to_4x4()
    return rot


# ------------------------------------------------------------------ per-frame update


def set_scale(o, s):
    s = max(s, 1e-4)
    o.scale = (s, s, s)
    o.hide_render = s <= 1e-4
    for ch in o.children_recursive:  # text roots are empties: hide their curves too
        ch.hide_render = s <= 1e-4


def update(t):
    cam_rot = update_camera(t)
    for root, base, speed in clouds:
        root.location = base + Vector((speed * t, 0, 0))
    for o, base, amp, spd, ph, tw in floaters:
        if amp:
            o.location = base + Vector((0.3 * amp * math.sin(t * spd * 0.7 + ph),
                                        0.3 * amp * math.cos(t * spd * 0.6 + ph), amp * math.sin(t * spd + ph)))
        if tw:  # twinkle
            k = tw * (0.75 + 0.25 * math.sin(t * 3.1 + ph * 3))
            o.scale = (k, k, k)
    for o, rate in spinners:
        o.rotation_euler.z = rate * t
    for o, start, vel, ts, dur in meteors:
        p = (t - ts) / dur
        if 0 <= p <= 1:
            o.location = start + vel * (p * dur)
            k = math.sin(math.pi * p)
            o.scale = (k, k, 0.3 + 0.7 * k)
            o.hide_render = False
        else:
            o.hide_render = True

    follow_on = follow_cue and t >= follow_cue["t0"]
    for c, o, ex in items:
        kind = c["type"]
        if kind == "obj":
            update_obj(c, o, ex, t, cam_rot)
        elif kind == "block":
            p = (t - c["t0"]) / 0.4
            if p <= 0 or t > c["t1"] + 0.3:
                set_scale(o, 0)
                continue
            s = out_back(p, 2.2)
            if t > c["t1"]:
                s *= 1 - smooth((t - c["t1"]) / 0.3)
            # flash pulses (a wave across the layer)
            for f in flashes:
                if f.get("all") or f["z"] == c["cell"][2]:
                    q = (t - f["t0"] - 0.05 * (c["cell"][0] + c["cell"][1])) / 0.6
                    if 0 < q < 1:
                        s *= 1 + 0.16 * math.sin(math.pi * q)
            z = (1 - out_cubic(p)) * 1.6
            if follow_on and PLAYFUL:  # happy dance at the end
                ph = (t - follow_cue["t0"]) * 7 - 0.6 * (c["cell"][0] + c["cell"][1] + c["cell"][2])
                z += 0.22 * max(0.0, math.sin(ph))
            set_scale(o, s)
            o.location = ex["base"] + Vector((0, 0, z))
        elif kind == "box":
            p = (t - c["t0"]) / 0.7
            keys = c["keys"]
            op = keys[0][1]
            for (ta, a), (tb, b) in zip(keys, keys[1:]):
                if t >= tb:
                    op = b
                elif t > ta:
                    op = a + (b - a) * smooth((t - ta) / 0.8)
            o.hide_render = p <= 0 or t > c["t1"] + 0.3
            ex["frame"].hide_render = o.hide_render
            for ch in ex["frame"].children:
                ch.hide_render = o.hide_render or op > 0.95
            if o.hide_render:
                continue
            drop = (1 - out_bounce(p)) * 7
            squash = 1 + 0.12 * math.sin(math.pi * clamp01((p - 0.35) / 0.4)) * (1 if p < 1 else 0)
            o.location = (0, 0, STAGE_TOP + ex["h"] / 2 + 0.06 + drop)
            o.scale = (squash, squash, 1 / squash)
            ex["frame"].location = o.location
            shader(ex["mat"]).inputs["Alpha"].default_value = op
            try_set(o, "visible_shadow", op > 0.6)
        elif kind == "edge":
            p = clamp01((t - c["t0"]) / 0.55)
            vis = t >= c["t0"] and t <= c["t1"] + 0.25
            o.hide_render = not vis
            for ch in o.children_recursive:
                ch.hide_render = not vis
            if not vis:
                set_scale(ex["label"], 0)
                continue
            fade = 1 - smooth((t - c["t1"]) / 0.25) if t > c["t1"] else 1.0
            ln = max(1e-3, ex["len"] * out_cubic(p))
            d, st = ex["dir"], ex["start"]
            mid = st + d * (ln / 2)
            ex["bar"].location = mid
            ex["bar"].rotation_euler = d.to_track_quat("Z", "Y").to_euler()
            ex["bar"].scale = (fade, fade, ln)
            for cap, s in ex["caps"]:
                cap.location = st if s < 0 else st + d * ln
                set_scale(cap, fade)
            lab = ex["label"]
            lab.location = ex["lab"] + Vector((0, 0, 0.06 * math.sin(t * 3)))
            lab.rotation_euler = cam_rot.to_euler()
            set_scale(lab, appear(t, c["t0"] + 0.35, c["t1"]) * fade)
        elif kind == "hud":
            s = appear(t, c["t0"], c["t1"])
            fit = o.get("fit", 1.0)
            wob = 0.0
            if c["style"] == "big":
                wob = 0.04 * math.sin((t - c["t0"]) * 6) * math.exp(-(t - c["t0"]) * 1.5)
                o.rotation_euler = Euler((0, 0, wob))
            o.location = (0, ex["y"] + 0.008 * math.sin(t * 2.4 + ex["y"]), o.location.z)
            set_scale(o, s * fit)
        elif kind == "confetti":
            for p, d in ex["pieces"]:
                tt = t - c["t0"] - d["delay"]
                if tt < 0 or tt > 3.2:
                    set_scale(p, 0)
                    continue
                x = d["x"] + d["vx"] * tt + 0.04 * math.sin(tt * 3 + d["ph"])
                y = d["y"] + d["vy"] * tt - 0.12 * tt * tt
                p.location = (x, y, 0.05)
                p.rotation_euler = Euler((tt * d["spin"], tt * d["spin"] * 0.7, d["ph"] + tt * 2))
                p.scale = (d["w"], d["h"], 1)
                p.hide_render = False
        elif kind == "follow":
            t0 = c["t0"]
            on = t >= t0
            for ch in o.children_recursive:
                ch.hide_render = not on
            if not on:
                continue
            set_scale(ex["title"], appear(t, t0, 1e9) * ex["title"].get("fit", 1.0)
                      * (1 + 0.05 * math.sin((t - t0) * 6)))
            set_scale(ex["sub"], appear(t, t0 + 0.3, 1e9) * ex["sub"].get("fit", 1.0))
            tap = t0 + 1.55
            b = appear(t, t0 + 0.5, 1e9)
            press = 1 - 0.12 * math.sin(math.pi * clamp01((t - tap + 0.05) / 0.2))
            for part in (ex["btn"], ex["lbl1"]):
                part.scale = (max(b * press, 1e-4),) * 3
                part.hide_render = b <= 1e-4
            o.children  # noqa
            for ch in [x for x in o.children_recursive if x.name.startswith("BtnShadow")]:
                ch.scale = (max(b * press, 1e-4),) * 3
            followed = t >= tap
            ex["btn"].material_slots[0].link = "OBJECT"
            flash = tap <= t < tap + 0.3
            ex["btn"].material_slots[0].material = ex["btn_green"] if flash else ex["btn_red"]
            for ch in ex["lbl1"].children:
                ch.hide_render = b <= 1e-4
            # arrow slides in, bobs above the button, then dips to tap it
            a = appear(t, t0 + 0.8, 1e9)
            slide = (1 - out_cubic((t - t0 - 0.8) / 0.45)) * 0.35
            bob = 0.025 * math.sin((t - t0) * 6) if t > tap + 0.3 or t < tap - 0.45 else 0.0
            dip = 0.085 * math.sin(math.pi * clamp01((t - tap + 0.2) / 0.4))
            ex["arrow"].location = (0.17 + slide, 0.205 + bob - dip, 0.03)
            ex["arrow"].rotation_euler = Euler((0, 0, math.radians(-20)))
            set_scale(ex["arrow"], a * 0.85)
            for k, rp in enumerate(ex["ripples"]):
                q = (t - tap - 0.02 - k * 0.12) / 0.45
                on_r = 0 < q < 1
                rp.hide_render = not on_r
                if on_r:
                    r = 0.015 + 0.065 * out_cubic(q)
                    w = 1 - q
                    rp.scale = (r, r, 1)
                    rp.location = (0.17, 0.115, 0.025)
                    if w < 0.25:
                        rp.hide_render = True


# ------------------------------------------------------------------ render


def render_frame(t, path):
    scene.frame_set(int(round(t * TL["fps"])))
    update(t)
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


if args.times:
    for t in args.times:
        render_frame(t, OUT / f"t{t:06.2f}.png")
else:
    stamp = hashlib.sha1(Path(args.timeline).read_bytes()).hexdigest()
    stamp_file = OUT / ".timeline"
    if stamp_file.exists() and stamp_file.read_text() != stamp:
        for f in OUT.glob("*.png"):
            f.unlink()
    stamp_file.write_text(stamp)
    n = int(math.ceil(TL["duration"] * TL["fps"]))
    for f in range(n):
        path = OUT / f"{f:05d}.png"
        if path.exists():
            continue  # resume support
        render_frame(f / TL["fps"], path)
        if f % 30 == 0:
            print(f"frame {f}/{n}", flush=True)
