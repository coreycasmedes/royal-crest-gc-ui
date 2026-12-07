"""Photo-real renders of the Tudor test facade, set on a Highland Park street: a real sky (Poly Haven
HDRI), a St. Augustine lawn, sidewalk, curb and street, planting beds, mature live oaks, and real-
camera settings (a level camera with lens shift, AgX, bloom, slight lens dispersion and fall-off).

This is the look reference for the integration session: the site, sky and camera recipes here are
meant to be lifted into the tour scene. The house is preview_parts.build_facade().

Run from the repo root, one Blender process at a time:
  Blender -b --factory-startup --python scripts/tour/tudor/photo.py -- --shots hero,entry,street
Options: --sky golden|midday (default golden), --samples 128, --size 1600x900, --percent 100,
--cpu (GPU by default). Output: .tour-assets/tudor/preview/photo_<shot>[_<sky>].png
"""

import math
import pathlib
import random
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import parts  # noqa: E402  (also puts .tour-assets/pylib on sys.path)
import preview_parts as pv  # noqa: E402
import bmesh  # noqa: E402
import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402

OUT = parts.TUDOR / "preview"
MODEL_DIRS = (parts.TUDOR / "models", parts.ASSETS / "models")

# HDRI, strength, and the azimuth the sun is turned to (degrees, measured like atan2(y, x)). The
# house faces -y, so 215 puts a low sun at the camera's front left, raking across the facade.
SKIES = {
    "golden": ("qwantani_late_afternoon_puresky", 1.0, 212.0),
    "midday": ("kloofendal_48d_partly_cloudy_puresky", 1.0, 225.0),
    "clouds": ("table_mountain_1_puresky", 1.0, 212.0),
}

# Site, in facade coordinates (house front toward -y, ground at z = 0).
STREET = (-24.0, -14.0)          # asphalt between the curbs, 15 cm below the lawn
CURB = 0.15
SIDEWALK = (-11.6, -10.2)
DRIVE = (8.6, 11.6)              # x range; runs from the street to DRIVE_END
DRIVE_END = 16.0
LAWN_Y1 = 14.0                   # how far back the grass strands go
HEDGE_SPAN = (-8.5, 13.5)        # the property-line hedges, front to back
NO_GRASS = []                    # extra plan polygons without grass (tour_scene adds the terrace)
WALK_X = -1.5                    # the flagstone walk from the vestibule door to the sidewalk
WALK_W = 1.3
FOOTPRINT = [  # plan polygons the house stands on (no grass)
    [(-9.05, 1.95), (7.55, 1.95), (7.55, 11.05), (-9.05, 11.05)],
    [(-0.55, -0.05), (6.05, -0.05), (6.05, 2.0), (-0.55, 2.0)],
    [(-2.55, 0.65), (-0.5, 0.65), (-0.5, 2.0), (-2.55, 2.0)],
    [(-8.05, 1.2), (-5.75, 1.2), (-5.75, 2.0), (-8.05, 2.0)],
]


# ------------------------------------------------------------------ helpers

def curve(a, b, bulge, n=14):
    """Points from a to b (plan) bowed sideways by bulge (metres, + to the right of a->b)."""
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    nx, ny = dy / length, -dx / length
    return [(ax + dx * t + nx * bulge * math.sin(math.pi * t), ay + dy * t + ny * bulge * math.sin(math.pi * t))
            for t in (i / n for i in range(n + 1))]


def inside(poly, x, y):
    hit = False
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            hit = not hit
    return hit


def setp(n, name, value):
    """Set a node setting that is a property in some Blender versions and an input in others."""
    if name in getattr(n, "inputs", {}):
        n.inputs[name].default_value = value
        return
    key = name.lower().replace(" ", "_")
    if hasattr(n, key):
        try:
            setattr(n, key, value)
        except (TypeError, AttributeError):
            pass


