"""Builds every Tudor part with stand-in materials and renders a contact sheet and a test facade.

Run from the repo root, one Blender process at a time:
  Blender -b --factory-startup --python scripts/tour/tudor/preview_parts.py -- --sheet
  Blender -b --factory-startup --python scripts/tour/tudor/preview_parts.py -- --parts casement,door
  Blender -b --factory-startup --python scripts/tour/tudor/preview_parts.py -- --facade
Options: --engine cycles|workbench (default cycles), --samples 16, --size 400x300, --cpu (default on).
Output goes to .tour-assets/tudor/preview/.

The stand-in materials double as reference recipes for the integrator: per-piece variation from
the piece_rand attribute, ambient-occlusion grime, pointiness edge wear and a darker wall foot.
They are not the scene's materials, and the cutaway fade is not wired here.
"""

import math
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import parts  # noqa: E402  (also puts .tour-assets/pylib on sys.path)
import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402

TEX = parts.TUDOR / "textures"
OUT = parts.TUDOR / "preview"


# ------------------------------------------------------------------ materials

def node(tree, kind, location=(0, 0), **props):
    n = tree.nodes.new(kind)
    n.location = location
    for key, value in props.items():
        setattr(n, key, value)
    return n


def link(tree, a, b):
    tree.links.new(a, b)


def shell(name):
    mat = parts.slot(name)
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    out = node(tree, "ShaderNodeOutputMaterial", (1200, 0))
    bsdf = node(tree, "ShaderNodeBsdfPrincipled", (900, 0))
    link(tree, bsdf.outputs[0], out.inputs[0])
    return mat, tree, bsdf, out


def piece_rand(tree):
    return node(tree, "ShaderNodeAttribute", (-1400, -500), attribute_type="GEOMETRY",
                attribute_name="piece_rand").outputs["Fac"]


def image(tree, folder, short, tile, colour="Non-Color", location=(-600, 0)):
    path = TEX / folder / f"{short}.jpg"
    if not path.exists():
        return None
    uv = node(tree, "ShaderNodeUVMap", (-1200, location[1]), uv_map="UVMap")
    mapping = node(tree, "ShaderNodeMapping", (-1000, location[1]))
    mapping.inputs["Scale"].default_value = (1 / tile, 1 / tile, 1 / tile)
    tex = node(tree, "ShaderNodeTexImage", location)
    tex.image = bpy.data.images.load(str(path), check_existing=True)
    tex.image.colorspace_settings.name = colour
    link(tree, uv.outputs[0], mapping.inputs[0])
    link(tree, mapping.outputs[0], tex.inputs[0])
    return tex


def mix_rgb(tree, a, b, factor, blend="MIX", location=(0, 0)):
    m = node(tree, "ShaderNodeMix", location, data_type="RGBA", blend_type=blend)
    if isinstance(factor, float):
        m.inputs["Factor"].default_value = factor
    else:
        link(tree, factor, m.inputs["Factor"])
    for socket, value in (("A", a), ("B", b)):
        if isinstance(value, tuple):
            m.inputs[socket].default_value = (*value, 1)
        else:
            link(tree, value, m.inputs[socket])
    return m.outputs["Result"]


def math_node(tree, op, a, b=None, c=None, location=(0, 0), clamp=False):
    m = node(tree, "ShaderNodeMath", location, operation=op, use_clamp=clamp)
    for i, value in enumerate((a, b, c)):
        if value is None:
            continue
        if isinstance(value, (int, float)):
            m.inputs[i].default_value = value
        else:
            link(tree, value, m.inputs[i])
    return m.outputs[0]


def ramp(tree, fac, stops, location=(-300, -400)):
    r = node(tree, "ShaderNodeValToRGB", location)
    els = r.color_ramp.elements
    for i, (pos, colour) in enumerate(stops):
        e = els[i] if i < len(els) else els.new(pos)
        e.position = pos
        e.color = (*colour, 1)
    link(tree, fac, r.inputs[0])
    return r.outputs[0]


def grime(tree, colour, amount=0.55, distance=0.35, foot=True):
    """Darken crevices (ambient occlusion) and the foot of walls."""
    ao = node(tree, "ShaderNodeAmbientOcclusion", (-400, 400), samples=8)
    ao.inputs["Distance"].default_value = distance
    dark = mix_rgb(tree, colour, (0.18, 0.15, 0.12), math_node(tree, "SUBTRACT", 1.0, ao.outputs["AO"], clamp=True),
                   "MULTIPLY", (100, 400))
    out = mix_rgb(tree, colour, dark, amount, location=(250, 400))
    if foot:
        geo = node(tree, "ShaderNodeNewGeometry", (-600, 600))
        sep = node(tree, "ShaderNodeSeparateXYZ", (-400, 600))
        link(tree, geo.outputs["Position"], sep.inputs[0])
        fac = math_node(tree, "SUBTRACT", 1.0,
                        math_node(tree, "DIVIDE", sep.outputs["Z"], 0.6, clamp=True), clamp=True)
        out = mix_rgb(tree, out, (0.35, 0.3, 0.25), math_node(tree, "MULTIPLY", fac, 0.45), "MULTIPLY", (400, 500))
    return out


