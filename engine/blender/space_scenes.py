# Space settings for the space theme. Run inside render_lesson.py's namespace (exec), after the
# ground and stage exist. A lesson picks one with `setting: mars` (default: moon).
#
# Every setting keeps the same layout so the math always reads the same way: the stage sits in the
# middle, the camera's side is left clear, and the big sky objects sit behind the lesson.

SETTING = TH.get("setting", "moon")


# --- shared building blocks ---------------------------------------------------------------------

def earth_material(name="Earth", scale=1.8, rim_col="#8FD8FF", glow=0.55):
    """Oceans, continents, clouds and a soft atmosphere rim."""
    em = new_mat(name, srgb("#1E5BD8"), rough=0.6)
    ent = em.node_tree
    land_n = ent.nodes.new("ShaderNodeTexNoise")
    land_n.inputs["Scale"].default_value = scale
    land_n.inputs["Detail"].default_value = 8
    land_r = ent.nodes.new("ShaderNodeValToRGB")
    le = land_r.color_ramp.elements
    le[0].position, le[0].color = 0.52, srgb("#1A4FC4")
    le[1].position, le[1].color = 0.56, srgb("#3D9A4A")
    x = le.new(0.66); x.color = srgb("#B59A62")
    ent.links.new(land_n.outputs["Fac"], land_r.inputs["Fac"])
    cl_n = ent.nodes.new("ShaderNodeTexNoise")
    cl_n.inputs["Scale"].default_value = scale * 2.2
    cl_n.inputs["Detail"].default_value = 6
    cl_r = ent.nodes.new("ShaderNodeValToRGB")
    cl_r.color_ramp.elements[0].position = 0.55
    cl_r.color_ramp.elements[1].position = 0.7
    ent.links.new(cl_n.outputs["Fac"], cl_r.inputs["Fac"])
    emix = ent.nodes.new("ShaderNodeMix")
    emix.data_type = "RGBA"
    ent.links.new(cl_r.outputs["Color"], emix.inputs["Factor"])
    ent.links.new(land_r.outputs["Color"], emix.inputs["A"])
    emix.inputs["B"].default_value = (1, 1, 1, 1)
    lw = ent.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    rim = ent.nodes.new("ShaderNodeMix")
    rim.data_type = "RGBA"
    ent.links.new(lw.outputs["Facing"], rim.inputs["Factor"])
    ent.links.new(emix.outputs["Result"], rim.inputs["A"])
    rim.inputs["B"].default_value = srgb(rim_col)
    ent.links.new(rim.outputs["Result"], shader(em).inputs["Base Color"])
    ent.links.new(rim.outputs["Result"], shader(em).inputs["Emission Color"])
    shader(em).inputs["Emission Strength"].default_value = glow
    return em


def banded_material(name, cols, scale=1.2, distortion=6.0, glow=0.35, direction="X", kind="BANDS"):
    """Gas-giant style bands (or rings) running through a colour ramp."""
    m = new_mat(name, srgb(cols[0]), rough=0.8)
    nt = m.node_tree
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = kind
    try:
        wave.bands_direction = direction
    except Exception:
        pass
    wave.inputs["Scale"].default_value = scale
    wave.inputs["Distortion"].default_value = distortion
    wave.inputs["Detail"].default_value = 4
    r = nt.nodes.new("ShaderNodeValToRGB")
    els = r.color_ramp.elements
    els[0].color = srgb(cols[0])
    els[1].color = srgb(cols[-1])
    for i, c in enumerate(cols[1:-1], 1):
        e = els.new(i / (len(cols) - 1)); e.color = srgb(c)
    nt.links.new(wave.outputs["Fac"], r.inputs["Fac"])
    nt.links.new(r.outputs["Color"], shader(m).inputs["Base Color"])
    nt.links.new(r.outputs["Color"], shader(m).inputs["Emission Color"])
    shader(m).inputs["Emission Strength"].default_value = glow
    return m