# BEDS: mulch beds along the front walls, each a plan polygon with a curved front edge.
BEDS = [
    [(-9.75, 2.3)] + curve((-9.75, 0.35), (-2.3, -0.25), 0.45) + [(-2.3, 2.3)],
    [(-0.72, 0.3)] + curve((-0.72, -1.25), (7.9, -0.7), 0.5) + [(7.9, 2.3), (5.9, 2.3), (5.9, 0.3)],
]


# --------------------------------------------------------------- render setup

def reset(size, samples, percent, gpu=True):
    scene = pv.reset("cycles", 16, size, cpu=not gpu)
    if gpu:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.get_devices()
        for device in prefs.devices:
            device.use = device.type == "METAL"
        scene.cycles.device = "GPU"
    scene.render.threads_mode = "AUTO"
    c = scene.cycles
    c.samples = samples
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.012
    c.max_bounces = 8
    c.diffuse_bounces = 4
    c.glossy_bounces = 4
    c.transmission_bounces = 8
    c.transparent_max_bounces = 48
    c.sample_clamp_indirect = 6.0
    c.caustics_reflective = False
    c.caustics_refractive = False
    c.blur_glossy = 1.0
    scene.render.resolution_percentage = percent
    scene.render.use_persistent_data = False
    scene.view_settings.exposure = 0.3
    for look in ("AgX - Medium High Contrast", "Medium High Contrast"):
        try:
            scene.view_settings.look = look
            break
        except TypeError:
            pass
    return scene


def sky(scene, key):
    """The HDRI, turned so its sun sits at SKIES[key]'s azimuth. Returns the sun's direction."""
    name, strength, sun_az = SKIES[key]
    img = bpy.data.images.load(str(parts.TUDOR / "hdri" / f"{name}.hdr"), check_existing=True)
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    lum = px.reshape(h, w, 4)[..., :3].sum(-1)
    row, col = np.unravel_index(int(np.argmax(lum)), lum.shape)
    del px, lum
    # Cycles' equirectangular lookup: u = 0.5 - atan2(d.y, d.x) / 2pi, v = 0.5 + elevation / pi.
    tex_az = (0.5 - (col + 0.5) / w) * math.tau
    elev = ((row + 0.5) / h - 0.5) * math.pi
    turn = tex_az - math.radians(sun_az)
    print(f"sky {name}: sun elevation {math.degrees(elev):.1f} deg")

    world = bpy.data.worlds.new("Sky")
    scene.world = world
    world.use_nodes = True
    tree = world.node_tree
    tree.nodes.clear()
    out = pv.node(tree, "ShaderNodeOutputWorld", (600, 0))
    bg = pv.node(tree, "ShaderNodeBackground", (400, 0))
    env = pv.node(tree, "ShaderNodeTexEnvironment", (100, 0))
    env.image = img
    coords = pv.node(tree, "ShaderNodeTexCoord", (-300, 0))
    mapping = pv.node(tree, "ShaderNodeMapping", (-100, 0))
    mapping.inputs["Rotation"].default_value = (0, 0, turn)
    pv.link(tree, coords.outputs["Generated"], mapping.inputs["Vector"])
    pv.link(tree, mapping.outputs[0], env.inputs[0])
    pv.link(tree, env.outputs[0], bg.inputs[0])
    bg.inputs["Strength"].default_value = strength
    pv.link(tree, bg.outputs[0], out.inputs[0])
    az = math.radians(sun_az)
    return Vector((math.cos(az) * math.cos(elev), math.sin(az) * math.cos(elev), math.sin(elev)))