def textured(name, folder, tile, tint=(1, 1, 1), vary=0.25, rough=1.0, normal=1.0, bump=0.0, wear=0.0,
             grime_amount=0.5, foot=True, moss=0.0):
    mat, tree, bsdf, out = shell(name)
    diff = image(tree, folder, "diff", tile, "sRGB", (-600, 300))
    colour = mix_rgb(tree, diff.outputs["Color"], tint, 1.0, "MULTIPLY", (-300, 300))
    pr = piece_rand(tree)
    shade = ramp(tree, pr, [(0.0, (1 - vary,) * 3), (1.0, (1 + vary * 0.6,) * 3)])
    colour = mix_rgb(tree, colour, shade, 1.0, "MULTIPLY", (-100, 300))
    if wear:
        geo = node(tree, "ShaderNodeNewGeometry", (-600, 800))
        edge = math_node(tree, "MULTIPLY", math_node(tree, "SUBTRACT", geo.outputs["Pointiness"], 0.52), 14.0, clamp=True)
        colour = mix_rgb(tree, colour, (0.85, 0.8, 0.7), math_node(tree, "MULTIPLY", edge, wear), "SCREEN", (0, 700))
    colour = grime(tree, colour, grime_amount, foot=foot)
    if moss:
        ao = node(tree, "ShaderNodeAmbientOcclusion", (-400, 900), samples=8)
        ao.inputs["Distance"].default_value = 0.06
        noise = node(tree, "ShaderNodeTexNoise", (-400, 1100))
        noise.inputs["Scale"].default_value = 3
        mask = math_node(tree, "MULTIPLY", math_node(tree, "SUBTRACT", 1.0, ao.outputs["AO"]),
                         math_node(tree, "MULTIPLY", noise.outputs["Fac"], moss * 2.2), clamp=True)
        colour = mix_rgb(tree, colour, (0.12, 0.14, 0.05), mask, location=(500, 700))
    link(tree, colour, bsdf.inputs["Base Color"])
    r = image(tree, folder, "rough", tile, location=(-600, 0))
    link(tree, math_node(tree, "MULTIPLY", r.outputs["Color"], rough), bsdf.inputs["Roughness"])
    nor = image(tree, folder, "nor", tile, location=(-600, -300))
    nmap = node(tree, "ShaderNodeNormalMap", (300, -300))
    nmap.inputs["Strength"].default_value = normal
    link(tree, nor.outputs["Color"], nmap.inputs["Color"])
    last = nmap.outputs[0]
    if bump:
        disp = image(tree, folder, "disp", tile, location=(-600, -600))
        if disp is not None:
            b = node(tree, "ShaderNodeBump", (600, -400))
            b.inputs["Strength"].default_value = bump
            b.inputs["Distance"].default_value = 0.02
            link(tree, disp.outputs["Color"], b.inputs["Height"])
            link(tree, last, b.inputs["Normal"])
            last = b.outputs[0]
    link(tree, last, bsdf.inputs["Normal"])
    return mat


def plain(name, colour, rough=0.5, metallic=0.0, vary=0.0, emission=None, strength=0.0, sheen=0.0, bump=0.0):
    mat, tree, bsdf, out = shell(name)
    base = colour
    if vary:
        pr = piece_rand(tree)
        shade = ramp(tree, pr, [(0.0, (1 - vary,) * 3), (1.0, (1 + vary,) * 3)])
        base = mix_rgb(tree, colour, shade, 1.0, "MULTIPLY")
        link(tree, base, bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = (*colour, 1)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Sheen Weight"].default_value = sheen
    if emission:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1)
        bsdf.inputs["Emission Strength"].default_value = strength
    if bump:
        noise = node(tree, "ShaderNodeTexNoise", (300, -400))
        noise.inputs["Scale"].default_value = 120
        b = node(tree, "ShaderNodeBump", (600, -400))
        b.inputs["Strength"].default_value = bump
        link(tree, noise.outputs["Fac"], b.inputs["Height"])
        link(tree, b.outputs[0], bsdf.inputs["Normal"])
    return mat


def glass():
    mat, tree, bsdf, out = shell("glass")
    bsdf.inputs["Base Color"].default_value = (0.86, 0.92, 0.88, 1)
    bsdf.inputs["Roughness"].default_value = 0.02
    bsdf.inputs["Transmission Weight"].default_value = 1.0
    bsdf.inputs["IOR"].default_value = 1.5
    # Waviness: a faint low-frequency bump so reflections wobble.
    noise = node(tree, "ShaderNodeTexNoise", (300, -400))
    noise.inputs["Scale"].default_value = 18
    b = node(tree, "ShaderNodeBump", (600, -400))
    b.inputs["Strength"].default_value = 0.06
    link(tree, noise.outputs["Fac"], b.inputs["Height"])
    link(tree, b.outputs[0], bsdf.inputs["Normal"])
    light_path = node(tree, "ShaderNodeLightPath", (600, 300))
    mix = node(tree, "ShaderNodeMixShader", (1000, 150))
    clear = node(tree, "ShaderNodeBsdfTransparent", (800, 300))
    link(tree, light_path.outputs["Is Shadow Ray"], mix.inputs[0])
    link(tree, bsdf.outputs[0], mix.inputs[1])
    link(tree, clear.outputs[0], mix.inputs[2])
    link(tree, mix.outputs[0], out.inputs[0])
    return mat