def sphere(name, loc, radius, mat, spin=0.0, seg=64):
    o = prim("uv_sphere", name, segments=seg, ring_count=seg // 2, radius=radius, location=loc)
    set_material(o, mat)
    bpy.ops.object.shade_smooth()
    if spin:
        spinners.append((o, spin))
    return o


def flat_ring(name, loc, inner, outer, col, strength, tilt=(76, 12, 0)):
    """A thin, flat planetary ring (a squashed torus)."""
    mid, half = (inner + outer) / 2, (outer - inner) / 2
    o = prim("torus", name, major_radius=mid, minor_radius=half, major_segments=128,
             location=loc, rotation=tuple(math.radians(a) for a in tilt))
    o.scale = (1, 1, 0.03)
    set_material(o, glow_mat(name, col, strength))
    return o


def face_camera(o, lean_deg=0.0):
    """Turn an object's local Z toward the stage/camera side."""
    d = (Vector((0, 0, 6)) - o.location).normalized()
    o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    o.rotation_euler.x += math.radians(lean_deg)


def ground_cracks(color, emit=0.0, scale=0.5, width=0.035, base_mix=1.0):
    """Voronoi crack lines across the ground: dark lines (ice) or glowing ones (lava)."""
    nt = gmat.node_tree
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    try:
        vor.feature = "DISTANCE_TO_EDGE"
    except Exception:
        pass
    vor.inputs["Scale"].default_value = scale
    r = nt.nodes.new("ShaderNodeValToRGB")
    r.color_ramp.elements[0].position, r.color_ramp.elements[0].color = 0.0, (1, 1, 1, 1)
    r.color_ramp.elements[1].position, r.color_ramp.elements[1].color = width, (0, 0, 0, 1)
    nt.links.new(vor.outputs["Distance"], r.inputs["Fac"])
    sh = shader(gmat)
    base_link = sh.inputs["Base Color"].links[0].from_socket
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(r.outputs["Color"], mix.inputs["Factor"])
    nt.links.new(base_link, mix.inputs["A"])
    mix.inputs["B"].default_value = srgb(color)
    nt.links.new(mix.outputs["Result"], sh.inputs["Base Color"])
    if emit:
        em = nt.nodes.new("ShaderNodeMix")
        em.data_type = "RGBA"
        nt.links.new(r.outputs["Color"], em.inputs["Factor"])
        em.inputs["A"].default_value = (0, 0, 0, 1)
        em.inputs["B"].default_value = srgb(color)
        nt.links.new(em.outputs["Result"], sh.inputs["Emission Color"])
        sh.inputs["Emission Strength"].default_value = emit


def rocks(n, col, size=(0.25, 0.9), rmin=5, rmax=32, glow=0.0):
    m = new_mat("Rock" + col, srgb(col), rough=1.0)
    if glow:
        shader(m).inputs["Emission Strength"].default_value = glow

    def one(x, y, s):
        r = rng.uniform(*size) * s
        o = prim("ico_sphere", "Rock", subdivisions=1, radius=r, location=(x, y, r * 0.35))
        o.scale = (1, rng.uniform(0.6, 1.0), rng.uniform(0.45, 0.8))
        o.rotation_euler = (rng.uniform(0, 3), rng.uniform(0, 3), rng.uniform(0, 6.28))
        set_material(o, m)
    scatter(one, n, rmin=rmin, rmax=rmax)


def craters(n, floor_col="#4D505C", rmin=5, rmax=40):
    crater_mat = new_mat("Crater", srgb(floor_col), rough=1.0)
    for k in range(n):
        a = rng.uniform(0, 2 * math.pi)
        r = rng.uniform(rmin, rmax)
        rad = rng.uniform(0.6, 2.8)
        rim = prim("torus", "Crater", major_radius=rad, minor_radius=rad * 0.18, major_segments=32,
                   location=(r * math.cos(a), r * math.sin(a), 0.0))
        rim.scale = (1, 1, 0.45)
        set_material(rim, gmat)
        fl = prim("circle", "CraterFloor", vertices=32, radius=rad, fill_type="NGON",
                  location=(rim.location.x, rim.location.y, 0.01))
        set_material(fl, crater_mat)


def floating_rocks(n, col, size=(0.3, 1.1), rmin=16, rmax=40, zmin=4, zmax=12, spread=80, bob=0.4):
    amat = new_mat("Asteroid" + col, srgb(col), rough=1.0)
    for k in range(n):
        a = math.radians(BASE_VIEW_AZ + rng.uniform(-spread, spread))
        r = rng.uniform(rmin, rmax)
        ast = prim("ico_sphere", "Asteroid", subdivisions=1, radius=rng.uniform(*size),
                   location=(-math.sin(a) * r, math.cos(a) * r, rng.uniform(zmin, zmax)))
        ast.scale = (1, rng.uniform(0.6, 1), rng.uniform(0.6, 1))
        ast.rotation_euler = (rng.uniform(0, 3), rng.uniform(0, 3), rng.uniform(0, 6.28))
        set_material(ast, amat)
        floaters.append((ast, ast.location.copy(), bob, 0.3, rng.uniform(0, 6.28), None))


def shooting_stars(n=5, col="#E8F6FF"):
    mm = glow_mat("Meteor", col, 6.0)
    for k in range(n):
        streak = prim("cylinder", "Meteor", vertices=8, radius=0.12, depth=9)
        set_material(streak, mm)
        a = math.radians(BASE_VIEW_AZ + rng.uniform(-40, 40))
        start = Vector((-math.sin(a) * 120, math.cos(a) * 120, rng.uniform(35, 70)))
        vel = Vector((rng.uniform(-1, 1), rng.uniform(-0.3, 0.3), -0.45)).normalized() * 70
        streak.rotation_euler = vel.to_track_quat("Z", "Y").to_euler()
        meteors.append((streak, start, vel, 3.0 + k * 7.3 + rng.uniform(0, 2), 0.9))


def sun_disc(az, z, radius, col, strength=4.0, halo_col=None, dist=170):
    s = moon(dist, az, z, radius, col, strength)
    if halo_col:
        h = prim("uv_sphere", "Halo", segments=32, ring_count=16, radius=radius * 2.2, location=s.location)
        m = new_mat("Halo", srgb(halo_col), alpha=0.18)
        shader(m).inputs["Emission Strength"].default_value = 1.2
        set_material(h, m)
        bpy.ops.object.shade_smooth()
    return s


def hide_ground():
    ground.hide_render = True
    ground.hide_viewport = True


def glow_disc(name, loc, radius, cols, strength=2.5, arms=True):
    """A face-on glowing disc: a galaxy (arms) or a nebula glow, fading to transparent at the edge."""
    o = prim("circle", name, vertices=96, radius=radius, fill_type="NGON", location=loc)
    m = bpy.data.materials.new(name)
    try_set(m, "use_nodes", True)
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1 / radius, 1 / radius, 1 / radius)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "SPHERICAL"
    nt.links.new(mp.outputs["Vector"], grad.inputs["Vector"])
    level = grad.outputs["Fac"]
    if arms:
        # spiral arms: polar coordinates -> angle + log(radius) bands
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(mp.outputs["Vector"], sep.inputs[0])
        ang = nt.nodes.new("ShaderNodeMath"); ang.operation = "ARCTAN2"
        nt.links.new(sep.outputs["Y"], ang.inputs[0]); nt.links.new(sep.outputs["X"], ang.inputs[1])
        ln = nt.nodes.new("ShaderNodeVectorMath"); ln.operation = "LENGTH"
        nt.links.new(mp.outputs["Vector"], ln.inputs[0])
        lg = nt.nodes.new("ShaderNodeMath"); lg.operation = "LOGARITHM"
        lg.inputs[1].default_value = 2.718
        add_eps = nt.nodes.new("ShaderNodeMath"); add_eps.operation = "ADD"; add_eps.inputs[1].default_value = 0.02
        nt.links.new(ln.outputs["Value"], add_eps.inputs[0]); nt.links.new(add_eps.outputs[0], lg.inputs[0])
        k = nt.nodes.new("ShaderNodeMath"); k.operation = "MULTIPLY"; k.inputs[1].default_value = 3.2
        nt.links.new(lg.outputs[0], k.inputs[0])
        s = nt.nodes.new("ShaderNodeMath"); s.operation = "SUBTRACT"
        nt.links.new(ang.outputs[0], s.inputs[0]); nt.links.new(k.outputs[0], s.inputs[1])
        two = nt.nodes.new("ShaderNodeMath"); two.operation = "MULTIPLY"; two.inputs[1].default_value = 2.0
        nt.links.new(s.outputs[0], two.inputs[0])
        cs = nt.nodes.new("ShaderNodeMath"); cs.operation = "COSINE"
        nt.links.new(two.outputs[0], cs.inputs[0])
        arm = nt.nodes.new("ShaderNodeMapRange")
        arm.inputs["From Min"].default_value = -1; arm.inputs["From Max"].default_value = 1
        arm.inputs["To Min"].default_value = 0.25; arm.inputs["To Max"].default_value = 1.0
        nt.links.new(cs.outputs[0], arm.inputs["Value"])
        nz = nt.nodes.new("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 6; nz.inputs["Detail"].default_value = 8
        nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
        a1 = nt.nodes.new("ShaderNodeMath"); a1.operation = "MULTIPLY"
        nt.links.new(arm.outputs["Result"], a1.inputs[0]); nt.links.new(nz.outputs["Fac"], a1.inputs[1])
        a2 = nt.nodes.new("ShaderNodeMath"); a2.operation = "MULTIPLY"
        nt.links.new(a1.outputs[0], a2.inputs[0]); nt.links.new(grad.outputs["Fac"], a2.inputs[1])
        core = nt.nodes.new("ShaderNodeMath"); core.operation = "POWER"; core.inputs[1].default_value = 4.0
        nt.links.new(grad.outputs["Fac"], core.inputs[0])
        a3 = nt.nodes.new("ShaderNodeMath"); a3.operation = "ADD"; a3.use_clamp = True
        nt.links.new(a2.outputs[0], a3.inputs[0]); nt.links.new(core.outputs[0], a3.inputs[1])
        a4 = nt.nodes.new("ShaderNodeMath"); a4.operation = "MULTIPLY"; a4.inputs[1].default_value = 1.6
        a4.use_clamp = True
        nt.links.new(a3.outputs[0], a4.inputs[0])
        level = a4.outputs[0]
    r = nt.nodes.new("ShaderNodeValToRGB")
    els = r.color_ramp.elements
    els[0].position, els[0].color = 0.0, srgb(cols[0])
    els[1].position, els[1].color = 1.0, srgb(cols[-1])
    for i, c in enumerate(cols[1:-1], 1):
        e = els.new(i / (len(cols) - 1)); e.color = srgb(c)
    nt.links.new(level, r.inputs["Fac"])
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = strength
    nt.links.new(r.outputs["Color"], em.inputs["Color"])
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(level, mix.inputs["Fac"])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    try_set(m, "surface_render_method", "BLENDED") or try_set(m, "blend_method", "BLEND")
    try_set(m, "use_backface_culling", False)
    set_material(o, m)
    return o


# --- the settings -------------------------------------------------------------------------------

def setting_moon():
    """The original: grey moon, Earth in the sky, ringed planet on the horizon."""
    stars(520, size=(0.12, 0.5), color="#FFFFFF", elev=(0.3, 32))
    stars(120, size=(0.2, 0.6), color="#9FD4FF", elev=(0.3, 32))
    stars(80, size=(0.2, 0.55), color="#FFD2A1", elev=(0.3, 32))
    earth = sphere("Earth", view_dir_point(150, 9, 31), 6.5, earth_material(), spin=0.025)
    floaters.append((earth, earth.location.copy(), 0.0, 0.0, 0.0, None))
    particles(70, ["#7DF9FF", "#B69CFF", "#FFFFFF"], rmin=3.5, rmax=14, zmin=0.5, zmax=9,
              size=0.045, strength=2.5)
    shooting_stars()
    planet = sphere("Planet", view_dir_point(190, -21, -6), 34,
                    banded_material("Planet", ["#B5651D", "#F3D3A1"]))
    flat_ring("PlanetRing", planet.location, 47, 65, "#7F72B8", 0.28)
    moon(190, 26, 22, 4, "#BFC7D9", 0.9)
    craters(26)
    floating_rocks(14, "#6B6E7A")


def setting_mars():
    """Rusty plains under a dusky sky, with mesas, boulders and the two tiny moons."""
    stars(300, size=(0.12, 0.45), color="#FFE9D6", elev=(6, 32))
    hills(["#7A3418", "#8E3E1C", "#6B2C14"], n=8)
    rocks(34, "#5E2812", size=(0.2, 0.8))
    craters(9, floor_col="#6A2A12", rmin=8)
    sun_disc(-26, 12, 2.2, "#FFF4E0", 5.0, halo_col="#FFC890")
    moon(160, 14, 34, 1.6, "#B9A58E", 0.8)     # Phobos
    moon(170, 32, 22, 0.9, "#A89884", 0.8)     # Deimos
    moon(200, -6, 30, 0.35, "#8FC6FF", 3.0)    # Earth: a pale blue dot
    particles(80, ["#FFB27A", "#FF8A50", "#FFD9B0"], rmin=3, rmax=16, zmin=0.3, zmax=6,
              size=0.035, strength=1.8)   # blowing dust


def setting_orbit():
    """Floating high above Earth: the planet's curve fills the bottom of the frame."""
    hide_ground()
    stars(520, size=(0.12, 0.5), color="#FFFFFF", elev=(-10, 32))
    stars(100, size=(0.2, 0.6), color="#9FD4FF", elev=(-10, 32))
    sphere("EarthBelow", (0, 0, -101), 94, earth_material("EarthBelow", scale=34, rim_col="#9FE0FF", glow=0.5),
           spin=0.004, seg=192)
    sun_disc(-28, 20, 2.6, "#FFFFFF", 6.0, halo_col="#FFF2C8")
    moon(190, 22, 34, 3.2, "#C9CED8", 0.9)
    # a small satellite drifting past
    body = prim("cube", "Satellite", size=1.0, location=view_dir_point(28, 18, 7))
    set_material(body, new_mat("SatBody", srgb("#D8B04A"), rough=0.3))
    pm = new_mat("SatPanel", srgb("#1D3C8F"), rough=0.2)
    for sx in (-1, 1):
        p = prim("cube", "Panel", size=1.0, location=body.location + Vector((sx * 2.0, 0, 0)))
        p.scale = (2.4, 0.9, 0.06)
        set_material(p, pm)
        p.parent = body
        p.location = Vector((sx * 2.0, 0, 0))
    floaters.append((body, body.location.copy(), 0.5, 0.25, 0.0, None))
    spinners.append((body, 0.08))
    particles(50, ["#BFE8FF", "#FFFFFF"], rmin=3.5, rmax=14, zmin=-2, zmax=8, size=0.04, strength=2.2)


def setting_saturn():
    """Standing on an icy chunk of Saturn's rings, the planet towering over the horizon."""
    stars(420, size=(0.12, 0.5), color="#FFFFFF", elev=(0.3, 32))
    sat = sphere("Saturn", view_dir_point(200, -4, 22), 44,
                 banded_material("Saturn", ["#C9A46B", "#E8D2A6", "#B88B55", "#F2E2BE", "#CFAE7A"],
                                 scale=2.4, distortion=1.5, glow=0.45, direction="Z"), spin=0.01)
    flat_ring("SatRingA", sat.location, 56, 78, "#D9C9A6", 0.55, tilt=(70, 14, 0))
    flat_ring("SatRingB", sat.location, 80, 92, "#A8987C", 0.4, tilt=(70, 14, 0))
    floating_rocks(30, "#E4ECF2", size=(0.2, 1.0), rmin=10, rmax=42, zmin=1.5, zmax=10, spread=100, bob=0.25)
    rocks(26, "#DDE6EE", size=(0.2, 0.7))
    moon(180, 30, 30, 2.0, "#E8E2D6", 0.9)   # Titan-ish
    particles(60, ["#FFFFFF", "#DDEBFF"], rmin=3, rmax=14, zmin=0.3, zmax=8, size=0.04, strength=2.0)
    shooting_stars(3)


def setting_europa():
    """Cracked ice under Jupiter's giant striped face."""
    stars(380, size=(0.12, 0.45), color="#EAF4FF", elev=(0.3, 32))
    ground_cracks("#5E8DB0", scale=22, width=0.04)
    jup = sphere("Jupiter", view_dir_point(190, -14, 26), 40,
                 banded_material("Jupiter", ["#B98B5E", "#EAD9B8", "#9C6B45", "#F3E6CC", "#C79466", "#E2C49A"],
                                 scale=3.2, distortion=3.0, glow=0.5, direction="Z"), spin=0.02)
    spot = prim("uv_sphere", "RedSpot", segments=32, ring_count=16, radius=5,
                location=jup.location + (Vector((0, 0, 6)) - jup.location).normalized() * 38 + Vector((0, 0, -9)))
    spot.scale = (1.8, 1.8, 1.0)
    set_material(spot, glow_mat("RedSpot", "#C2552E", 0.6))
    ice = [glow_mat("IceA", "#BFEFFF", 0.35), glow_mat("IceB", "#E8FAFF", 0.35)]
    scatter(lambda x, y, s: crystal(x, y, s * 1.2, ice), 18, rmin=7, rmax=30)
    moon(170, 28, 30, 1.4, "#E6D9A8", 0.9)   # Io
    particles(50, ["#E8FAFF", "#BFEFFF"], rmin=3, rmax=14, zmin=0.3, zmax=6, size=0.035, strength=2.0)


def setting_asteroids():
    """A small dark asteroid in a crowded belt: rocks drifting everywhere, a hard bright sun."""
    stars(480, size=(0.12, 0.5), color="#FFFFFF", elev=(-5, 32))
    rocks(40, "#3E3934", size=(0.25, 1.1))
    craters(16, floor_col="#2A2622", rmin=6)
    floating_rocks(46, "#5A534C", size=(0.4, 2.4), rmin=12, rmax=60, zmin=2, zmax=22, spread=110, bob=0.6)
    floating_rocks(20, "#7A6E62", size=(0.15, 0.5), rmin=5, rmax=14, zmin=3, zmax=8, spread=160, bob=0.3)
    sun_disc(-30, 18, 2.4, "#FFFFFF", 7.0, halo_col="#FFE9B0")
    planet = sphere("FarPlanet", view_dir_point(210, 26, 18), 12,
                    banded_material("FarPlanet", ["#B05A3A", "#E8A070", "#C8784C"], scale=1.6, glow=0.35))
    shooting_stars(4, "#FFE9C8")


def setting_nebula():
    """Inside a glowing nebula: dark glassy ground, crystals and colour everywhere."""
    stars(300, size=(0.12, 0.45), color="#FFE9FF", elev=(0.3, 32))
    sh = shader(gmat)
    sh.inputs["Roughness"].default_value = 0.18
    cm = [glow_mat("NebCrysA", "#FF6FD8", 1.4), glow_mat("NebCrysB", "#5EE7FF", 1.4), glow_mat("NebCrysC", "#B48CFF", 1.4)]
    scatter(lambda x, y, s: crystal(x, y, s * 1.3, cm), 20, rmin=7, rmax=30)
    for k in range(6):
        a = math.radians(140 + k * 35)
        crystal(4.4 * math.cos(a), 4.4 * math.sin(a), 0.45, cm)
    glow_disc("NebGlow", view_dir_point(170, -12, 34), 48, ["#000000", "#4A1C8F", "#E0479E", "#FFD1F0"],
              strength=2.2, arms=False).rotation_euler = (math.radians(90), 0, math.radians(BASE_VIEW_AZ))
    moon(180, 24, 26, 2.0, "#FFE6FF", 3.0)
    particles(130, ["#FF9EF0", "#7DF9FF", "#FFFFFF", "#C8A8FF"], rmin=2.5, rmax=16, zmin=0.3, zmax=10,
              size=0.045, strength=3.0)


def setting_blackhole():
    """A black hole on the horizon, its glowing disc bending light around it."""
    stars(600, size=(0.1, 0.45), color="#FFFFFF", elev=(0.3, 34))
    loc = view_dir_point(190, -13, 9)
    hole = sphere("BlackHole", loc, 12, new_mat("Hole", srgb("#000000"), rough=1.0))
    shader(hole.data.materials[0]).inputs["Specular IOR Level"].default_value = 0.0
    disc = flat_ring("Accretion", loc, 15, 38, "#E8641E", 1.8, tilt=(7, -6, 0))
    flat_ring("AccretionHot", loc, 12.6, 17, "#FFB060", 3.0, tilt=(7, -6, 0))
    lens = prim("torus", "Lensing", major_radius=13.2, minor_radius=0.45, major_segments=128, location=loc)
    face_camera(lens)
    set_material(lens, glow_mat("Lensing", "#FFD08A", 3.0))
    halo = prim("torus", "LensHalo", major_radius=15.5, minor_radius=2.2, major_segments=128, location=loc)
    face_camera(halo)
    halo.scale = (1, 1, 0.05)
    set_material(halo, glow_mat("LensHalo", "#C2501A", 0.9))
    spinners.append((disc, 0.15))
    rocks(28, "#1E1E26", size=(0.25, 0.9))
    craters(10, floor_col="#121218", rmin=6)
    particles(70, ["#FFB070", "#FFE6C0"], rmin=3, rmax=14, zmin=0.4, zmax=8, size=0.04, strength=2.5)
    shooting_stars(3, "#FFD9A8")


def setting_jungle():
    """An alien jungle at night: glowing mushrooms and bulb plants under two suns."""
    stars(260, size=(0.12, 0.45), color="#E6FFF4", elev=(6, 32))
    hills(["#183C3A", "#1F4A44", "#14302E"], n=9)
    stem = new_mat("Stem", srgb("#CFE9D8"), rough=0.6)
    caps = [glow_mat("CapA", "#FF4FD8", 1.6), glow_mat("CapB", "#39F2D2", 1.6), glow_mat("CapC", "#B6FF5C", 1.4)]
    bulb_stem = new_mat("BulbStem", srgb("#2E6B4E"), rough=0.7)

    def mushroom(x, y, s):
        h = rng.uniform(1.2, 3.4) * s
        st = prim("cylinder", "Stem", vertices=12, radius=0.14 * s, depth=h, location=(x, y, h / 2))
        set_material(st, stem)
        cap = prim("uv_sphere", "Cap", segments=24, ring_count=12, radius=0.9 * s, location=(x, y, h))
        cap.scale = (1, 1, 0.45)
        set_material(cap, rng.choice(caps))
        bpy.ops.object.shade_smooth()

    def bulb_plant(x, y, s):
        for k in range(rng.randint(3, 5)):
            h = rng.uniform(1.0, 2.8) * s
            tilt = (rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), 0)
            st = prim("cylinder", "Frond", vertices=8, radius=0.06 * s, depth=h, location=(x, y, h / 2), rotation=tilt)
            set_material(st, bulb_stem)
            tip = st.matrix_world @ Vector((0, 0, h / 2))
            b = prim("uv_sphere", "Bulb", segments=16, ring_count=8, radius=0.18 * s, location=tip)
            set_material(b, rng.choice(caps))
    scatter(mushroom, 16, rmin=6, rmax=28)
    scatter(bulb_plant, 14, rmin=6, rmax=26)
    for k in range(5):
        a = math.radians(150 + k * 40)
        mushroom(4.6 * math.cos(a), 4.6 * math.sin(a), 0.4)
    sun_disc(-22, 16, 3.0, "#FFB36B", 3.0, halo_col="#FF8A5C")
    sun_disc(14, 30, 1.6, "#9EF7FF", 3.0, halo_col="#5EE7FF")
    particles(110, ["#B6FF5C", "#39F2D2", "#FFE27A"], rmin=3, rmax=16, zmin=0.3, zmax=5, size=0.04, strength=2.6)