def compositor(scene):
    """What a real lens and sensor add: bloom on bright highlights, a touch of chromatic dispersion
    and barrel distortion. Corner fall-off and grain are added to the saved file (finish)."""
    scene.use_nodes = True
    tree = scene.node_tree
    tree.nodes.clear()
    rl = tree.nodes.new("CompositorNodeRLayers")
    comp = tree.nodes.new("CompositorNodeComposite")
    glare = tree.nodes.new("CompositorNodeGlare")
    glare.glare_type = "FOG_GLOW"
    for name, value in (("Quality", "HIGH"), ("Threshold", 1.2), ("Strength", 0.25), ("Mix", -0.75),
                        ("Size", 8)):
        setp(glare, name, value)
    try:
        glare.quality = "HIGH"
    except (AttributeError, TypeError):
        pass
    lens = tree.nodes.new("CompositorNodeLensdist")
    setp(lens, "Distort", -0.008)
    setp(lens, "Dispersion", 0.006)
    setp(lens, "Fit", True)
    setp(lens, "use_fit", True)
    links = tree.links
    links.new(rl.outputs["Image"], glare.inputs["Image"])
    links.new(glare.outputs["Image"], lens.inputs["Image"])
    links.new(lens.outputs["Image"], comp.inputs["Image"])


def finish(path, vignette=0.22, grain=0.010, seed=0):
    """Corner fall-off and a fine sensor grain, applied to the saved image."""
    img = bpy.data.images.load(str(path))
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (w / 2) * 1.05)
    fall = 1.0 - vignette * np.clip(r / 1.15, 0, 1) ** 2.4
    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0, grain, (h, w, 1)).astype(np.float32)
    luma = px[..., :3].mean(-1, keepdims=True)
    px[..., :3] = np.clip(px[..., :3] * fall[..., None] + noise * (0.6 + 0.8 * (1 - luma)), 0, 1)
    img.pixels.foreach_set(px.ravel())
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


# ------------------------------------------------------------------ materials