def slate():
    """A graduated mix like the Vermont slate on Highland Park roofs: grey, green-grey and purple-grey
    slates with a few weathered light ones, a cleft texture, dark shadow lines where courses overlap,
    pale lichen spots thickening toward the eaves and moss in the crevices."""
    mat, tree, bsdf, out = shell("slate")
    pr = piece_rand(tree)
    family = node(tree, "ShaderNodeValToRGB", (-300, -400))
    family.color_ramp.interpolation = "CONSTANT"
    stops = [(0.0, (0.098, 0.102, 0.104)), (0.25, (0.1, 0.11, 0.098)), (0.45, (0.11, 0.098, 0.106)),
             (0.62, (0.104, 0.104, 0.1)), (0.8, (0.112, 0.114, 0.104)), (0.92, (0.09, 0.092, 0.096)),
             (0.97, (0.14, 0.138, 0.128))]
    els = family.color_ramp.elements
    for i, (pos, colour) in enumerate(stops):
        e = els[i] if i < len(els) else els.new(pos)
        e.position = pos
        e.color = (*colour, 1)
    link(tree, pr, family.inputs[0])
    # Brightness jitter from a second hash of piece_rand, so slates in one family still differ.
    jitter = math_node(tree, "MULTIPLY_ADD", math_node(tree, "FRACT", math_node(tree, "MULTIPLY", pr, 17.3)), 0.1, 0.95)
    tone = mix_rgb(tree, family.outputs[0], (1, 1, 1), 1.0, "MULTIPLY", (-100, -400))
    jit = node(tree, "ShaderNodeCombineColor", (-100, -600))
    for i in range(3):
        link(tree, jitter, jit.inputs[i])
    tone = mix_rgb(tree, tone, jit.outputs[0], 1.0, "MULTIPLY", (50, -450))
    diff = image(tree, "dark_rock", "diff", 0.35, "sRGB", (-600, 300))
    bw = node(tree, "ShaderNodeRGBToBW", (-300, 300))
    link(tree, diff.outputs["Color"], bw.inputs[0])
    light = math_node(tree, "MULTIPLY_ADD", bw.outputs[0], 1.3, 0.45)
    comb = node(tree, "ShaderNodeCombineColor", (-100, 100))
    for i in range(3):
        link(tree, light, comb.inputs[i])
    colour = mix_rgb(tree, tone, comb.outputs[0], 1.0, "MULTIPLY", (200, 300))
    # Shadow lines: occlusion under each overlapping course.
    ao = node(tree, "ShaderNodeAmbientOcclusion", (-400, 900), samples=8)
    ao.inputs["Distance"].default_value = 0.04
    occl = math_node(tree, "SUBTRACT", 1.0, ao.outputs["AO"], clamp=True)
    colour = mix_rgb(tree, colour, (0.02, 0.02, 0.02), math_node(tree, "MULTIPLY", occl, 0.5), location=(350, 700))
    # Moss in the crevices, in patches.
    noise = node(tree, "ShaderNodeTexNoise", (-400, 1100))
    noise.inputs["Scale"].default_value = 2.5
    moss = math_node(tree, "MULTIPLY", occl, math_node(tree, "MULTIPLY", math_node(tree, "SUBTRACT", noise.outputs["Fac"], 0.45), 3.0),
                     clamp=True)
    colour = mix_rgb(tree, colour, (0.07, 0.09, 0.03), moss, location=(450, 800))
    # Lichen: small pale rosettes, clustered in patches and denser low on the slope.
    geo = node(tree, "ShaderNodeNewGeometry", (-900, 1300))
    vor = node(tree, "ShaderNodeTexVoronoi", (-600, 1300))
    vor.inputs["Scale"].default_value = 3.5
    link(tree, geo.outputs["Position"], vor.inputs["Vector"])
    spots = math_node(tree, "LESS_THAN", vor.outputs["Distance"], 0.2)
    patch = node(tree, "ShaderNodeTexNoise", (-600, 1500))
    patch.inputs["Scale"].default_value = 0.9
    link(tree, geo.outputs["Position"], patch.inputs["Vector"])
    sep = node(tree, "ShaderNodeSeparateXYZ", (-600, 1700))
    link(tree, geo.outputs["Position"], sep.inputs[0])
    low = math_node(tree, "SUBTRACT", 1.0, math_node(tree, "DIVIDE", math_node(tree, "SUBTRACT", sep.outputs["Z"], 3.6), 5.0),
                    clamp=True)
    where = math_node(tree, "MULTIPLY", math_node(tree, "MULTIPLY", math_node(tree, "SUBTRACT", patch.outputs["Fac"], 0.5), 4.0,
                                                  clamp=True), math_node(tree, "MULTIPLY_ADD", low, 0.7, 0.3))
    soft = node(tree, "ShaderNodeTexNoise", (-600, 1900))
    soft.inputs["Scale"].default_value = 30.0
    link(tree, geo.outputs["Position"], soft.inputs["Vector"])
    lichen = math_node(tree, "MULTIPLY", math_node(tree, "MULTIPLY", spots, where), soft.outputs["Fac"], clamp=True)
    colour = mix_rgb(tree, colour, (0.22, 0.23, 0.18), math_node(tree, "MULTIPLY", lichen, 0.7), location=(600, 900))
    link(tree, colour, bsdf.inputs["Base Color"])
    rough = math_node(tree, "MULTIPLY_ADD", math_node(tree, "FRACT", math_node(tree, "MULTIPLY", pr, 7.1)), 0.14, 0.74)
    link(tree, math_node(tree, "MAXIMUM", rough, lichen), bsdf.inputs["Roughness"])
    bsdf.inputs["Specular IOR Level"].default_value = 0.35
    nor = image(tree, "dark_rock", "nor", 0.35, location=(-600, -300))
    nmap = node(tree, "ShaderNodeNormalMap", (300, -300))
    nmap.inputs["Strength"].default_value = 0.45
    link(tree, nor.outputs["Color"], nmap.inputs["Color"])
    link(tree, nmap.outputs[0], bsdf.inputs["Normal"])
    return mat


def copper():
    """Aged copper: brown patina over bare metal, a little verdigris."""
    mat, tree, bsdf, out = shell("copper")
    noise = node(tree, "ShaderNodeTexNoise", (-600, 200))
    noise.inputs["Scale"].default_value = 6
    colour = ramp(tree, noise.outputs["Fac"], [(0.35, (0.26, 0.12, 0.06)), (0.6, (0.15, 0.08, 0.04)),
                                                (0.75, (0.25, 0.38, 0.3))], (-300, 200))
    link(tree, colour, bsdf.inputs["Base Color"])
    bsdf.inputs["Metallic"].default_value = 0.55
    bsdf.inputs["Roughness"].default_value = 0.45
    return mat