def setting_lava():
    """A volcanic world: black basalt with glowing cracks, volcanoes and drifting embers."""
    stars(200, size=(0.12, 0.4), color="#FFD9C8", elev=(10, 32))
    ground_cracks("#FF5A14", emit=7.0, scale=26, width=0.06)
    cone_m = new_mat("Volcano", srgb("#1C1412"), rough=0.95)
    lava = glow_mat("LavaTop", "#FF6A1A", 5.0)
    for k, (az, dist, h) in enumerate([(-40, 75, 9), (-12, 110, 14), (20, 95, 10), (44, 70, 7)]):
        p = view_dir_point(dist, az, 0)
        c = prim("cone", "Volcano", vertices=32, radius1=h * 0.9, radius2=h * 0.12, depth=h, location=(p.x, p.y, h / 2 - 0.5))
        set_material(c, cone_m)
        top = prim("cylinder", "LavaTop", vertices=24, radius=h * 0.12, depth=0.3, location=(p.x, p.y, h - 0.4))
        set_material(top, lava)
    rocks(30, "#241A16", size=(0.25, 0.9))
    particles(120, ["#FF7A2E", "#FFB04D", "#FF4A1A"], rmin=3, rmax=18, zmin=0.3, zmax=12, size=0.045, strength=4.0)
    moon(180, 20, 28, 5.0, "#FF8A5C", 1.4)
    shooting_stars(3, "#FFC89E")