def grass_material():
    """St. Augustine blades: each blade its own green, a few dry ones, darker at the root (the
    thatch shades it), lighter and yellower at the tip, and a little light through the blade."""
    mat, tree, bsdf, out = pv.shell("grass")
    info = pv.node(tree, "ShaderNodeHairInfo", (-1200, 0))
    tone = pv.ramp(tree, info.outputs["Random"],
                   [(0.0, (0.028, 0.05, 0.012)), (0.45, (0.05, 0.085, 0.018)), (0.8, (0.075, 0.105, 0.025)),
                    (0.93, (0.1, 0.11, 0.03)), (0.97, (0.2, 0.16, 0.07))], (-800, 200))
    tip = pv.ramp(tree, info.outputs["Intercept"],
                  [(0.0, (0.25, 0.25, 0.22)), (0.45, (0.85, 0.85, 0.8)), (1.0, (1.25, 1.22, 0.95))], (-800, -100))
    colour = pv.mix_rgb(tree, tone, tip, 1.0, "MULTIPLY", (-400, 100))
    pv.link(tree, colour, bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.55
    bsdf.inputs["Specular IOR Level"].default_value = 0.35
    trans = pv.node(tree, "ShaderNodeBsdfTranslucent", (900, 250))
    pv.link(tree, pv.mix_rgb(tree, colour, (1.1, 1.3, 0.5), 1.0, "MULTIPLY", (600, 300)), trans.inputs["Color"])
    leafy = pv.node(tree, "ShaderNodeMixShader", (1050, 100))
    leafy.inputs[0].default_value = 0.25
    pv.link(tree, bsdf.outputs[0], leafy.inputs[1])
    pv.link(tree, trans.outputs[0], leafy.inputs[2])
    out.location = (1300, 0)
    pv.link(tree, leafy.outputs[0], out.inputs[0])
    return mat


def build_materials():
    pv.build_materials()
    # Stronger relief on brick: the mortar joints read in raking light.
    pv.textured("brick", "medieval_red_brick", 2.0, (0.95, 0.88, 0.85), vary=0.15, normal=1.5, bump=0.9)
    # Cast stone: warmer, darker in the crevices, worn at the arrises.
    pv.textured("stone", "rough_concrete", 1.2, (0.9, 0.83, 0.7), vary=0.14, normal=0.9, wear=0.5,
                grime_amount=0.85)
    pv.textured("concrete", "brushed_concrete", 2.5, (0.9, 0.87, 0.8), vary=0.08, normal=0.6, foot=False,
                grime_amount=0.45)
    pv.textured("asphalt", "asphalt_02", 3.0, (0.75, 0.75, 0.74), normal=0.8, foot=False, grime_amount=0.15)
    pv.textured("lawn", "leafy_grass", 1.6, (0.38, 0.52, 0.28), normal=0.8, foot=False, grime_amount=0.0)
    pv.textured("mulch", "wood_chips", 0.9, (0.45, 0.33, 0.27), normal=1.2, foot=False, grime_amount=0.3)
    # Late-afternoon rooms: lamps on, so the glass shows a faint warm interior behind the reflections.
    pv.plain("interior", (0.06, 0.045, 0.035), 0.9, emission=(1.0, 0.62, 0.32), strength=0.12)
    grass_material()


# ----------------------------------------------------------------------- site

def slab_row(m, x0, x1, y0, y1, step, along="x", top=0.02, gap=0.008, slot_name="concrete", seed=0):
    rnd = random.Random(seed)
    if along == "x":
        n = max(1, round((x1 - x0) / step))
        for i in range(n):
            a = x0 + (x1 - x0) * i / n
            b = x0 + (x1 - x0) * (i + 1) / n
            m.box((a + gap / 2, y0, -0.12), (b - gap / 2, y1, top + rnd.uniform(-0.004, 0.004)), slot_name,
                  rnd.random())
    else:
        n = max(1, round((y1 - y0) / step))
        for i in range(n):
            a = y0 + (y1 - y0) * i / n
            b = y0 + (y1 - y0) * (i + 1) / n
            m.box((x0, a + gap / 2, -0.12), (x1, b - gap / 2, top + rnd.uniform(-0.004, 0.004)), slot_name,
                  rnd.random())


def build_hardscape():
    ground = parts.Mesh()
    s0, s1 = STREET
    # The lot side: textured lawn where the grass strands are, a plain distant green past it.
    far = "far_lawn" if bpy.data.materials.get("far_lawn") else "lawn"
    y_near = LAWN_Y1 + 4
    ground.box((-38, s1 + CURB, -0.3), (38, y_near, 0.0), "lawn")
    ground.box((-38, y_near, -0.3), (38, 140, 0.0), far)
    ground.box((-120, s1 + CURB, -0.3), (-38, 140, 0.0), far)
    ground.box((38, s1 + CURB, -0.3), (120, 140, 0.0), far)
    ground.box((-120, -140, -0.3), (120, s0 - CURB, 0.0), "lawn")                 # across the street
    ground.box((-120, s0, -0.4), (120, s1, -CURB), "asphalt")
    ground.build("terrain")
    curb = parts.Mesh()
    for ya, yb in ((s1, s1 + CURB), (s0 - CURB, s0)):
        curb.box((-120, ya, -0.3), (120, yb, 0.005), "concrete", 0.5)
    curb.build("curbs", bevel=0.02, segments=3)
    far = parts.Mesh()
    far.f([far.v(p) for p in ((-600, -600, -0.45), (600, -600, -0.45), (600, 600, -0.45), (-600, 600, -0.45))],
          "far_lawn" if bpy.data.materials.get("far_lawn") else "lawn")
    far.build("far_ground")
    walks = parts.Mesh()
    slab_row(walks, -60, 60, SIDEWALK[0], SIDEWALK[1], 1.5, "x", seed=1)
    slab_row(walks, -60, 60, s0 - CURB - 3.9, s0 - CURB - 2.5, 1.5, "x", seed=2)   # the far sidewalk
    slab_row(walks, DRIVE[0], DRIVE[1], s1 + CURB, SIDEWALK[0], 1.6, "y", seed=3)
    slab_row(walks, DRIVE[0], DRIVE[1], SIDEWALK[1], DRIVE_END, 3.0, "y", seed=4)
    walks.build("paving_concrete", bevel=0.006)
    walk = parts.flagstone_walk(0.28 - SIDEWALK[1], WALK_W, name="front_walk")
    pv.place(walk, (WALK_X, 0.28, 0.0))


def build_beds():
    m = parts.Mesh()
    edge = parts.Mesh()
    for i, poly in enumerate(BEDS):
        # A low mound of mulch, the edge a steel strip a centimetre proud of the lawn.
        m.prism_xy(poly, -0.05, 0.035, "mulch", i * 0.3)
        path = bed_front(poly)
        for (xa, ya), (xb, yb) in zip(path, path[1:]):
            m_len = math.hypot(xb - xa, yb - ya)
            if m_len < 1e-4:
                continue
            nx, ny = (yb - ya) / m_len * 0.003, -(xb - xa) / m_len * 0.003
            edge.prism([(xa - nx, ya - ny, -0.05), (xb - nx, yb - ny, -0.05), (xb + nx, yb + ny, -0.05),
                        (xa + nx, ya + ny, -0.05)], (0, 0, 0.065), "iron")
    m.build("beds")
    edge.build("bed_edging")


def bed_front(poly):
    """The curved front edge of a bed (the part that meets the lawn)."""
    return poly[1:-1] if poly is BEDS[0] else poly[1:-3]


def lawn_mask(x, y):
    """1 where grass grows, 0 on paving, beds and the house."""
    if y < STREET[1] + CURB + 0.05 or y > LAWN_Y1:
        return 0.0
    if SIDEWALK[0] - 0.03 < y < SIDEWALK[1] + 0.03:
        return 0.0
    if DRIVE[0] - 0.05 < x < DRIVE[1] + 0.05 and y < DRIVE_END + 0.05:
        return 0.0
    if abs(x - WALK_X) < WALK_W / 2 + 0.12 and SIDEWALK[1] < y < 0.4:
        return 0.0
    for poly in BEDS + FOOTPRINT + NO_GRASS:
        if inside(poly, x, y):
            return 0.0
    return 1.0


def build_lawn(camera_xy, strands=260000):
    """St. Augustine grass as hair strands on a grid over the yard and the parkway, densest near the
    camera (one (x, y) point, or a list of them); the lawn texture underneath carries on past it."""
    x0, x1, y0, y1 = -34.0, 34.0, STREET[1] + CURB, LAWN_Y1
    cams = [camera_xy] if isinstance(camera_xy[0], (int, float)) else list(camera_xy)
    step = 0.2
    nx, ny = int((x1 - x0) / step), int((y1 - y0) / step)
    bm = bmesh.new()
    verts = [[bm.verts.new((x0 + i * step, y0 + j * step, 0.004)) for i in range(nx + 1)] for j in range(ny + 1)]
    for j in range(ny):
        for i in range(nx):
            bm.faces.new((verts[j][i], verts[j][i + 1], verts[j + 1][i + 1], verts[j + 1][i]))
    mesh = bpy.data.meshes.new("lawn_grass")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(parts.slot("lawn"))
    mesh.materials.append(parts.slot("grass"))
    uv = mesh.uv_layers.new(name="UVMap")
    uv.data.foreach_set("uv", [c for loop in mesh.loops for c in mesh.vertices[loop.vertex_index].co.xy])
    obj = bpy.data.objects.new("lawn_grass", mesh)
    bpy.context.collection.objects.link(obj)
    density = obj.vertex_groups.new(name="density")
    length = obj.vertex_groups.new(name="length")
    for v in mesh.vertices:
        x, y = v.co.x, v.co.y
        mask = lawn_mask(x, y)
        if mask == 0.0:
            density.add([v.index], 0.0, "REPLACE")
            length.add([v.index], 0.0, "REPLACE")
            continue
        d = min(math.hypot(x - cx, y - cy) for cx, cy in cams)
        near = 1.0 / (1.0 + (d / 14.0) ** 2)
        density.add([v.index], 0.25 + 0.75 * near, "REPLACE")
        # Mown lawn, a little longer at the edges of beds and paving where the mower misses.
        length.add([v.index], 0.85 + 0.15 * pv_noise(x, y), "REPLACE")
    mod = obj.modifiers.new("Grass", "PARTICLE_SYSTEM")
    psys = mod.particle_system
    st = psys.settings
    st.type = "HAIR"
    st.count = strands
    st.hair_length = 0.085
    st.use_advanced_hair = True
    st.emit_from = "FACE"
    st.distribution = "RAND"
    st.use_emit_random = True
    st.factor_random = 0.0
    st.hair_length = 0.085  # sets normal_factor, so it comes after the velocity settings
    st.brownian_factor = 0.0
    st.child_type = "INTERPOLATED"
    st.child_percent = 1
    st.rendered_child_count = 5
    st.child_length = 0.85
    st.child_length_threshold = 0.4
    st.child_radius = 0.04
    # Per-blade randomness, not coherent waves: a lawn's texture is fine-grained.
    st.roughness_1 = 0.03
    st.roughness_1_size = 0.05
    st.roughness_2 = 0.18
    st.roughness_2_size = 1.0
    st.roughness_2_threshold = 0.0
    st.roughness_endpoint = 0.025
    st.roughness_end_shape = 1.0
    st.kink = "NO"
    st.root_radius = 0.0045
    st.tip_radius = 0.0005
    st.radius_scale = 1.0
    st.display_step = 2
    st.render_step = 3
    st.material_slot = "grass"
    psys.vertex_group_density = "density"
    psys.vertex_group_length = "length"
    psys.seed = 5
    # Hair bends a touch toward +x and away from the house, as if mown in one direction.
    st.effector_weights.gravity = 0.0
    return obj


def pv_noise(x, y):
    return 0.5 + 0.5 * math.sin(x * 1.7 + math.sin(y * 0.9) * 2.0) * math.cos(y * 1.3 + x * 0.4)


def model(asset_id):
    """A Poly Haven glTF loaded once into a hidden collection, for instancing."""
    col = bpy.data.collections.get(asset_id)
    if col is not None:
        return col
    col = bpy.data.collections.new(asset_id)
    bpy.context.scene.collection.children.link(col)
    layer = bpy.context.view_layer.layer_collection
    bpy.context.view_layer.active_layer_collection = layer.children[col.name]
    folder = next(d for d in MODEL_DIRS if (d / asset_id).exists())
    bpy.ops.import_scene.gltf(filepath=str(folder / asset_id / f"{asset_id}.gltf"))
    bpy.context.view_layer.active_layer_collection = layer
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in col.all_objects if o.type == "MESH" for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    col["height"] = hi.z - lo.z
    # Instances stand on the model's footprint centre, whatever origin the file has.
    col.instance_offset = ((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z)
    bpy.context.scene.collection.children.unlink(col)
    return col


def instance(asset_id, location, rot_z=0.0, height=None, scale=1.0):
    col = model(asset_id)
    if height is not None:
        scale = height / col["height"]
    obj = bpy.data.objects.new(f"{asset_id}_inst", None)
    obj.instance_type = "COLLECTION"
    obj.instance_collection = col
    obj.location = location
    obj.rotation_euler = (0, 0, rot_z)
    obj.scale = (scale,) * 3
    bpy.context.collection.objects.link(obj)
    return obj


def build_planting():
    rnd = random.Random(21)
    # Clipped boxwood: a row of balls along the main block, a low hedge under the wing window.
    for i, x in enumerate((-9.0, -5.0)):
        pv.place(parts.boxwood((0.8, 0.8, 0.75), seed=10 + i, name=f"bx_main{i}"), (x, 1.05, 0.0))
    pv.place(parts.boxwood((4.6, 0.55, 0.62), shape="hedge", cards=3200, seed=3, name="wing_hedge"),
             (2.75, -0.55, 0.0))
    # Boxwood pair where the walk meets the sidewalk.
    for i, side in enumerate((-1, 1)):
        pv.place(parts.boxwood((0.7, 0.7, 0.62), seed=20 + i, name=f"bx_gate{i}"),
                 (WALK_X + side * (WALK_W / 2 + 0.55), SIDEWALK[1] + 0.7, 0.0))
    # Ferns in the shade by the vestibule and behind the hedge; periwinkle along the bed fronts.
    for x, y, r in ((-2.95, 0.85, 0.4), (-0.35, -0.5, 1.9), (6.6, 1.2, 0.8), (7.4, 0.4, 2.4), (-8.6, 1.0, 1.2)):
        instance("fern_02", (x, y, 0.03), r, height=0.7 + rnd.uniform(-0.1, 0.15))
    for poly in BEDS:
        pts = bed_front(poly)
        for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
            steps = max(1, int(math.hypot(xb - xa, yb - ya) / 0.55))
            for k in range(steps):
                t = (k + rnd.random()) / steps
                x, y = xa + (xb - xa) * t, ya + (yb - ya) * t
                cx = sum(p[0] for p in poly) / len(poly)
                cy = sum(p[1] for p in poly) / len(poly)
                d = math.hypot(cx - x, cy - y)
                x += (cx - x) / d * rnd.uniform(0.25, 0.5)
                y += (cy - y) / d * rnd.uniform(0.25, 0.5)
                instance("periwinkle_plant", (x, y, 0.03), rnd.uniform(0, math.tau), scale=rnd.uniform(0.9, 1.3))
    # Clay pots of fern either side of the door.
    for i, side in enumerate((-1, 1)):
        x = WALK_X + side * 0.95
        instance("planter_pot_clay", (x, 0.25, 0.0), rnd.uniform(0, math.tau), height=0.55)
        instance("fern_02", (x, 0.25, 0.45), rnd.uniform(0, math.tau), height=0.55)
    # Property-line hedges (ligustrum) hide the neighbours' yards.
    y0, y1 = HEDGE_SPAN
    for x, name in ((-21.0, "hedge_l"), (19.5, "hedge_r")):
        h = parts.boxwood((y1 - y0, 1.2, 1.9), shape="hedge", cards=int(730 * (y1 - y0)), seed=len(name), name=name)
        pv.place(h, (x, (y0 + y1) / 2, 0.0), math.pi / 2)


# (x, y), height, spread, seed
OAKS = [((-17.5, -12.8), 11.0, 19.0, 7), ((15.5, -12.8), 10.5, 18.0, 8), ((-21.0, 9.0), 12.5, 18.0, 11),
        ((18.0, 11.0), 12.0, 17.0, 12), ((-5.0, 21.0), 13.5, 20.0, 13), ((9.0, 25.0), 13.0, 19.0, 14),
        ((-12.0, -30.0), 11.0, 18.0, 15), ((10.0, -31.0), 11.5, 18.0, 16)]


def build_trees():
    # The house's own oak is in build_facade (front left). Parkway oaks frame the street; big oaks
    # behind the house and broad trees far off fill the skyline the way old Highland Park reads.
    for i, ((x, y), h, s, seed) in enumerate(OAKS):
        pv.place(parts.live_oak(h, s, seed=seed, leaf_cards=12000, name=f"oak_{i}"), (x, y, 0.0),
                 random.Random(seed).uniform(0, math.tau))
    for i, (x, y) in enumerate(((-12.5, -12.6), (13.0, -11.8), (-2.0, -12.9))):
        pv.place(parts.leaf_litter((7.0, 4.0), 900, seed=30 + i, name=f"litter_{i}"), (x, y, 0.0))
    rnd = random.Random(4)
    for i in range(26):
        side = 1 if i < 16 else -1
        x = rnd.uniform(-75, 75)
        y = side * rnd.uniform(38, 80)
        instance("island_tree_02", (x, y, -0.2), rnd.uniform(0, math.tau), height=rnd.uniform(12, 18))


def neighbours():
    """The house's own buildings, moved into a collection and instanced (mirrored, set back a
    little) on the lots either side, so the street reads as a street. Trees and grounds stay put."""
    scene = bpy.context.scene
    col = bpy.data.collections.new("house")
    scene.collection.children.link(col)
    keep = set()
    for name in ("oak", "litter", "lantern"):
        root = bpy.data.objects.get(name)
        if root is not None:
            keep |= {root, *root.children_recursive}
    for obj in list(scene.collection.objects):
        if obj not in keep:
            col.objects.link(obj)
            scene.collection.objects.unlink(obj)
    for loc, mirror in (((31.0, 1.5, 0.0), True), ((-31.5, 2.5, 0.0), False)):
        inst = bpy.data.objects.new("neighbour", None)
        inst.instance_type = "COLLECTION"
        inst.instance_collection = col
        inst.location = loc
        inst.scale = (-1.0 if mirror else 1.0, 1.0, 1.0)
        scene.collection.objects.link(inst)


def build_site(camera_xy):
    pv.build_facade()
    # The facade's own short walk is replaced by one that reaches the sidewalk.
    old = bpy.data.objects.get("walk")
    if old is not None:
        for o in list(old.children_recursive) + [old]:
            bpy.data.objects.remove(o, do_unlink=True)
    neighbours()
    build_hardscape()
    build_beds()
    build_planting()
    build_trees()
    build_lawn(camera_xy)


# --------------------------------------------------------------------- camera

SHOTS = {
    # name: location, target, lens (mm), f-stop (None = everything sharp), shift_y
    "hero": ((1.2, -19.0, 1.5), (-0.8, 0.0, 1.5), 28, None, 0.16),
    "entry": ((-0.2, -6.2, 1.55), (-1.5, 0.7, 1.45), 50, 2.8, 0.03),
    "street": ((-13.5, -10.9, 1.25), (-1.0, 2.0, 3.0), 28, 8.0, 0.06),
}


def camera(scene, key):
    loc, target, lens, fstop, shift = SHOTS[key]
    data = bpy.data.cameras.get("Photo") or bpy.data.cameras.new("Photo")
    data.lens = lens
    data.sensor_width = 36
    data.sensor_fit = "HORIZONTAL"
    data.clip_start = 0.1
    data.clip_end = 1000
    data.shift_y = shift
    cam = bpy.data.objects.get("Photo") or bpy.data.objects.new("Photo", data)
    if cam.name not in scene.collection.objects:
        scene.collection.objects.link(cam)
    loc, target = Vector(loc), Vector(target)
    d = target - loc
    # Level the camera (verticals stay vertical, as an architectural photographer would) and frame
    # height with the lens shift instead of tilting.
    yaw = math.atan2(d.y, d.x) - math.pi / 2
    cam.location = loc
    cam.rotation_euler = (math.pi / 2, 0.0, yaw)
    data.dof.use_dof = fstop is not None
    if fstop is not None:
        data.dof.aperture_fstop = fstop
        data.dof.focus_distance = d.length
        data.dof.aperture_blades = 7
    scene.camera = cam
    return cam


# ----------------------------------------------------------------------- main

def parse(argv):
    args = {"sky": "golden", "samples": 128, "size": (1600, 900), "percent": 100, "gpu": True,
            "shots": ["hero"]}
    for i, a in enumerate(argv):
        if a == "--sky":
            args["sky"] = argv[i + 1]
        elif a == "--samples":
            args["samples"] = int(argv[i + 1])
        elif a == "--size":
            args["size"] = tuple(int(v) for v in argv[i + 1].split("x"))
        elif a == "--percent":
            args["percent"] = int(argv[i + 1])
        elif a == "--cpu":
            args["gpu"] = False
        elif a == "--shots":
            args["shots"] = argv[i + 1].split(",")
    return args


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    args = parse(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    scene = reset(args["size"], args["samples"], args["percent"], args["gpu"])
    build_materials()
    sky(scene, args["sky"])
    compositor(scene)
    build_site(SHOTS["hero"][0][:2])
    suffix = "" if args["sky"] == "golden" else f"_{args['sky']}"
    for key in args["shots"]:
        camera(scene, key)
        path = OUT / f"photo_{key}{suffix}.png"
        pv.render(scene, path)
        finish(path, seed=len(key))


if __name__ == "__main__":
    main()