def leaf():
    mat, tree, bsdf, out = shell("leaf")
    atlas = parts.leaf_atlas() if hasattr(parts, "leaf_atlas") else None
    pr = piece_rand(tree)
    tint = ramp(tree, pr, [(0.0, (0.75, 0.85, 0.6)), (0.5, (1.0, 1.0, 1.0)), (1.0, (1.15, 1.05, 0.75))])
    if atlas is not None:
        uv = node(tree, "ShaderNodeUVMap", (-1200, 0), uv_map="UVMap")
        tex = node(tree, "ShaderNodeTexImage", (-800, 0))
        tex.image = atlas
        link(tree, uv.outputs[0], tex.inputs[0])
        colour = mix_rgb(tree, tex.outputs["Color"], tint, 1.0, "MULTIPLY", (-300, 200))
        alpha = tex.outputs["Alpha"]
    else:
        colour, alpha = tint, None
    link(tree, colour, bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.5
    trans = node(tree, "ShaderNodeBsdfTranslucent", (900, 250))
    link(tree, mix_rgb(tree, colour, (1.2, 1.3, 0.6), 1.0, "MULTIPLY", (600, 300)), trans.inputs["Color"])
    leafy = node(tree, "ShaderNodeMixShader", (1050, 100))
    leafy.inputs[0].default_value = 0.3
    link(tree, bsdf.outputs[0], leafy.inputs[1])
    link(tree, trans.outputs[0], leafy.inputs[2])
    final = leafy.outputs[0]
    if alpha is not None:
        cut = node(tree, "ShaderNodeMixShader", (1150, 0))
        hole = node(tree, "ShaderNodeBsdfTransparent", (1000, -150))
        link(tree, alpha, cut.inputs[0])
        link(tree, hole.outputs[0], cut.inputs[1])
        link(tree, final, cut.inputs[2])
        final = cut.outputs[0]
    out.location = (1400, 0)
    link(tree, final, out.inputs[0])
    return mat


def build_materials():
    textured("brick", "medieval_red_brick", 2.0, (0.95, 0.9, 0.88), vary=0.15, normal=1.2, bump=0.5)
    textured("stucco", "white_stucco", 2.0, (0.93, 0.86, 0.73), vary=0.05, normal=0.6, grime_amount=0.6)
    textured("timber", "rough_wood", 0.5, (0.2, 0.14, 0.1), vary=0.45, rough=1.1, normal=1.0, grime_amount=0.4,
             foot=False)
    textured("stone", "rough_concrete", 1.2, (1.0, 0.92, 0.78), vary=0.12, normal=0.5, wear=0.5, grime_amount=0.7)
    slate()
    textured("door_wood", "wood_table_worn", 1.0, (0.55, 0.4, 0.3), vary=0.3, normal=0.8, wear=0.6, foot=False)
    textured("bark", "jolcham_oak_bark_01", 1.0, (0.8, 0.75, 0.7), vary=0.1, normal=1.5, bump=1.0, foot=False,
             grime_amount=0.3)
    textured("paving", "worn_rock_natural_01", 1.5, (1.0, 0.95, 0.85), vary=0.25, normal=0.8, foot=False)
    textured("mulch", "wood_chips", 1.0, (0.7, 0.6, 0.55), foot=False)
    glass()
    copper()
    leaf()
    plain("lead", (0.075, 0.078, 0.085), 0.45, metallic=0.6)
    plain("iron", (0.025, 0.024, 0.024), 0.6, metallic=0.4)
    plain("clay", (0.28, 0.1, 0.045), 0.8, vary=0.3, bump=0.15)
    plain("curtain", (0.78, 0.7, 0.56), 1.0, sheen=0.5, bump=0.05)
    plain("interior", (0.045, 0.036, 0.03), 0.9)
    plain("glow", (1.0, 0.62, 0.3), 0.5, emission=(1.0, 0.55, 0.25), strength=6.0)
    plain("ground", (0.2, 0.22, 0.14), 0.95, bump=0.3)
    plain("leaf_core", (0.025, 0.04, 0.015), 0.8)
    plain("leaf_dry", (0.3, 0.2, 0.1), 0.8, vary=0.35)


# --------------------------------------------------------------- scene setup

def reset(engine, samples, size, cpu=True):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "AgX"
    if engine == "workbench":
        scene.render.engine = "BLENDER_WORKBENCH"
        shading = scene.display.shading
        shading.light = "STUDIO"
        shading.color_type = "MATERIAL"
        shading.show_cavity = True
        shading.cavity_type = "BOTH"
        shading.show_shadows = True
        scene.display.shadow_focus = 0.6
    else:
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU" if cpu else "GPU"
        scene.cycles.samples = samples
        scene.cycles.use_denoising = True
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
        scene.cycles.max_bounces = 6
        scene.cycles.transparent_max_bounces = 24
        scene.render.threads_mode = "FIXED"
        scene.render.threads = 4
    return scene


def daylight(scene):
    world = bpy.data.worlds.new("Sky")
    scene.world = world
    world.use_nodes = True
    tree = world.node_tree
    tree.nodes.clear()
    out = node(tree, "ShaderNodeOutputWorld", (400, 0))
    bg = node(tree, "ShaderNodeBackground", (200, 0))
    sky = node(tree, "ShaderNodeTexSky", (0, 0))
    for kind in ("MULTIPLE_SCATTERING", "NISHITA"):
        try:
            sky.sky_type = kind
            break
        except TypeError:
            continue
    for attr, value in (("sun_disc", False), ("sun_elevation", math.radians(35)), ("sun_rotation", math.radians(200))):
        if hasattr(sky, attr):
            setattr(sky, attr, value)
    bg.inputs["Strength"].default_value = 0.35
    link(tree, sky.outputs[0], bg.inputs[0])
    link(tree, bg.outputs[0], out.inputs[0])
    sun = bpy.data.lights.new("Sun", "SUN")
    sun.energy = 3.2
    sun.angle = math.radians(4)
    sun.color = (1.0, 0.93, 0.84)
    obj = bpy.data.objects.new("Sun", sun)
    scene.collection.objects.link(obj)
    obj.rotation_euler = (math.radians(52), 0, math.radians(-35))


def ground():
    mesh = parts.Mesh()
    mesh.f([mesh.v(p) for p in ((-60, -60, 0), (60, -60, 0), (60, 60, 0), (-60, 60, 0))], "ground")
    return mesh.build("ground")


def wall_around(root, sill_z, thickness=None, margin=(0.9, 0.7), slot_name="brick"):
    """A chunk of wall with a hole for the part's rough opening, so a window or door is seen in context."""
    w = root["opening_width"]
    b, t = root["opening_bottom"] + sill_z, root["opening_top"] + sill_z
    thickness = thickness or max(0.34, root.get("wall_depth_min", 0.3) + 0.05)
    x0, x1 = -w / 2 - margin[0], w / 2 + margin[0]
    top = t + margin[1]
    mesh = parts.Mesh()
    mesh.box((x0, 0, 0), (-w / 2, thickness, top), slot_name)
    mesh.box((w / 2, 0, 0), (x1, thickness, top), slot_name)
    mesh.box((-w / 2, 0, t), (w / 2, thickness, top), slot_name)
    if b > 0.01:
        mesh.box((-w / 2, 0, 0), (w / 2, thickness, b), slot_name)
    return mesh.build("wall")


def bounds(objects):
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in objects if o.type == "MESH" for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


def camera(scene, objects, direction=(0.75, -1.0, 0.32), fill=1.0, lens=50, target=None, dist=None):
    lo, hi = bounds(objects)
    centre = (lo + hi) / 2 if target is None else Vector(target)
    radius = (hi - lo).length / 2
    cam_data = bpy.data.cameras.get("Cam") or bpy.data.cameras.new("Cam")
    cam_data.lens = lens
    cam_data.clip_start = 0.05
    cam = bpy.data.objects.get("Cam") or bpy.data.objects.new("Cam", cam_data)
    if cam.name not in scene.collection.objects:
        scene.collection.objects.link(cam)
    fov = 2 * math.atan(36 / 2 / lens) * min(1.0, scene.render.resolution_y / scene.render.resolution_x * 1.25)
    dist = dist if dist is not None else radius / math.sin(fov / 2) * fill
    d = Vector(direction).normalized()
    cam.location = centre + d * dist
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    return cam


def render(scene, path, label=None):
    scene.render.use_stamp = bool(label)
    if label:
        for attr in dir(scene.render):
            if attr.startswith("use_stamp_") and attr not in ("use_stamp_note",):
                try:
                    setattr(scene.render, attr, False)
                except (AttributeError, TypeError):
                    pass
        scene.render.use_stamp_note = True
        scene.render.stamp_note_text = label
        scene.render.stamp_font_size = 13
        scene.render.stamp_background = (0.97, 0.97, 0.95, 0.85)
        scene.render.stamp_foreground = (0.13, 0.15, 0.14, 1)
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    print(f"wrote {path}")


# ------------------------------------------------------------------- previews

def prev_casement():
    root = parts.leaded_casement(1.7, 1.5, lights=3, cames="diamond", transom=True, name="casement")
    root.location = (0, 0, 1.0)
    return root, [wall_around(root, 1.0)], {"direction": (0.6, -1.0, 0.15)}


def prev_casement_grid():
    root = parts.leaded_casement(1.1, 1.3, lights=2, cames="grid", name="casement_grid")
    root.location = (0, 0, 1.0)
    return root, [wall_around(root, 1.0)], {"direction": (-0.7, -1.0, 0.2)}


def prev_door():
    root = parts.tudor_arch_door(1.05, 2.3, name="door")
    root.location.z = 0.17
    return root, [wall_around(root, 0.17, margin=(0.7, 0.5))], {"direction": (0.55, -1.0, 0.12)}


def prev_door_close():
    root = parts.tudor_arch_door(1.05, 2.3, name="door")
    wall_around(root, 0.0, margin=(0.7, 0.5))
    return root, [], {"direction": (0.5, -1.0, 0.1), "fill": 0.38, "target": (0.0, 0.25, 1.6)}


def prev_gable():
    root = parts.half_timber_gable(7.0, 4.6, pattern="braced", name="gable")
    return root, [], {"direction": (0.5, -1.0, 0.25)}


def prev_gable_close():
    root = parts.half_timber_gable(7.0, 4.6, pattern="close_studs", name="gable_cs")
    return root, [], {"direction": (0.7, -1.0, -0.1), "fill": 0.3, "target": (1.6, 0.0, 1.6)}


def prev_ht_wall():
    root = parts.half_timber_wall(4.2, 2.8, pattern="cross", openings=[(0.3, 1.5, 0.8, 2.0)], name="ht_wall")
    return root, [], {"direction": (-0.6, -1.0, 0.2)}


def prev_chimney():
    root = parts.tudor_chimney(2.2, 0.75, 11.5, pots=3, eave=6.2, name="chimney")
    return root, [], {"direction": (0.8, -1.0, 0.2)}


def prev_chimney_top():
    root = parts.tudor_chimney(2.2, 0.75, 11.5, pots=3, eave=6.2, name="chimney")
    return root, [], {"direction": (0.8, -1.0, 0.3), "fill": 0.2, "target": (0, 0.0, 10.9)}


def prev_roof():
    root = parts.steep_roof(9.0, 7.0, 52, ridge="x", name="roof")
    root.location.z = 1.0
    return root, [], {"direction": (0.9, -1.0, 0.45)}


def prev_roof_close():
    root = parts.steep_roof(9.0, 7.0, 52, ridge="x", name="roof")
    root.location.z = 1.0
    return root, [], {"direction": (1.0, -0.9, 0.55), "fill": 0.22, "target": (3.8, -3.2, 1.2)}


def prev_catslide():
    root = parts.catslide(4.0, 4.5, 52, kick=0.9, kick_pitch=30, name="catslide")
    root.location.z = 5.5
    return root, [], {"direction": (1.0, -0.8, 0.3)}


def prev_dormer():
    host = parts.steep_roof(6.0, 9.0, 52, ridge="x", gutters=False, bargeboards=False, name="host")
    host.location = (0, 0, 1.0)
    root = parts.dormer(1.7, 1.5, 55, 52, name="dormer")
    root.location = (0, -4.5 + 0.9, 1.0 + 0.9 * math.tan(math.radians(52)))
    return root, [host], {"direction": (0.8, -1.0, 0.25), "fill": 0.75}


def prev_oak():
    root = parts.live_oak(9.0, 16.0, seed=1, name="oak")
    print("oak faces", root["faces_wood"], root["faces_leaves"])
    return root, [], {"direction": (0.7, -1.0, 0.2), "fill": 0.75}


def prev_oak_trunk():
    root = parts.live_oak(9.0, 16.0, seed=1, name="oak")
    return root, [], {"direction": (0.5, -1.0, 0.1), "fill": 0.28, "target": (0, 0, 1.6)}


def prev_trim():
    q = parts.quoins(2.4, name="quoins")
    q.location = (1.7, 0.0, 0)
    sl = parts.sill(1.0, name="sill")
    sl.location = (0.6, 0, 1.2)
    li = parts.lintel(1.0, keystone=True, name="lintel")
    li.location = (0.6, 0, 1.9)
    co = parts.coping(2.4, name="coping")
    co.location = (0.4, -1.2, 0.6)
    sc = parts.string_course(2.4, name="string_course")
    sc.location = (0.4, 0, 0.5)
    m = parts.Mesh()
    m.box((-1.2, 0.0, 0), (1.7, 0.3, 2.4), "brick")
    m.box((1.4, 0.0, 0), (1.7, 2.0, 2.4), "brick")
    m.box((-0.8, -1.38, 0), (1.6, -1.02, 0.6), "brick")
    wall = m.build("trim_wall")
    root = parts.part("trim", [])
    for r in (q, sl, li, co, sc):
        loc = r.location.copy()
        r.parent = root
        r.location = loc
    return root, [wall], {"direction": (0.75, -1.0, 0.35), "frame_context": True}


def prev_lantern():
    root = parts.gas_lantern("post", name="lantern")
    wall = parts.gas_lantern("wall", name="lantern_wall")
    wall.location = (0.9, 0.3, 1.9)
    m = parts.Mesh()
    m.box((0.4, 0.3, 0), (1.4, 0.6, 2.5), "brick")
    w = m.build("lantern_wallbox")
    root2 = parts.part("lanterns", [])
    for r in (root, wall):
        loc = r.location.copy()
        r.parent = root2
        r.location = loc
    return root2, [w], {"direction": (0.5, -1.0, 0.15), "frame_context": True}


def prev_grounds():
    walk = parts.flagstone_walk(5.0, 1.4, name="walk")
    walk.location = (0, 2.5, 0)
    b1 = parts.boxwood((0.9, 0.9, 0.8), name="box1")
    b1.location = (-1.4, 0.8, 0)
    b2 = parts.boxwood((0.7, 0.7, 0.6), seed=2, name="box2")
    b2.location = (1.3, 0.2, 0)
    lit = parts.leaf_litter((3.0, 3.0), 500, name="litter")
    lit.location = (1.8, -1.2, 0)
    hedge = parts.boxwood((2.2, 0.6, 0.75), shape="hedge", cards=1400, name="hedge")
    hedge.location = (-1.6, -1.2, 0)
    root = parts.part("grounds", [])
    for r in (walk, b1, b2, lit, hedge):
        loc = r.location.copy()
        r.parent = root
        r.location = loc
    return root, [], {"direction": (0.5, -1.0, 0.6), "fill": 0.8}


def prev_fig():
    m = parts.Mesh()
    m.box((-1.6, 0.0, 0.0), (1.6, 0.36, 3.2), "brick")
    wall = m.build("fig_wall")
    root = parts.creeping_fig(2.6, 3.0, name="fig")
    return root, [wall], {"direction": (0.45, -1.0, 0.1), "frame_context": True, "fill": 0.8}


PREVIEWS = {
    "casement": ("leaded_casement, diamond, transom", prev_casement),
    "casement_grid": ("leaded_casement, grid", prev_casement_grid),
    "door": ("tudor_arch_door", prev_door),
    "door_close": ("tudor_arch_door, close-up", prev_door_close),
    "gable": ("half_timber_gable, braced", prev_gable),
    "gable_close": ("half_timber_gable, close studs, close-up", prev_gable_close),
    "ht_wall": ("half_timber_wall, cross", prev_ht_wall),
    "chimney": ("tudor_chimney", prev_chimney),
    "chimney_top": ("tudor_chimney, cap and pots", prev_chimney_top),
    "roof": ("steep_roof", prev_roof),
    "roof_close": ("steep_roof, eave close-up", prev_roof_close),
    "catslide": ("catslide", prev_catslide),
    "dormer": ("dormer on a host roof", prev_dormer),
    "trim": ("quoins, sill, lintel, coping, string course", prev_trim),
    "lantern": ("gas_lantern, post and wall", prev_lantern),
    "grounds": ("flagstone_walk, boxwood, leaf_litter", prev_grounds),
    "fig": ("creeping_fig on brick", prev_fig),
    "oak": ("live_oak", prev_oak),
    "oak_trunk": ("live_oak, trunk and limbs", prev_oak_trunk),
}


# ------------------------------------------------------------------- facade

def place(root, location, rot_z=0.0):
    root.location = location
    root.rotation_euler = (0, 0, rot_z)
    return root


def brick_wall(name, x0, x1, y0, y1, z0, z1, holes=()):
    """A brick wall box with rectangular holes (x0, x1, z0, z1) cut through its depth."""
    m = parts.Mesh()
    face = [[(x0, z0), (x1, z0), (x1, z1), (x0, z1)]]
    pieces = parts._cut(face, holes)
    for poly in pieces:
        m.prism_xz(poly, y0, y1, "brick", 0.5)
    return m.build(name, bevel=0.004)


def build_facade():
    """A test facade: a main block with a front cross gable (brick below, a jettied half-timbered
    gable above), an entry vestibule with the arch door, leaded windows, the chimney, a dormer, and
    grounds (flagstone walk, boxwood, a gas lantern, a live oak, fallen leaves)."""
    base = 0.4
    plate = 3.6
    # Main block: x -9..6, front wall face at y = 2, eave (wall plate) at z = 3.6.
    win_a = parts.leaded_casement(1.8, 1.55, lights=3, cames="diamond", transom=True, name="win_a")
    place(win_a, (-4.3, 2.0, 1.25))
    wa = win_a["opening_width"]
    mx0, mx1 = -9.0, 7.5
    brick_wall("main_front", mx0, -0.5, 2.0, 2.36, base, plate,
               [(-4.3 - wa / 2, -4.3 + wa / 2, 1.25 - 0.055, 1.25 + win_a["opening_top"])])
    brick_wall("main_front_r", 6.0, mx1, 2.0, 2.36, base, plate)
    m_rise = 4.5 * math.tan(math.radians(50))
    ends = parts.Mesh()
    for x0, x1 in ((mx0, mx0 + 0.36), (mx1 - 0.36, mx1)):
        ends.box((x0, 2.0, base), (x1, 11.0, plate), "brick", 0.4)
        ends.prism_yz([(2.0, plate), (11.0, plate), (6.5, plate + m_rise)], x0, x1, "stucco", 0.6)
    ends.build("main_ends", bevel=0.004)
    plinth = parts.Mesh()
    plinth.box((mx0 - 0.04, 1.96, 0.0), (-0.5, 2.36, base), "brick", 0.3)
    plinth.box((6.0, 1.96, 0.0), (mx1 + 0.04, 2.36, base), "brick", 0.3)
    plinth.box((-0.54, -0.04, 0.0), (6.04, 2.0, base), "brick", 0.3)
    plinth.build("plinth", bevel=0.004)
    main_roof = parts.steep_roof(mx1 - mx0, 9.0, 50, ridge="x", name="main_roof")
    place(main_roof, ((mx0 + mx1) / 2, 6.5, plate))
    # Chimney on the main front.
    place(parts.tudor_chimney(2.2, 0.75, 11.6, pots=3, eave=plate - 0.2, back=1.1, name="chimney"), (-6.9, 2.0, 0.0))
    # Dormer above window A.
    d = 0.55
    place(parts.dormer(1.8, 1.45, 55, 50, name="dormer"),
          (-4.3, 2.0 + d, plate + d * math.tan(math.radians(50))))
    # Entry vestibule: x -2.75..-0.75, front face at y = 0.7.
    vx0, vx1, vy = -2.5, -0.5, 0.7
    door = parts.tudor_arch_door(1.0, 2.25, 0.36, name="door")
    place(door, ((vx0 + vx1) / 2, vy, base))
    brick_wall("vest_front", vx0, vx1, vy, vy + 0.36, base, 3.3,
               [((vx0 + vx1) / 2 - door["opening_width"] / 2, (vx0 + vx1) / 2 + door["opening_width"] / 2, base,
                 base + door["opening_top"])])
    brick_wall("vest_left", vx0, vx0 + 0.36, vy, 2.0, base, 3.3)
    brick_wall("vest_right", vx1 - 0.36, vx1, vy, 2.0, base, 3.3)
    vgable = parts.Mesh()
    vrise = (vx1 - vx0) / 2 * math.tan(math.radians(55))
    vgable.prism_xz([(vx0, 3.3), (vx1, 3.3), ((vx0 + vx1) / 2, 3.3 + vrise)], vy, vy + 0.36, "brick", 0.4)
    vgable.build("vest_gable", bevel=0.004)
    vplane = Vector((0, -math.sin(math.radians(50)), math.cos(math.radians(50))))
    vroof = parts.steep_roof(vx1 - vx0, 2.0, 55, ridge="y", eave_overhang=0.2, gable_overhang=0.2, gutters=False,
                             bargeboards="front", clip=[(Vector((0, 2.0 - 1.7, plate - 3.3)), vplane)], name="vest_roof")
    place(vroof, ((vx0 + vx1) / 2, vy + 1.0, 3.3))
    walk = parts.flagstone_walk(7.0, 1.3, name="walk")
    place(walk, ((vx0 + vx1) / 2, vy - 0.42, 0.0))
    # Cross gable wing: x -0.5..6, front face y = 0, brick to the plate, half-timbered gable above.
    wx0, wx1 = -0.5, 6.0
    wc = (wx0 + wx1) / 2
    win_b = parts.leaded_casement(2.4, 1.6, lights=4, cames="diamond", transom=True, name="win_b")
    place(win_b, (wc, 0.0, 1.2))
    wb = win_b["opening_width"]
    brick_wall("wing_front", wx0, wx1, 0.0, 0.36, base, plate,
               [(wc - wb / 2, wc + wb / 2, 1.2 - 0.055, 1.2 + win_b["opening_top"])])
    brick_wall("wing_left", wx0, wx0 + 0.36, 0.0, 2.0, base, plate)
    brick_wall("wing_right", wx1 - 0.36, wx1, 0.0, 2.0, base, plate)
    place(parts.quoins(plate - base, name="quoins_r"), (wx1, 0.0, base))
    place(parts.quoins(plate - base, name="quoins_l"), (wx0, 0.0, base), rot_z=-math.pi / 2)
    place(parts.string_course(wx1 - wx0 + 0.1, name="water_table"), (wc, 0.0, base))
    jetty = 0.18
    span = wx1 - wx0
    pitch = 55
    rise = span / 2 * math.tan(math.radians(pitch))
    gwin = (-0.95, 0.95, 0.75, 1.95)
    place(parts.half_timber_gable(span + 2 * jetty * 0, rise, 0.22, pattern="close_studs", openings=[gwin],
                                  name="wing_gable"), (wc, -jetty, plate))
    win_c = parts.leaded_casement(1.9, 1.2, lights=3, cames="diamond", stone_surround=False, reveal=0.12,
                                  name="win_c")
    place(win_c, (wc, -jetty, plate + 0.75))
    joist = parts.Mesh()
    for k in range(int(span / 0.45) + 1):
        x = wx0 + 0.15 + k * (span - 0.3) / int(span / 0.45)
        joist.box((x - 0.07, -jetty - 0.02, plate - 0.2), (x + 0.07, 0.0, plate - 0.02), "timber", (k * 0.37) % 1)
    joist.build("jetty_joists", bevel=0.006)
    main_plane_pt = Vector((0, 2.0 - 2.7, 0.0))
    wing_roof = parts.steep_roof(span, 5.4, pitch, ridge="y", eave_overhang=0.3, gable_overhang=0.35,
                                 bargeboards="front", clip=[(main_plane_pt, vplane)], name="wing_roof")
    place(wing_roof, (wc, 2.7 - jetty, plate))
    # Valleys where the wing roof meets the main roof.
    t50 = math.tan(math.radians(50))
    y_top = 2.0 + rise / t50
    wnorm_l = Vector((-math.sin(math.radians(pitch)), 0, math.cos(math.radians(pitch))))
    wnorm_r = Vector((math.sin(math.radians(pitch)), 0, math.cos(math.radians(pitch))))
    for xb, wn, nm in ((wx0, wnorm_l, "valley_l"), (wx1, wnorm_r, "valley_r")):
        parts.valley_flashing((wc, y_top, plate + rise + 0.02), (xb, 2.0, plate + 0.02), wn, vplane, name=nm)
    place(parts.downspout(plate - 0.3, name="downspout"), (-8.7, 2.0, 0.0))
    # Creeping fig on the chimney's base and the wing's corner.
    place(parts.creeping_fig(2.25, 3.4, name="fig_chimney"), (-6.9, 2.0 - 0.75 - 0.036, 0.0))
    place(parts.creeping_fig(0.75, 2.6, seed=1, name="fig_chimney_side"), (-8.0 - 0.036, 2.0 - 0.38, 0.0),
          rot_z=-math.pi / 2)
    place(parts.creeping_fig(1.4, 2.2, seed=2, name="fig_wing"), (wx1 - 0.8, -0.016, 0.0))
    # Grounds.
    for i, (x, y, sz) in enumerate(((vx0 - 0.7, vy - 0.9, 0.85), (vx1 + 0.4, vy - 0.9, 0.75), (-6.0, 1.2, 0.95),
                                    (wx1 - 0.5, -0.9, 0.85), (wx0 + 0.6, -0.9, 0.8))):
        place(parts.boxwood((sz, sz, sz * 0.9), seed=i, name=f"box{i}"), (x, y, 0.0))
    place(parts.gas_lantern("post", name="lantern"), (vx0 - 1.0, -2.4, 0.0))
    place(parts.live_oak(8.5, 15.0, seed=4, name="oak"), (-15.5, -5.0, 0.0))
    place(parts.leaf_litter((9.0, 9.0), 2500, seed=1, name="litter"), (-14.0, -4.0, 0.0))


def facade(args):
    scene = reset(args["engine"], args["samples"], args.get("facade_size", args["size"]))
    build_materials()
    daylight(scene)
    ground()
    build_facade()
    shots = [("facade", (0.5, -1.0, 0.16), 27.0, (-1.6, 2.0, 4.4), 35),
             ("facade_entry", (0.35, -1.0, 0.06), 6.0, (-1.6, 0.8, 1.9), 35),
             ("facade_gable", (0.45, -1.0, 0.02), 7.5, (2.75, 0.0, 5.0), 35)]
    meshes = [o for o in scene.objects if o.type == "MESH" and o.name != "ground"]
    for key, direction, dist, target, lens in shots:
        camera(scene, meshes, direction, 1.0, lens, target, dist=dist)
        render(scene, OUT / f"{key}{'_wb' if args['engine'] == 'workbench' else ''}.png",
               {"facade": "test facade", "facade_entry": "test facade, entry",
                "facade_gable": "test facade, gable"}[key])


def contact_sheet(paths, out_path, columns=3):
    imgs = []
    for p in paths:
        img = bpy.data.images.load(str(p))
        w, h = img.size
        px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)
        imgs.append(px)
        bpy.data.images.remove(img)
    h, w = imgs[0].shape[:2]
    rows = math.ceil(len(imgs) / columns)
    gap = 6
    sheet = np.ones(((h + gap) * rows + gap, (w + gap) * columns + gap, 4), dtype=np.float32)
    sheet[..., :3] = 0.97
    for i, px in enumerate(imgs):
        r, c = divmod(i, columns)
        y0 = gap + (rows - 1 - r) * (h + gap)
        x0 = gap + c * (w + gap)
        sheet[y0:y0 + h, x0:x0 + w] = px
    out = bpy.data.images.new("sheet", sheet.shape[1], sheet.shape[0], alpha=True)
    out.pixels.foreach_set(sheet.ravel())
    out.filepath_raw = str(out_path)
    out.file_format = "PNG"
    out.save()
    print(f"wrote {out_path}")