def setting_galaxy():
    """A platform drifting in deep space, a huge spiral galaxy filling the sky."""
    hide_ground()
    stars(520, size=(0.1, 0.45), color="#FFFFFF", elev=(-30, 34))
    stars(120, size=(0.2, 0.5), color="#BFD8FF", elev=(-30, 34))
    g = glow_disc("Galaxy", view_dir_point(170, -4, 22), 70,
                  ["#000000", "#1E2A80", "#6A48D8", "#E890C8", "#FFF0D8"], strength=0.75, arms=True)
    g.rotation_euler = (math.radians(64), math.radians(-10), math.radians(BASE_VIEW_AZ + 6))
    spinners.append((g, 0.004))
    floating_rocks(18, "#4A4E5E", size=(0.2, 0.8), rmin=6, rmax=26, zmin=-6, zmax=6, spread=170, bob=0.35)
    under = prim("cone", "Underside", vertices=64, radius1=3.4, radius2=0.6, depth=2.2, location=(0, 0, -1.1))
    under.rotation_euler = (math.pi, 0, 0)
    set_material(under, new_mat("Underside", srgb("#2A2E3E"), rough=0.6))
    particles(80, ["#BFD8FF", "#FFD6F2", "#FFFFFF"], rmin=3, rmax=16, zmin=-4, zmax=9, size=0.04, strength=2.5)
    shooting_stars(4)


SETTINGS_FN = {
    "moon": setting_moon, "mars": setting_mars, "orbit": setting_orbit, "saturn": setting_saturn,
    "europa": setting_europa, "asteroids": setting_asteroids, "nebula": setting_nebula,
    "blackhole": setting_blackhole, "jungle": setting_jungle, "lava": setting_lava, "galaxy": setting_galaxy,
}
if SETTING not in SETTINGS_FN:
    raise SystemExit(f"unknown space setting {SETTING!r}; available: {', '.join(SETTINGS_FN)}")
SETTINGS_FN[SETTING]()
