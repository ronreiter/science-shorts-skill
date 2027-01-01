# Cinematic finish for the space theme, run inside render_lesson.py's namespace (exec) after the world,
# ground and lights exist:
#   - bloom: bright emissive things (stars, glows, planets' rims, lava) get a soft halo. The threshold is
#     above the HUD text's brightness, so captions stay crisp.
#   - vignette: gently darker corners that pull the eye to the middle.
#   - rim light: a second, coloured light from behind that outlines 3D objects against the dark sky.
#   - ground relief: a fine bump on the ground so it reads as rock / ice / dust, not plastic.

POST = TH.get("post", {})


def _comp_tree():
    """Compositor node tree for Blender 4.x (scene.node_tree) or 5.x (scene.compositing_node_group)."""
    if hasattr(scene, "compositing_node_group"):
        ng = bpy.data.node_groups.new("FunmathicsComp", "CompositorNodeTree")
        scene.compositing_node_group = ng
        try:
            ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        except Exception:
            pass
        out = ng.nodes.new("NodeGroupOutput")
        return ng, out, out.inputs[0]
    try_set(scene, "use_nodes", True)
    ng = scene.node_tree
    ng.nodes.clear()
    out = ng.nodes.new("CompositorNodeComposite")
    return ng, out, out.inputs["Image"]


def _glare(ng, src):
    g = ng.nodes.new("CompositorNodeGlare")
    for attr, val in (("glare_type", "BLOOM"), ("quality", "HIGH")):
        if not try_set(g, attr, val) and attr == "glare_type":
            try_set(g, attr, "FOG_GLOW")
    # Blender 5 moved the settings to inputs; 4.x keeps them as properties
    for name, val in (("Threshold", POST.get("bloom_threshold", 1.15)), ("Strength", POST.get("bloom", 0.55)),
                      ("Size", POST.get("bloom_size", 0.6)), ("Mix", 0.0)):
        if name in g.inputs:
            g.inputs[name].default_value = val
    try_set(g, "threshold", POST.get("bloom_threshold", 1.15))
    try_set(g, "size", 8)
    try_set(g, "mix", -1 + 2 * POST.get("bloom", 0.55) / 2)
    ng.links.new(src, g.inputs["Image"])
    return g.outputs["Image"] if "Image" in g.outputs else g.outputs[0]


def _vignette(ng, src):
    mask = ng.nodes.new("CompositorNodeEllipseMask")
    for name, val in (("Size", (0.95, 0.95)), ("Width", 0.95), ("Height", 0.95)):
        if name in mask.inputs:
            try:
                mask.inputs[name].default_value = val
            except Exception:
                pass
    try_set(mask, "width", 0.95)
    try_set(mask, "height", 0.95)
    blur = ng.nodes.new("CompositorNodeBlur")
    for name, val in (("Size", (300, 300)),):
        if name in blur.inputs:
            try:
                blur.inputs[name].default_value = val
            except Exception:
                pass
    try_set(blur, "size_x", 300)
    try_set(blur, "size_y", 300)
    ng.links.new(mask.outputs[0], blur.inputs["Image"] if "Image" in blur.inputs else blur.inputs[0])
    mix = ng.nodes.new("CompositorNodeMixRGB") if "CompositorNodeMixRGB" in dir(bpy.types) else None
    if mix is None:
        mix = ng.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        ng.links.new(src, mix.inputs["A"])
        k = ng.nodes.new("ShaderNodeMapRange")
        k.inputs["To Min"].default_value = 1 - POST.get("vignette", 0.35)
        ng.links.new(blur.outputs[0], k.inputs["Value"])
        ng.links.new(k.outputs["Result"], mix.inputs["B"])
        mix.inputs["Factor"].default_value = 1.0
        return mix.outputs["Result"]
    mix.blend_type = "MULTIPLY"
    k = ng.nodes.new("CompositorNodeMapRange")
    k.inputs["To Min"].default_value = 1 - POST.get("vignette", 0.35)
    ng.links.new(blur.outputs[0], k.inputs["Value"])
    ng.links.new(src, mix.inputs[1])
    ng.links.new(k.outputs[0], mix.inputs[2])
    return mix.outputs[0]


def setup_post():
    ng, out, sink = _comp_tree()
    rl = ng.nodes.new("CompositorNodeRLayers")
    img = rl.outputs["Image"]
    try:
        img = _glare(ng, img)
    except Exception as e:
        print(f"[post] bloom skipped: {e}")
    if POST.get("vignette", 0.35) > 0:
        try:
            img = _vignette(ng, img)
        except Exception as e:
            print(f"[post] vignette skipped: {e}")
    ng.links.new(img, sink)


def rim_light():
    r = bpy.data.lights.new("Rim", "SUN")
    r.energy = POST.get("rim_energy", 2.2)
    r.color = tuple(srgb(POST.get("rim_color", "#8FB8FF"))[:3])
    r.angle = math.radians(8)
    o = link(bpy.data.objects.new("Rim", r))
    # from behind the stage, opposite the camera, a little above the horizon
    o.rotation_euler = Euler((math.radians(-70), 0, math.radians(BASE_VIEW_AZ + 180 - 25)))


def ground_relief():
    nt = gmat.node_tree
    sh = shader(gmat)
    tex = nt.nodes.new("ShaderNodeTexNoise")
    tex.inputs["Scale"].default_value = POST.get("relief_scale", 60.0)
    tex.inputs["Detail"].default_value = 10
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = POST.get("relief", 0.35)
    bump.inputs["Distance"].default_value = 0.2
    nt.links.new(tex.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], sh.inputs["Normal"])


if WORLD == "space" and POST.get("enabled", True):
    for fn in (setup_post, rim_light, ground_relief):
        try:
            fn()
        except Exception as e:   # a finishing touch must never stop a render
            print(f"[post] {fn.__name__} skipped: {e!r}")