def run_part(key, args):
    label, builder = PREVIEWS[key]
    scene = reset(args["engine"], args["samples"], args["size"])
    build_materials()
    daylight(scene)
    ground()
    root, context, view = builder()
    objects = [o for o in root.children_recursive if o.type == "MESH"]
    camera(scene, objects + [o for o in context if o is not None] if view.get("frame_context") else objects,
           **{k: v for k, v in view.items() if k != "frame_context"})
    path = OUT / f"{key}{'_wb' if args['engine'] == 'workbench' else ''}.png"
    render(scene, path, label)
    return path


def parse(argv):
    args = {"engine": "cycles", "samples": 16, "size": (400, 300), "parts": [], "sheet": False, "facade": False}
    for i, a in enumerate(argv):
        if a == "--engine":
            args["engine"] = argv[i + 1]
        elif a == "--samples":
            args["samples"] = min(16, int(argv[i + 1]))
        elif a == "--size":
            args["size"] = tuple(int(v) for v in argv[i + 1].split("x"))
        elif a == "--parts":
            args["parts"] = argv[i + 1].split(",")
        elif a == "--sheet":
            args["sheet"] = True
        elif a == "--facade":
            args["facade"] = True
    return args


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    args = parse(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    keys = list(PREVIEWS) if args["sheet"] else args["parts"]
    paths = [run_part(k, args) for k in keys]
    if args["sheet"]:
        contact_sheet(paths, OUT / "contact_sheet.png")
    if args["facade"]:
        facade(args)


if __name__ == "__main__":
    main()
