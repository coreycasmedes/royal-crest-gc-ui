"""The Tudor Revival house tour for /preview-3d/: builds the house (the front from the Tudor parts, a
furnished ground floor for the cutaway, a back terrace) on its Highland Park street with the look
from photo.py, keys the scroll camera and renders one frame per step.

Run from the repo root, one Blender process at a time:
  Blender -b --factory-startup --python scripts/tour/tudor/tour_scene.py -- --variant wide --still 0,108 --samples 16 --percent 50
  Blender -b --factory-startup --python scripts/tour/tudor/tour_scene.py -- --variant wide --render
  Blender -b --factory-startup --python scripts/tour/tudor/tour_scene.py -- --variant tall --render
Frames go to .tour-assets/render-tudor/<variant>/frame_NNNN.png; a stopped render picks up from
the first missing frame. Then scripts/tour/encode_frames.sh turns them into the page's WebP sets.

Coordinates are Blender's (z up), in the frame of preview_parts.build_facade: the house fronts
toward -y, the main block's front wall is at y = 2 and its back wall at y = 11.
"""

import math
import pathlib
import random
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import parts  # noqa: E402  (also puts .tour-assets/pylib on sys.path)
import preview_parts as pv  # noqa: E402
import photo  # noqa: E402
import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

RENDER_DIR = parts.ASSETS / "render-tudor"

# Camera stops, one per chapter in src/lib/house-tour.ts (keep the two lists the same length):
# overview, roofing, exterior, interior (cutaway), outdoor (back terrace), quote.
STOPS = [
    ((22.0, -21.0, 12.5), (-1.5, 5.5, 3.2)),
    ((10.5, -7.0, 13.5), (-0.5, 5.0, 7.0)),
    ((-6.5, -7.8, 2.0), (-1.6, 1.2, 2.6)),
    ((2.0, -3.4, 15.5), (-0.8, 6.2, 0.4)),
    ((8.5, 25.5, 4.2), (-1.0, 13.5, 1.4)),
    ((28.0, -2.5, 17.0), (-0.5, 6.0, 3.6)),
]
CUTAWAY_STOP = 3
# Frames in each swoop between stops. The two that move the picture most (roofing to exterior,
# interior to outdoor) get twice as many; a multiple of 36 keeps every old frame a new one.
# The page reads the stop frames from TOUR_STOP_FRAMES in src/lib/house-tour.ts: keep them in step.
SWOOP_FRAMES = (36, 72, 36, 72, 36)
STOP_FRAMES = [sum(SWOOP_FRAMES[:i]) for i in range(len(STOPS))]
FRAME_COUNT = STOP_FRAMES[-1] + 1


def ease_in_out(t):
    """Cubic ease in and out, so the camera slows into each stop within the frames themselves."""
    return 4 * t * t * t if t < 0.5 else 1 - (2 - 2 * t) ** 3 / 2


def stop_position(frame):
    """Where a frame's camera sits along the tour, in stops: 3.5 is halfway from the fourth stop
    to the fifth. Frames bunch up near each stop (the camera eases in and out), so the page can
    play them at an even rate and the end of a swoop is many small steps, not a few big ones."""
    for i, n in enumerate(SWOOP_FRAMES):
        if frame <= STOP_FRAMES[i] + n:
            return i + ease_in_out((frame - STOP_FRAMES[i]) / n)
    return len(STOPS) - 1
# Two frame sets for a full-screen page. The lens shift moves the house clear of the text panel:
# to the right of the left-hand panel on desktop, above the bottom panel on phones.
# angle is the field of view across the longer side.
VARIANTS = {
    "wide": {"size": (1600, 900), "angle": 62, "shift": (-0.15, 0.0)},
    "tall": {"size": (608, 1080), "angle": 68, "shift": (0.0, -0.17)},
}

BASE, PLATE = 0.4, 3.6           # floor level and wall plate (the ground floor is 3.2 m)
MX0, MX1 = -9.0, 7.5             # main block, x
FRONT, BACK = 2.0, 11.0          # main block, outer wall faces
T = 0.36                         # wall thickness
VX0, VX1, VY = -2.5, -0.5, 0.7   # entry vestibule
WX0, WX1 = -0.5, 6.0             # front cross-gabled wing (front face y = 0)
TERRACE = (-4.4, 5.0, BACK + 0.35, 17.6)


# ------------------------------------------------------------------ helpers

def place(root, location, rot_z=0.0):
    return pv.place(root, location, rot_z)


def wall_x(name, x0, x1, y0, y1, z0, z1, holes=(), slot_name="brick", lining=None, bevel=0.004):
    """A wall in the xz plane, y0..y1 thick, with rectangular holes (x0, x1, z0, z1). lining "+y" or
    "-y" adds a 1.5 cm plaster face on that side, cut with the same holes."""
    pieces = parts._cut([[(x0, z0), (x1, z0), (x1, z1), (x0, z1)]], holes)
    m = parts.Mesh()
    for poly in pieces:
        m.prism_xz(poly, y0, y1, slot_name, 0.5)
    if lining:
        ly = (y1, y1 + 0.015) if lining == "+y" else (y0 - 0.015, y0)
        for poly in pieces:
            m.prism_xz(poly, ly[0], ly[1], "plaster", 0.5)
    return m.build(name, bevel=bevel)


def wall_y(name, y0, y1, x0, x1, z0, z1, holes=(), slot_name="brick", lining=None, bevel=0.004):
    """A wall in the yz plane, x0..x1 thick, holes (y0, y1, z0, z1); lining "+x" or "-x"."""
    pieces = parts._cut([[(y0, z0), (y1, z0), (y1, z1), (y0, z1)]], holes)
    m = parts.Mesh()
    for poly in pieces:
        m.prism_yz(poly, x0, x1, slot_name, 0.5)
    if lining:
        lx = (x1, x1 + 0.015) if lining == "+x" else (x0 - 0.015, x0)
        for poly in pieces:
            m.prism_yz(poly, lx[0], lx[1], "plaster", 0.5)
    return m.build(name, bevel=bevel)


def window(name, w, h, at, rot_z=0.0, hero=True, **kw):
    """A leaded casement; in the hero house the room behind is real, so only curtains are added.
    Returns the part and its hole in wall coordinates (along, along, z0, z1)."""
    win = parts.leaded_casement(w, h, interior=False if hero else "curtains", name=name, **kw)
    if hero:
        rnd = random.Random(name)
        m = parts.Mesh()
        parts.curtains(m, -w / 2, w / 2, 0.0, h, win["wall_depth_min"] + 0.12, rnd)
        parts.attach(m.build(f"{name}_curtains"), win)
    place(win, at, rot_z)
    ow = win["opening_width"]
    along = at[0] if abs(math.sin(rot_z)) < 0.5 else at[1]
    return win, (along - ow / 2, along + ow / 2, at[2] - 0.055, at[2] + win["opening_top"])


def instance(asset_id, location, rot_z=0.0, height=None, scale=1.0):
    return photo.instance(asset_id, location, rot_z, height=height, scale=scale)


def light(name, location, energy, colour=(1.0, 0.78, 0.52), size=0.4):
    data = bpy.data.lights.new(name, "POINT")
    data.energy = energy
    data.color = colour
    data.shadow_soft_size = size
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.location = location
    return obj


def table_lamp(name, x, y, z, height=0.62, shade=0.19):
    """A turned brass table lamp with a linen drum shade, lit: a warm bulb inside throws light up
    and down through the open shade, and the linen glows."""
    m = parts.Mesh()
    m.box((x - 0.075, y - 0.075, z), (x + 0.075, y + 0.075, z + 0.03), "brass", 0.4)
    m.box((x - 0.045, y - 0.045, z + 0.03), (x + 0.045, y + 0.045, z + 0.2), "brass", 0.6)
    m.box((x - 0.018, y - 0.018, z + 0.2), (x + 0.018, y + 0.018, z + height * 0.72), "brass", 0.5)
    m.build(f"{name}_base", bevel=0.012)
    bpy.ops.mesh.primitive_cone_add(vertices=40, radius1=shade, radius2=shade * 0.72, depth=shade * 1.3,
                                    end_fill_type="NOTHING", location=(x, y, z + height * 0.72 + shade * 0.25))
    cone = bpy.context.active_object
    cone.name = f"{name}_shade"
    cone.data.materials.append(parts.slot("lampshade"))
    bpy.ops.object.shade_smooth()
    light(f"{name}_bulb", (x, y, z + height * 0.72 + shade * 0.2), 22, (1.0, 0.72, 0.42), 0.03)


BOOK_CLOTH = {"book_red": (0.28, 0.05, 0.04), "book_green": (0.06, 0.13, 0.08), "book_navy": (0.05, 0.07, 0.14),
              "book_tan": (0.45, 0.34, 0.22), "book_black": (0.03, 0.03, 0.03), "book_cream": (0.58, 0.52, 0.42)}


def fill_shelves(name, x, y, rot, z0, seed, scale=1.018):
    """Rows of cloth-bound books on the wooden_bookshelf_worn shelves (shelf heights measured from
    the model), with the odd gap. rot is the bookshelf's, a multiple of 90 degrees."""
    rnd = random.Random(seed)
    m = parts.Mesh()
    c, s_ = round(math.cos(rot)), round(math.sin(rot))
    point = lambda u, v, w: (x + u * c - v * s_, y + u * s_ + v * c, z0 + w)  # noqa: E731
    slots = list(BOOK_CLOTH)
    for shelf, gap in ((0.11, 0.28), (0.39, 0.28), (0.67, 0.29), (0.96, 0.32), (1.28, 0.38), (1.66, 0.4)):
        zb = shelf * scale
        u = -0.62
        while u < 0.6:
            if rnd.random() < 0.07:
                u += rnd.uniform(0.06, 0.18)
                continue
            t = rnd.uniform(0.022, 0.05)
            h = min(gap * scale - 0.035, rnd.uniform(0.17, 0.3))
            d = rnd.uniform(0.15, 0.22)
            a = point(u, -d / 2, zb)
            b = point(min(u + t, 0.62), d / 2, zb + h)
            m.box(tuple(map(min, a, b)), tuple(map(max, a, b)), rnd.choice(slots), rnd.random())
            u += t + 0.002
    m.build(name, bevel=0.002)


def rug_image(name, aspect, palette, seed, size=640):
    """An oriental rug drawn with numpy: guard stripes and a main border with a running motif, a
    lobed centre medallion, corner spandrels, a field of small rosettes, abrash bands, a worn middle
    and knot grain. palette: field, border, ivory, accent, gold (sRGB)."""
    import numpy as np
    rng = np.random.default_rng(seed)
    pal = {k: np.array(v, np.float32) ** 2.2 for k, v in palette.items()}
    h = size
    w = int(size * aspect)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.empty((h, w, 3), np.float32)
    img[:] = pal["field"]
    # Field rosettes on a grid, alternating colours.
    g = h / 17.0
    stagger = ((y // g) % 2) * g / 2
    fx = ((x + stagger) % g) / g - 0.5
    fy = (y % g) / g - 0.5
    cell = ((x + stagger) // g + (y // g)) % 3
    ros = np.abs(fx) + np.abs(fy)
    img[(ros < 0.22) & (cell == 0)] = pal["border"]
    img[(ros < 0.22) & (cell == 1)] = pal["accent"]
    img[(ros < 0.22) & (cell == 2)] = pal["ivory"]
    img[ros < 0.09] = pal["gold"]
    # Medallion and spandrels, lobed diamonds.
    cx, cy = (w - 1) / 2, (h - 1) / 2
    ang = np.arctan2(y - cy, x - cx)
    dia = np.abs(x - cx) / (w * 0.24) + np.abs(y - cy) / (h * 0.3) + 0.025 * np.cos(ang * 16)
    for lim, key in ((1.0, "border"), (0.86, "ivory"), (0.62, "accent"), (0.4, "border"), (0.22, "gold")):
        img[dia < lim] = pal[key]
    for ccx, ccy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        dc = np.abs(x - ccx) / (w * 0.26) + np.abs(y - ccy) / (h * 0.24) + 0.04 * np.cos(np.arctan2(y - ccy, x - ccx) * 10)
        img[dc < 1.0] = pal["border"]
        img[dc < 0.8] = pal["ivory"]
        img[dc < 0.55] = pal["accent"]
    # Borders, measured from the nearest edge in rug heights.
    d = np.minimum(np.minimum(x, w - 1 - x), np.minimum(y, h - 1 - y)) / h
    t = (x + y) / h * 22.0
    motif = (np.abs((t % 1.0) - 0.5) < 0.18) & (np.abs(d - 0.07) < 0.022)
    for lo, hi, key in ((0.0, 0.012, "border"), (0.012, 0.024, "ivory"), (0.024, 0.036, "accent"),
                        (0.036, 0.104, "border"), (0.104, 0.114, "ivory"), (0.114, 0.124, "accent")):
        img[(d >= lo) & (d < hi)] = pal[key]
    img[motif] = pal["gold"]
    img[motif & (np.abs(d - 0.07) < 0.009)] = pal["accent"]
    # Abrash (dye lots in bands), a worn middle, knot grain.
    bands = 1 + 0.07 * np.interp(y / h, np.linspace(0, 1, 9), rng.uniform(-1, 1, 9))
    img *= bands[..., None]
    wear = np.exp(-(((x - cx) / w) ** 2 + ((y - cy) / h) ** 2) / 0.04)[..., None]
    img = img * (1 - 0.2 * wear) + 0.2 * wear * np.array([0.32, 0.27, 0.22], np.float32)
    # Soften the drawing (wool blurs every edge), mute the dyes, then knot grain at two scales.
    for _ in range(2):
        img = (img + np.roll(img, 1, 0) + np.roll(img, -1, 0) + np.roll(img, 1, 1) + np.roll(img, -1, 1)) / 5
    lum = img @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    img = (img * 0.72 + lum[..., None] * 0.28) * 0.88
    grain = rng.normal(1.0, 0.06, (h, w)).astype(np.float32)
    coarse = np.repeat(np.repeat(rng.normal(1.0, 0.05, (h // 3 + 1, w // 3 + 1)), 3, 0), 3, 1)[:h, :w]
    img *= (grain * coarse.astype(np.float32))[..., None]
    image = bpy.data.images.new(name, w, h, alpha=False, float_buffer=True)
    rgba = np.concatenate([np.clip(img, 0, 1), np.ones((h, w, 1), np.float32)], axis=2)
    image.pixels.foreach_set(rgba[::-1].ravel())
    image.pack()
    return image


def rug_material(slot_name, image):
    mat, tree, bsdf, out = pv.shell(slot_name)
    coords = pv.node(tree, "ShaderNodeTexCoord", (-900, 0))
    tex = pv.node(tree, "ShaderNodeTexImage", (-600, 0))
    tex.image = image
    tex.interpolation = "Cubic"
    pv.link(tree, coords.outputs["Generated"], tex.inputs[0])
    pv.link(tree, tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 1.0
    bsdf.inputs["Sheen Weight"].default_value = 0.7
    bsdf.inputs["Sheen Roughness"].default_value = 0.4
    noise = pv.node(tree, "ShaderNodeTexNoise", (300, -400))
    noise.inputs["Scale"].default_value = 400
    b = pv.node(tree, "ShaderNodeBump", (600, -400))
    b.inputs["Strength"].default_value = 0.2
    pv.link(tree, noise.outputs["Fac"], b.inputs["Height"])
    pv.link(tree, b.outputs[0], bsdf.inputs["Normal"])
    return mat


def lampshade_material():
    mat, tree, bsdf, out = pv.shell("lampshade")
    bsdf.inputs["Base Color"].default_value = (0.86, 0.76, 0.58, 1)
    bsdf.inputs["Roughness"].default_value = 0.9
    bsdf.inputs["Emission Color"].default_value = (1.0, 0.74, 0.45, 1)
    bsdf.inputs["Emission Strength"].default_value = 1.2
    trans = pv.node(tree, "ShaderNodeBsdfTranslucent", (900, 250))
    trans.inputs["Color"].default_value = (1.0, 0.82, 0.58, 1)
    mix = pv.node(tree, "ShaderNodeMixShader", (1050, 100))
    mix.inputs[0].default_value = 0.5
    pv.link(tree, bsdf.outputs[0], mix.inputs[1])
    pv.link(tree, trans.outputs[0], mix.inputs[2])
    out.location = (1300, 0)
    pv.link(tree, mix.outputs[0], out.inputs[0])
    return mat


# -------------------------------------------------------------------- house

def build_house():
    """The hero house. Returns the objects that lift away for the cutaway (roofs, gables, ceiling)."""
    cut = []
    m_rise = (BACK - FRONT) / 2 * math.tan(math.radians(50))

    # Front windows and the door (as in preview_parts.build_facade).
    win_a, hole_a = window("win_a", 1.8, 1.55, (-4.3, FRONT, 1.25), lights=3, cames="diamond", transom=True)
    door = parts.tudor_arch_door(1.0, 2.25, T, name="door")
    place(door, ((VX0 + VX1) / 2, VY, BASE))
    dw = door["opening_width"]
    hall_door = (-2.0, -1.0, BASE, BASE + 2.3)
    wall_x("main_front", MX0, -0.5, FRONT, FRONT + T, BASE, PLATE, [hole_a, hall_door], lining="+y")
    wall_x("main_front_r", WX1, MX1, FRONT, FRONT + T, BASE, PLATE, lining="+y")

    # Back wall: French doors to the terrace, a living room window, a kitchen window.
    back = []
    _, h = window("french", 2.4, 2.35, (0.3, BACK, BASE + 0.055), math.pi, lights=4, cames="grid")
    back.append(h)
    _, h = window("win_back_l", 1.8, 1.55, (-6.0, BACK, 1.25), math.pi, lights=3, cames="diamond", transom=True)
    back.append(h)
    _, h = window("win_back_k", 1.6, 1.2, (5.3, BACK, 1.55), math.pi, lights=3, cames="diamond")
    back.append(h)
    # The casement mirrors its hole when turned, so flip each hole about its own centre (symmetric).
    wall_x("main_back", MX0, MX1, BACK - T, BACK, BASE, PLATE, back, lining="-y")

    # End walls, brick to the plate; half-timbered gables above lift with the roof.
    _, h_l = window("win_end_l", 1.6, 1.45, (MX0, 6.5, 1.3), -math.pi / 2, lights=3, cames="diamond")
    _, h_r = window("win_end_r", 1.2, 1.2, (MX1, 8.6, 1.55), math.pi / 2, lights=2, cames="diamond")
    wall_y("end_l", FRONT, BACK, MX0, MX0 + T, BASE, PLATE, [h_l], lining="+x")
    wall_y("end_r", FRONT, BACK, MX1 - T, MX1, BASE, PLATE, [h_r], lining="-x")
    for x, rot, nm in ((MX0, -math.pi / 2, "gable_end_l"), (MX1, math.pi / 2, "gable_end_r")):
        g = parts.half_timber_gable(BACK - FRONT, m_rise, 0.22, pattern="braced", name=nm)
        cut.append(place(g, (x, (FRONT + BACK) / 2, PLATE), rot))

    # Plinth under everything, oak floor inside.
    plinth = parts.Mesh()
    plinth.box((MX0 - 0.04, FRONT - 0.04, 0.0), (MX1 + 0.04, BACK + 0.04, BASE - 0.02), "brick", 0.3)
    plinth.box((WX0 - 0.04, -0.04, 0.0), (WX1 + 0.04, FRONT, BASE - 0.02), "brick", 0.3)
    plinth.box((VX0 - 0.04, VY - 0.04, 0.0), (VX1, FRONT, BASE - 0.02), "brick", 0.3)
    plinth.build("plinth", bevel=0.004)
    floor = parts.Mesh()
    floor.box((MX0 + T, FRONT + T, BASE - 0.03), (MX1 - T, BACK - T, BASE), "floor", 0.5)
    floor.box((WX0 + T, T, BASE - 0.03), (WX1 - T, FRONT + T, BASE), "floor", 0.5)
    floor.box((VX0 + T, VY + T, BASE - 0.03), (VX1 - T, FRONT, BASE), "floor", 0.5)
    floor.build("floor")
    flags = parts.Mesh()
    flags.box((3.07, 6.47, BASE), (MX1 - T, BACK - T, BASE + 0.004), "paving", 0.5)
    flags.build("kitchen_floor", uv_random=False)

    # Roofs and chimney.
    main_roof = parts.steep_roof(MX1 - MX0, BACK - FRONT, 50, ridge="x", name="main_roof")
    cut.append(place(main_roof, ((MX0 + MX1) / 2, (FRONT + BACK) / 2, PLATE)))
    place(parts.tudor_chimney(2.2, 0.75, 11.6, pots=3, eave=PLATE - 0.2, back=1.1, name="chimney"),
          (-6.9, FRONT, 0.0))
    d = 0.55
    t50 = math.tan(math.radians(50))
    cut.append(place(parts.dormer(1.8, 1.45, 55, 50, name="dormer"), (-4.3, FRONT + d, PLATE + d * t50)))
    cut.append(place(parts.dormer(1.8, 1.45, 55, 50, seed=3, name="dormer_back"), (-3.2, BACK - d, PLATE + d * t50),
                     math.pi))
    cut.append(place(parts.dormer(1.5, 1.3, 55, 50, seed=5, name="dormer_back_r"), (4.2, BACK - d, PLATE + d * t50),
                     math.pi))

    # Entry vestibule.
    wall_x("vest_front", VX0, VX1, VY, VY + T, BASE, 3.3,
           [((VX0 + VX1) / 2 - dw / 2, (VX0 + VX1) / 2 + dw / 2, BASE, BASE + door["opening_top"])], lining="+y")
    wall_y("vest_left", VY, FRONT, VX0, VX0 + T, BASE, 3.3, lining="+x")
    wall_y("vest_right", VY, FRONT, VX1 - T, VX1, BASE, 3.3, lining="-x")
    vg = parts.Mesh()
    vrise = (VX1 - VX0) / 2 * math.tan(math.radians(55))
    vg.prism_xz([(VX0, 3.3), (VX1, 3.3), ((VX0 + VX1) / 2, 3.3 + vrise)], VY, VY + T, "brick", 0.4)
    cut.append(vg.build("vest_gable", bevel=0.004))
    vplane = Vector((0, -math.sin(math.radians(50)), math.cos(math.radians(50))))
    vroof = parts.steep_roof(VX1 - VX0, 2.0, 55, ridge="y", eave_overhang=0.2, gable_overhang=0.2, gutters=False,
                             bargeboards="front", clip=[(Vector((0, FRONT - 1.7, PLATE - 3.3)), vplane)],
                             name="vest_roof")
    cut.append(place(vroof, ((VX0 + VX1) / 2, VY + 1.0, 3.3)))

    # Cross-gabled wing: brick to the plate, a jettied close-studded gable above.
    wc = (WX0 + WX1) / 2
    win_b, hole_b = window("win_b", 2.4, 1.6, (wc, 0.0, 1.2), lights=4, cames="diamond", transom=True)
    wall_x("wing_front", WX0, WX1, 0.0, T, BASE, PLATE, [hole_b], lining="+y")
    wall_y("wing_left", 0.0, FRONT + T, WX0, WX0 + T, BASE, PLATE, lining="+x")
    wall_y("wing_right", 0.0, FRONT + T, WX1 - T, WX1, BASE, PLATE, lining="-x")
    place(parts.quoins(PLATE - BASE, name="quoins_r"), (WX1, 0.0, BASE))
    place(parts.quoins(PLATE - BASE, name="quoins_l"), (WX0, 0.0, BASE), rot_z=-math.pi / 2)
    place(parts.string_course(WX1 - WX0 + 0.1, name="water_table"), (wc, 0.0, BASE))
    jetty = 0.18
    span = WX1 - WX0
    pitch = 55
    rise = span / 2 * math.tan(math.radians(pitch))
    gwin = (-0.95, 0.95, 0.75, 1.95)
    cut.append(place(parts.half_timber_gable(span, rise, 0.22, pattern="close_studs", openings=[gwin],
                                             name="wing_gable"), (wc, -jetty, PLATE)))
    win_c = parts.leaded_casement(1.9, 1.2, lights=3, cames="diamond", stone_surround=False, reveal=0.12,
                                  name="win_c")
    cut.append(place(win_c, (wc, -jetty, PLATE + 0.75)))
    joist = parts.Mesh()
    n = int(span / 0.45)
    for k in range(n + 1):
        x = WX0 + 0.15 + k * (span - 0.3) / n
        joist.box((x - 0.07, -jetty - 0.02, PLATE - 0.2), (x + 0.07, 0.0, PLATE - 0.02), "timber", (k * 0.37) % 1)
    cut.append(joist.build("jetty_joists", bevel=0.006))
    wing_roof = parts.steep_roof(span, 5.4, pitch, ridge="y", eave_overhang=0.3, gable_overhang=0.35,
                                 bargeboards="front", clip=[(Vector((0, FRONT - 2.7, 0.0)), vplane)], name="wing_roof")
    cut.append(place(wing_roof, (wc, 2.7 - jetty, PLATE)))
    y_top = FRONT + rise / t50
    for xb, sx, nm in ((WX0, -1, "valley_l"), (WX1, 1, "valley_r")):
        wn = Vector((sx * math.sin(math.radians(pitch)), 0, math.cos(math.radians(pitch))))
        before = set(bpy.data.objects)
        parts.valley_flashing((wc, y_top, PLATE + rise + 0.02), (xb, FRONT, PLATE + 0.02), wn, vplane, name=nm)
        cut.extend(o for o in bpy.data.objects if o not in before and o.parent is None)

    # Downspouts, creeping fig.
    place(parts.downspout(PLATE - 0.3, name="downspout"), (-8.7, FRONT, 0.0))
    place(parts.downspout(PLATE - 0.3, seed=1, name="downspout_bl"), (-8.7, BACK, 0.0), math.pi)
    place(parts.downspout(PLATE - 0.3, seed=2, name="downspout_br"), (7.2, BACK, 0.0), math.pi)
    place(parts.creeping_fig(2.25, 3.4, name="fig_chimney"), (-6.9, FRONT - 0.75 - 0.036, 0.0))
    place(parts.creeping_fig(0.75, 2.6, seed=1, name="fig_chimney_side"), (-8.0 - 0.036, FRONT - 0.38, 0.0),
          rot_z=-math.pi / 2)
    place(parts.creeping_fig(1.4, 2.2, seed=2, name="fig_wing"), (WX1 - 0.8, -0.016, 0.0))
    place(parts.creeping_fig(2.0, 2.4, seed=3, name="fig_back"), (-3.0, BACK + 0.016, 0.0), math.pi)

    # Ceiling (with oak beams over the living room) lifts with the roof.
    ceil = parts.Mesh()
    # Kept thin and inside the wall faces so it never shows through the slates at the eaves.
    ceil.box((MX0 + 0.2, FRONT + 0.2, PLATE), (MX1 - 0.2, BACK - 0.2, PLATE + 0.04), "plaster", 0.5)
    ceil.box((WX0 + 0.2, 0.2, PLATE), (WX1 - 0.2, FRONT + 0.2, PLATE + 0.04), "plaster", 0.5)
    ceil.box((VX0 + 0.05, VY + 0.05, 3.3), (VX1 - 0.05, FRONT + 0.05, 3.42), "plaster", 0.5)
    rnd = random.Random(9)
    for k in range(6):
        x = MX0 + T + 0.6 + k * 1.05
        ceil.box((x - 0.1, FRONT + T, PLATE - 0.24), (x + 0.1, BACK - T, PLATE), "timber", rnd.random())
    ceil.box((-2.8 - 0.12, FRONT + T, PLATE - 0.3), (-2.8 + 0.12, BACK - T, PLATE), "timber", 0.3)
    cut.append(ceil.build("ceiling", bevel=0.006))
    return cut


def build_interior():
    """The ground floor seen in the cutaway: living room with an inglenook-style fireplace, a front
    sitting room in the wing, dining by the French doors, a kitchen at the back right."""
    ins = []   # objects that hang from the ceiling and lift with it
    z0, z1 = BASE, PLATE
    # Partitions (plaster both faces), with wide cased openings.
    wall_y("part_a", FRONT + T, BACK - T, -2.86, -2.74, z0, z1, [(3.6, 5.6, z0, z0 + 2.4), (7.4, 9.6, z0, z0 + 2.4)],
           "plaster")
    wall_y("part_b", 6.4, BACK - T, 2.94, 3.06, z0, z1, [(7.6, 9.2, z0, z0 + 2.3)], "plaster")
    wall_x("part_c", 3.0, MX1 - T, 6.34, 6.46, z0, z1, [(4.1, 5.5, z0, z0 + 2.3)], "plaster")
    # The cut tops of the partitions read as a section, not as white card.
    caps = parts.Mesh()
    for (x0, y0, x1, y1) in ((-2.865, FRONT + T, -2.735, BACK - T), (2.935, 6.4, 3.065, BACK - T),
                             (3.0, 6.335, MX1 - T, 6.465)):
        caps.box((x0, y0, z1), (x1, y1, z1 + 0.006), "section", 0.5)
    caps.build("wall_caps")

    # Fireplace on the chimney wall: a plaster breast, stone surround, sooty firebox, oak mantel.
    fx, fy = -6.9, FRONT + T + 0.015
    fp = parts.Mesh()
    for poly in parts._cut([[(fx - 1.2, z0), (fx + 1.2, z0), (fx + 1.2, z1), (fx - 1.2, z1)]],
                           [(fx - 0.55, fx + 0.55, z0, z0 + 0.9)]):
        fp.prism_xz(poly, fy, fy + 0.5, "plaster", 0.5)
    for poly in parts._cut([[(fx - 0.9, z0), (fx + 0.9, z0), (fx + 0.9, z0 + 1.2), (fx - 0.9, z0 + 1.2)]],
                           [(fx - 0.55, fx + 0.55, z0, z0 + 0.9)]):
        fp.prism_xz(poly, fy + 0.5, fy + 0.56, "stone", 0.4)
    fp.box((fx - 0.55, fy, z0), (fx + 0.55, fy + 0.2, z0 + 0.9), "soot", 0.5)
    fp.box((fx - 1.05, fy + 0.5, z0 + 1.2), (fx + 1.05, fy + 0.76, z0 + 1.3), "timber", 0.6)
    fp.box((fx - 1.1, fy + 0.5, z0), (fx + 1.1, fy + 1.1, z0 + 0.03), "stone", 0.2)
    fp.build("fireplace", bevel=0.005)
    embers = parts.Mesh()
    rnd = random.Random(3)
    for i in range(7):
        x = fx - 0.3 + i * 0.1
        embers.box((x, fy + 0.25, z0), (x + 0.07, fy + 0.4, z0 + 0.04 + rnd.random() * 0.05), "glow", rnd.random())
    embers.build("embers")
    light("fire", (fx, fy + 0.45, z0 + 0.3), 60, (1.0, 0.45, 0.15), 0.25)

    # Living room.
    for slot_name, (x0, y0, x1, y1) in (("rug_living", (-8.3, 3.6, -4.6, 7.4)), ("rug_dining", (-0.6, 7.2, 2.4, 10.0)),
                                        ("rug_sitting", (0.4, 1.0, 4.6, 4.6))):
        rug = parts.Mesh()
        rug.box((x0, y0, z0), (x1, y1, z0 + 0.012), slot_name, 0.5)
        rug.build(slot_name, bevel=0.004)
    instance("Sofa_01", (fx, 6.4, z0), 0.0, height=0.85)
    instance("ArmChair_01", (-8.1, 4.6, z0), -math.pi / 2, height=0.95)
    instance("ArmChair_01", (-5.7, 4.6, z0), math.pi / 2, height=0.95)
    instance("gothic_coffee_table", (fx, 4.9, z0), 0.0, height=0.45)
    instance("wooden_bookshelf_worn", (-8.05, BACK - T - 0.25, z0), math.pi, height=2.1)
    instance("wooden_bookshelf_worn", (-3.95, BACK - T - 0.25, z0), math.pi, height=2.1)
    instance("potted_plant_01", (-3.4, 3.0, z0), 0.4, height=1.3)
    light("living", (-6.0, 6.0, z1 - 0.7), 140)

    # Front sitting room (the wing).
    instance("ArmChair_01", (1.4, 2.8, z0), -2.4, height=0.95)
    instance("ArmChair_01", (3.6, 2.8, z0), 2.4, height=0.95)
    instance("gothic_coffee_table", (2.5, 3.6, z0), 0.0, height=0.45)
    instance("potted_plant_02", (5.1, 0.9, z0), 0.0, height=1.1)
    instance("wooden_bookshelf_worn", (6.85, 4.4, z0), -math.pi / 2, height=2.1)
    light("sitting", (2.5, 3.2, z1 - 0.7), 110)

    # Dining by the French doors.
    instance("WoodenTable_01", (0.9, 8.6, z0), math.pi / 2, height=0.76)
    for k, (x, y, r) in enumerate(((0.3, 7.75, 0.0), (1.5, 7.75, 0.0), (0.3, 9.45, math.pi), (1.5, 9.45, math.pi))):
        instance("dining_chair_02", (x, y, z0), r, height=0.95)
    ins.append(instance("Chandelier_02", (0.9, 8.6, z1 - 1.0), 0.0, height=0.9))
    instance("potted_plant_01", (-2.2, BACK - T - 0.4, z0), 0.0, height=1.4)
    light("dining", (0.9, 8.6, z1 - 1.3), 120)

    # Kitchen: painted cabinets along the back and right walls, a stone-topped island.
    k = parts.Mesh()
    k.box((3.1, BACK - T - 0.62, z0), (MX1 - T, BACK - T, z0 + 0.88), "cabinet", 0.3)
    k.box((MX1 - T - 0.62, 6.5, z0), (MX1 - T, BACK - T - 0.62, z0 + 0.88), "cabinet", 0.6)
    k.box((3.08, BACK - T - 0.65, z0 + 0.88), (MX1 - T, BACK - T, z0 + 0.92), "counter", 0.3)
    k.box((MX1 - T - 0.65, 6.5, z0 + 0.88), (MX1 - T, BACK - T - 0.65, z0 + 0.92), "counter", 0.6)
    k.box((4.3, 7.9, z0), (5.9, 8.75, z0 + 0.88), "cabinet", 0.8)
    k.box((4.22, 7.82, z0 + 0.88), (5.98, 8.83, z0 + 0.93), "counter", 0.8)
    for x in (3.1 + i * 0.6 for i in range(int((MX1 - T - 3.1) / 0.6))):
        k.box((x + 0.01, BACK - T - 0.64, z0 + 0.1), (x + 0.59, BACK - T - 0.62, z0 + 0.82), "cabinet", 0.45)
    k.box((3.1, BACK - T - 0.35, z0 + 1.55), (4.4, BACK - T, z0 + 2.3), "cabinet", 0.2)
    k.box((6.2, BACK - T - 0.35, z0 + 1.55), (MX1 - T, BACK - T, z0 + 2.3), "cabinet", 0.25)
    k.build("kitchen", bevel=0.006)
    pull = parts.Mesh()
    for x in (3.1 + i * 0.6 + 0.3 for i in range(int((MX1 - T - 3.1) / 0.6))):
        pull.box((x - 0.06, BACK - T - 0.66, z0 + 0.72), (x + 0.06, BACK - T - 0.64, z0 + 0.74), "brass", 0.5)
    pull.build("pulls")
    light("kitchen", (5.1, 8.6, z1 - 0.7), 120)
    instance("planter_pot_clay", (5.8, BACK - T - 0.35, z0 + 0.92), 0.0, height=0.3)

    # Lived-in detail: lamps lit, mantel pieces, pictures, books, things on the counters.
    for i, x in enumerate((-8.3, -5.5)):
        instance("side_table_01", (x, 6.55, z0), 0.0, height=0.6)
        table_lamp(f"lamp_living{i}", x, 6.55, z0 + 0.6)
    instance("mantel_clock_01", (fx, fy + 0.62, z0 + 1.3), 0.0, height=0.28)
    for x in (fx - 0.75, fx + 0.75):
        instance("brass_candleholders", (x, fy + 0.62, z0 + 1.3), 0.0, height=0.3)
    instance("ornate_mirror_01", (fx, fy + 0.53, z0 + 1.45), math.pi, height=0.95)
    instance("wicker_basket_01", (fx + 1.0, fy + 0.85, z0), 0.3, height=0.4)
    instance("book_encyclopedia_set_01", (fx - 0.2, 4.9, z0 + 0.45), 0.4, height=0.22)
    instance("vintage_grandfather_clock_01", (-3.2, 6.4, z0), -math.pi / 2, height=2.1)
    instance("Ottoman_01", (2.5, 1.85, z0), 0.0, height=0.42)
    instance("side_table_01", (2.5, 4.35, z0), 0.0, height=0.6)
    table_lamp("lamp_sitting", 2.5, 4.35, z0 + 0.6)
    instance("ClassicConsole_01", (-2.45, 2.9, z0), math.pi / 2, height=0.8)
    instance("ceramic_vase_02", (-2.45, 2.9, z0 + 0.8), 0.0, height=0.35)
    instance("fancy_picture_frame_01", (-2.72, 2.9, z0 + 1.7), math.pi / 2, height=0.7)
    instance("fancy_picture_frame_02", (-4.4, BACK - T - 0.02, z0 + 1.6), 0.0, height=0.6)
    instance("hanging_picture_frame_02", (4.8, FRONT + T + 0.02, z0 + 1.6), math.pi, height=0.5)
    for i, (bx, by, br) in enumerate(((-8.05, BACK - T - 0.25, math.pi), (-3.95, BACK - T - 0.25, math.pi),
                                      (6.85, 4.4, -math.pi / 2))):
        fill_shelves(f"books{i}", bx, by, br, z0, seed=i)
    instance("antique_ceramic_vase_01", (0.9, 8.6, z0 + 0.76), 0.0, height=0.4)
    instance("pot_enamel_01", (6.4, BACK - T - 0.35, z0 + 0.92), 0.0, height=0.18)
    instance("wooden_bowl_01", (5.1, 8.3, z0 + 0.93), 0.0, height=0.12)
    instance("brass_vase_01", (3.6, BACK - T - 0.3, z0 + 0.92), 0.0, height=0.3)
    instance("potted_plant_04", (6.6, 4.9, z0), 0.0, height=0.7)
    return ins


def build_terrace():
    """Flagstone terrace off the French doors, a low brick seat wall, a fire pit and a table."""
    x0, x1, y0, y1 = TERRACE
    ter = parts.flagstone_walk(y1 - y0, x1 - x0, stone=0.65, seed=4, name="terrace")
    place(ter, ((x0 + x1) / 2, y1, 0.0))
    seat = parts.Mesh()
    for a, b in ((x0, -0.6), (1.4, x1)):
        seat.box((a, y1, 0.0), (b, y1 + 0.36, 0.48), "brick", 0.4)
    seat.box((x0 - 0.36, y0 + 1.6, 0.0), (x0, y1 + 0.36, 0.48), "brick", 0.6)
    seat.build("seat_wall", bevel=0.004)
    cap = parts.Mesh()
    for a, b in ((x0 - 0.36, -0.6), (1.4, x1)):
        cap.box((a - 0.03, y1 - 0.03, 0.48), (b + 0.03, y1 + 0.39, 0.54), "stone", 0.5)
    cap.box((x0 - 0.39, y0 + 1.57, 0.48), (x0 + 0.03, y1, 0.54), "stone", 0.7)
    cap.build("seat_coping", bevel=0.008)
    # Steps down from the French doors.
    st = parts.Mesh()
    st.box((-0.9, BACK, 0.0), (1.5, BACK + 0.35, 0.22), "stone", 0.3)
    st.build("back_step", bevel=0.01)
    instance("outdoor_table_chair_set_01", (2.6, 14.4, 0.04), 0.5)
    instance("stone_fire_pit", (-2.0, 15.0, 0.03), 0.0, height=0.45)
    flame = parts.Mesh()
    for i in range(5):
        a = i / 5 * math.tau
        flame.box((-2.0 + 0.12 * math.cos(a) - 0.04, 15.0 + 0.12 * math.sin(a) - 0.04, 0.3),
                  (-2.0 + 0.12 * math.cos(a) + 0.04, 15.0 + 0.12 * math.sin(a) + 0.04, 0.36), "glow", i / 5)
    flame.build("fire_pit_embers")
    light("fire_pit", (-2.0, 15.0, 0.6), 80, (1.0, 0.5, 0.18), 0.3)
    for x in (-1.4, 2.0):
        instance("planter_pot_clay", (x, BACK + 0.55, 0.04), 0.3 * x, height=0.6)
        instance("fern_02", (x, BACK + 0.55, 0.5), x, height=0.6)
    for i, (x, y) in enumerate(((x0 + 0.5, y1 - 0.6), (x1 - 0.5, y1 - 0.6))):
        place(parts.boxwood((0.8, 0.8, 0.75), seed=40 + i, name=f"bx_terrace{i}"), (x, y, 0.04))
    place(parts.gas_lantern("post", name="lantern_back"), (x1 - 0.4, y0 + 0.6, 0.04))
    # A low hedge closes the back of the lot.
    h = parts.boxwood((40.5, 1.2, 2.0), shape="hedge", cards=30000, seed=7, name="hedge_back")
    place(h, (-0.75, 36.0, 0.0))
    photo.NO_GRASS.append([(x0 - 0.45, y0 - 0.4), (x1 + 0.1, y0 - 0.4), (x1 + 0.1, y1 + 0.45), (x0 - 0.45, y1 + 0.45)])


def build_front_grounds():
    """The bits of build_facade that are not the house: boxwood, the post lantern, the yard oak."""
    for i, (x, y, sz) in enumerate(((VX0 - 0.7, VY - 0.9, 0.85), (VX1 + 0.4, VY - 0.9, 0.75), (-6.0, 1.2, 0.95),
                                    (WX1 - 0.5, -0.9, 0.85), (WX0 + 0.6, -0.9, 0.8))):
        place(parts.boxwood((sz, sz, sz * 0.9), seed=i, name=f"box{i}"), (x, y, 0.0))
    place(parts.gas_lantern("post", name="lantern"), (-0.2, -6.6, 0.0))
    place(parts.live_oak(8.5, 15.0, seed=4, name="oak"), (-15.5, -5.0, 0.0))
    place(parts.leaf_litter((9.0, 9.0), 2500, seed=1, name="litter"), (-14.0, -4.0, 0.0))


def build_clutter():
    """What a lived-in house has outside: the AC condenser on its pad by the drive, the electric
    meter, a hose reel and bib, a wall mailbox, a coir doormat and cast-iron foundation vents."""
    # AC condenser: a louvered square box with a fan grille on top, on a concrete pad.
    ax, ay, a = 8.12, 9.3, 0.37
    ac = parts.Mesh()
    ac.box((ax - 0.46, ay - 0.46, 0.0), (ax + 0.46, ay + 0.46, 0.08), "concrete", 0.4)
    ac.box((ax - a + 0.02, ay - a + 0.02, 0.1), (ax + a - 0.02, ay + a - 0.02, 0.8), "condenser_fins", 0.2)
    for sx in (-1, 1):
        for sy in (-1, 1):
            ac.box((ax + sx * a - 0.03 * (sx > 0), ay + sy * a - 0.03 * (sy > 0), 0.08),
                   (ax + sx * a + 0.03 * (sx < 0), ay + sy * a + 0.03 * (sy < 0), 0.84), "condenser", 0.1)
    for k in range(22):
        z = 0.14 + k * 0.03
        ac.box((ax - a, ay - a, z), (ax + a, ay - a + 0.012, z + 0.012), "condenser", 0.3)
        ac.box((ax - a, ay + a - 0.012, z), (ax + a, ay + a, z + 0.012), "condenser", 0.3)
        ac.box((ax + a - 0.012, ay - a, z), (ax + a, ay + a, z + 0.012), "condenser", 0.3)
    ac.box((ax - a, ay - a, 0.08), (ax + a, ay + a, 0.13), "condenser", 0.5)
    ac.box((ax - a, ay - a, 0.8), (ax + a, ay + a, 0.84), "condenser", 0.5)
    ac.cylinder((ax, ay, 0.84), 0.015, 0.3, "iron", 0.2, segments=24)
    for k in range(5):
        ac.cylinder((ax, ay, 0.855), 0.006, 0.06 + k * 0.055, "condenser_fins", 0.1, segments=24, cap=False)
    ac.box((ax - 0.04, ay - 0.04, 0.855), (ax + 0.04, ay + 0.04, 0.875), "iron", 0.3)
    # Refrigerant lines and the disconnect box on the wall behind it.
    ac.box((MX1, ay - 0.25, 0.3), (MX1 + 0.04, ay - 0.21, 0.75), "iron", 0.6)
    ac.box((MX1, ay - 0.25, 0.3), (ax - a, ay - 0.21, 0.34), "iron", 0.6)
    ac.box((MX1, ay + 0.1, 0.85), (MX1 + 0.1, ay + 0.34, 1.15), "condenser", 0.7)
    ac.build("ac_condenser", bevel=0.004)

    # Electric meter on the drive side, near the front: a grey can with a glass dome.
    mx, my = MX1, 3.4
    met = parts.Mesh()
    met.box((mx, my - 0.17, 1.15), (mx + 0.12, my + 0.17, 1.6), "condenser", 0.8)
    met.cylinder((mx + 0.12, my, 1.4), 0.1, 0.09, "glass", 0.0, segments=20, axis="x")
    met.box((mx, my - 0.03, 0.4), (mx + 0.05, my + 0.03, 1.15), "iron", 0.4)
    met.build("electric_meter", bevel=0.006)

    # Hose bib and reel on the same wall, toward the back.
    instance("garden_hose_wall_mounted_01", (MX1 + 0.01, 6.0, 0.95), math.pi / 2)
    bib = parts.Mesh()
    bib.cylinder((MX1, 6.0, 0.45), 0.08, 0.018, "brass", 0.1, axis="x")
    bib.build("hose_bib")

    # Wall mailbox beside the vestibule, with a brass house number plate.
    mb = parts.Mesh()
    bx, by = -3.0, FRONT
    mb.box((bx - 0.17, by - 0.1, 1.2), (bx + 0.17, by, 1.52), "mailbox", 0.2)
    mb.box((bx - 0.185, by - 0.12, 1.5), (bx + 0.185, by + 0.0, 1.535), "mailbox", 0.4)
    mb.box((bx - 0.11, by - 0.104, 1.3), (bx + 0.11, by - 0.098, 1.38), "brass", 0.2)
    mb.build("mailbox", bevel=0.004)

    # Coir doormat on the stone step at the front door.
    mat = parts.Mesh()
    cx = (VX0 + VX1) / 2
    mat.box((cx - 0.42, VY - 0.37, BASE), (cx + 0.42, VY - 0.03, BASE + 0.016), "coir", 0.3)
    mat.build("doormat", bevel=0.004)

    # Cast-iron foundation vents in the plinth.
    vents = parts.Mesh()
    for x, y, along in ((-4.9, FRONT - 0.045, "x"), (-8.5, FRONT - 0.045, "x"), (1.2, -0.045, "x"),
                        (4.8, -0.045, "x"), (MX1 + 0.045, 4.6, "y"), (MX1 + 0.045, 7.4, "y"),
                        (-6.6, BACK + 0.045, "x"), (4.0, BACK + 0.045, "x")):
        for k in range(5):
            z = 0.12 + k * 0.03
            if along == "x":
                vents.box((x - 0.2, y - 0.012, z), (x + 0.2, y + 0.012, z + 0.014), "iron", 0.2)
            else:
                vents.box((x - 0.012, y - 0.2, z), (x + 0.012, y + 0.2, z + 0.014), "iron", 0.2)
        if along == "x":
            vents.box((x - 0.21, y - 0.004, 0.1), (x + 0.21, y + 0.03, 0.28), "soot", 0.0)
        else:
            vents.box((x - 0.03, y - 0.21, 0.1), (x + 0.004, y + 0.21, 0.28), "soot", 0.0)
    vents.build("foundation_vents", bevel=0.002)

    # A watering can left by the terrace planters.
    instance("watering_can_metal_01", (2.55, BACK + 0.7, 0.04), 2.2)


def weather(slot_name, macro=0.12, streaks=0.2, scale=0.35):
    """Weathering on top of a material: broad, uneven tone over the whole wall so the texture never
    reads as a repeat, and faint vertical rain streaks."""
    mat = bpy.data.materials.get(slot_name)
    if mat is None:
        return
    tree = mat.node_tree
    bsdf = next(n for n in tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    base = bsdf.inputs["Base Color"]
    if not base.links:
        return
    colour = base.links[0].from_socket
    geo = pv.node(tree, "ShaderNodeNewGeometry", (-900, 1400))
    big = pv.node(tree, "ShaderNodeTexNoise", (-700, 1400))
    big.inputs["Scale"].default_value = scale
    big.inputs["Detail"].default_value = 3.0
    pv.link(tree, geo.outputs["Position"], big.inputs["Vector"])
    tone = pv.math_node(tree, "MULTIPLY_ADD", big.outputs["Fac"], macro * 2, 1 - macro)
    grey = pv.node(tree, "ShaderNodeCombineColor", (-500, 1400))
    for i in range(3):
        pv.link(tree, tone, grey.inputs[i])
    out = pv.mix_rgb(tree, colour, grey.outputs[0], 1.0, "MULTIPLY", (-300, 1400))
    if streaks:
        stretch = pv.node(tree, "ShaderNodeVectorMath", (-700, 1700))
        stretch.operation = "MULTIPLY"
        stretch.inputs[1].default_value = (9.0, 9.0, 0.45)
        pv.link(tree, geo.outputs["Position"], stretch.inputs[0])
        rain = pv.node(tree, "ShaderNodeTexNoise", (-500, 1700))
        rain.inputs["Scale"].default_value = 1.0
        rain.inputs["Detail"].default_value = 2.0
        pv.link(tree, stretch.outputs[0], rain.inputs["Vector"])
        mask = pv.math_node(tree, "MULTIPLY", pv.math_node(tree, "SUBTRACT", rain.outputs["Fac"], 0.52), 5.0, clamp=True)
        out = pv.mix_rgb(tree, out, (0.55, 0.52, 0.47), pv.math_node(tree, "MULTIPLY", mask, streaks), "MULTIPLY",
                         (-100, 1600))
    pv.link(tree, out, base)


def lawn_tone(slot_name, stripes=0.07):
    """A lawn is never one green: broad lusher and drier patches (dry ones yellow toward straw),
    smaller-scale tone, and faint mowing stripes, the bands a mower leaves running parallel to the
    street. On both the grass blades and the ground under them, so they agree where blades thin out."""
    mat = bpy.data.materials.get(slot_name)
    if mat is None:
        return
    tree = mat.node_tree
    bsdf = next(n for n in tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    base = bsdf.inputs["Base Color"]
    if not base.links:
        return
    colour = base.links[0].from_socket
    geo = pv.node(tree, "ShaderNodeNewGeometry", (-1300, 2000))
    xyz = pv.node(tree, "ShaderNodeSeparateXYZ", (-1100, 2200))
    pv.link(tree, geo.outputs["Position"], xyz.inputs[0])
    broad = pv.node(tree, "ShaderNodeTexNoise", (-1100, 2000))
    broad.inputs["Scale"].default_value = 0.06
    broad.inputs["Detail"].default_value = 4.0
    broad.inputs["Roughness"].default_value = 0.6
    pv.link(tree, geo.outputs["Position"], broad.inputs["Vector"])
    fine = pv.node(tree, "ShaderNodeTexNoise", (-1100, 1800))
    fine.inputs["Scale"].default_value = 0.45
    fine.inputs["Detail"].default_value = 2.0
    pv.link(tree, geo.outputs["Position"], fine.inputs["Vector"])
    # Stripes: a smoothed square wave 0.9 m a band across y.
    wave = pv.math_node(tree, "SINE", pv.math_node(tree, "MULTIPLY", xyz.outputs["Y"], math.pi / 0.9))
    band = pv.math_node(tree, "MULTIPLY_ADD", wave, 2.5, 0.5, clamp=True)
    stripe = pv.math_node(tree, "MULTIPLY_ADD", band, 2 * stripes, 1 - stripes)
    lush = pv.math_node(tree, "MULTIPLY_ADD", broad.outputs["Fac"], -0.5, 1.25)    # lusher where low
    grain = pv.math_node(tree, "MULTIPLY_ADD", fine.outputs["Fac"], 0.24, 0.88)
    tone = pv.math_node(tree, "MULTIPLY", pv.math_node(tree, "MULTIPLY", stripe, lush), grain)
    grey = pv.node(tree, "ShaderNodeCombineColor", (-500, 2000))
    for i in range(3):
        pv.link(tree, tone, grey.inputs[i])
    out = pv.mix_rgb(tree, colour, grey.outputs[0], 1.0, "MULTIPLY", (-300, 2000))
    dry = pv.math_node(tree, "MULTIPLY", pv.math_node(tree, "SUBTRACT", broad.outputs["Fac"], 0.53), 6.0,
                       clamp=True)
    straw = pv.mix_rgb(tree, out, (1.9, 1.45, 0.75), 1.0, "MULTIPLY", (-100, 2100))
    out = pv.mix_rgb(tree, out, straw, pv.math_node(tree, "MULTIPLY", dry, 0.55), "MIX", (100, 2000))
    pv.link(tree, out, base)


def neighbours():
    """The houses next door: the plain test facade (rooms are dim boxes) built once into a hidden
    collection and instanced, mirrored and set back a little, on the lots either side."""
    scene = bpy.context.scene
    col = bpy.data.collections.new("neighbour_house")
    scene.collection.children.link(col)
    layer = bpy.context.view_layer.layer_collection
    bpy.context.view_layer.active_layer_collection = layer.children[col.name]
    pv.build_facade()
    bpy.context.view_layer.active_layer_collection = layer
    drop = set()
    for obj in col.objects:
        if obj.parent is None and obj.name.split(".")[0] in ("oak", "litter", "lantern", "walk"):
            drop |= {obj, *obj.children_recursive}
    for o in drop:
        bpy.data.objects.remove(o, do_unlink=True)
    scene.collection.children.unlink(col)
    for loc, mirror in (((31.0, 1.5, 0.0), True), ((-31.5, 2.5, 0.0), False)):
        inst = bpy.data.objects.new("neighbour", None)
        inst.instance_type = "COLLECTION"
        inst.instance_collection = col
        inst.location = loc
        inst.scale = (-1.0 if mirror else 1.0, 1.0, 1.0)
        scene.collection.objects.link(inst)


def far_trees():
    """A deep ring of live oaks (three built ones, instanced) so no bare horizon shows from the high
    stops and the neighbourhood reads as old Highland Park."""
    scene = bpy.context.scene
    layer = bpy.context.view_layer.layer_collection
    variants = []
    for k in range(3):
        col = bpy.data.collections.new(f"far_oak_{k}")
        scene.collection.children.link(col)
        bpy.context.view_layer.active_layer_collection = layer.children[col.name]
        parts.live_oak(11.0, 17.0, seed=60 + k, leaf_cards=10000, name=f"far_oak_{k}")
        bpy.context.view_layer.active_layer_collection = layer
        scene.collection.children.unlink(col)
        variants.append(col)
    rnd = random.Random(12)
    for i in range(150):
        a = rnd.uniform(0, math.tau)
        r = rnd.uniform(42, 140)
        x, y = math.cos(a) * r, 8 + math.sin(a) * r
        if -27 < y < -12:   # keep the street clear
            continue
        inst = bpy.data.objects.new("far_oak", None)
        inst.instance_type = "COLLECTION"
        inst.instance_collection = rnd.choice(variants)
        inst.location = (x, y, -0.2)
        inst.rotation_euler = (0, 0, rnd.uniform(0, math.tau))
        inst.scale = (rnd.uniform(0.9, 1.35),) * 3
        scene.collection.objects.link(inst)


def build_materials():
    photo.build_materials()
    # Far ground reads as distant lawn and shade, not the tan of a grass texture seen edge-on.
    pv.plain("far_lawn", (0.05, 0.07, 0.025), 0.95, bump=0.2)
    pv.textured("plaster", "white_stucco", 1.5, (0.84, 0.78, 0.66), vary=0.03, normal=0.25, grime_amount=0.3,
                foot=False)
    pv.plain("section", (0.085, 0.072, 0.06), 0.9, bump=0.3)
    for slot_name, colour in BOOK_CLOTH.items():
        pv.plain(slot_name, colour, 0.7, vary=0.25)
    lampshade_material()
    rug_material("rug_living", rug_image("rug_living", 3.7 / 3.8, {
        "field": (0.55, 0.12, 0.09), "border": (0.12, 0.14, 0.24), "ivory": (0.82, 0.74, 0.6),
        "accent": (0.3, 0.42, 0.5), "gold": (0.78, 0.58, 0.28)}, seed=1))
    rug_material("rug_dining", rug_image("rug_dining", 3.0 / 2.8, {
        "field": (0.62, 0.2, 0.12), "border": (0.2, 0.16, 0.24), "ivory": (0.85, 0.78, 0.64),
        "accent": (0.42, 0.48, 0.36), "gold": (0.8, 0.62, 0.32)}, seed=2))
    rug_material("rug_sitting", rug_image("rug_sitting", 4.2 / 3.6, {
        "field": (0.16, 0.2, 0.32), "border": (0.5, 0.12, 0.1), "ivory": (0.84, 0.77, 0.62),
        "accent": (0.66, 0.45, 0.24), "gold": (0.8, 0.66, 0.4)}, seed=3))
    pv.plain("soot", (0.02, 0.018, 0.016), 0.95)
    pv.plain("cabinet", (0.12, 0.17, 0.13), 0.45, vary=0.04)
    pv.plain("brass", (0.75, 0.55, 0.25), 0.3, metallic=1.0)
    # The oak floor and the counter use textures from the main tour's set.
    tex = pv.TEX
    pv.TEX = parts.ASSETS / "textures"
    try:
        pv.textured("floor", "oak_wood_planks", 2.0, (0.56, 0.46, 0.38), vary=0.1, normal=0.6, foot=False,
                    grime_amount=0.3)
        pv.textured("counter", "marble_01", 1.0, (0.95, 0.94, 0.9), normal=0.3, foot=False, grime_amount=0.1)
    finally:
        pv.TEX = tex
    pv.plain("glow", (1.0, 0.5, 0.2), 0.5, emission=(1.0, 0.42, 0.12), strength=8.0)
    pv.plain("condenser", (0.36, 0.37, 0.35), 0.45, vary=0.05, bump=0.15)
    pv.plain("condenser_fins", (0.05, 0.055, 0.055), 0.6)
    pv.plain("mailbox", (0.025, 0.027, 0.026), 0.35, bump=0.1)
    pv.plain("coir", (0.32, 0.2, 0.1), 0.95, vary=0.1, bump=0.9)
    weather("brick", macro=0.14, streaks=0.18)
    weather("stucco", macro=0.06, streaks=0.25, scale=0.6)
    weather("stone", macro=0.08, streaks=0.2)
    weather("timber", macro=0.1, streaks=0.0)
    lawn_tone("grass")
    lawn_tone("lawn")


# ------------------------------------------------------------------- cutaway

def fade_copy(mat, cache):
    """A copy of mat whose surface mixes to transparent by a keyed Fade value (1 = solid)."""
    if mat is None:
        return None, None
    if mat.name in cache:
        return cache[mat.name]
    copy = mat.copy()
    copy.name = f"{mat.name}_cut"
    tree = copy.node_tree
    out = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL")
    src = out.inputs["Surface"].links[0].from_socket
    mix = tree.nodes.new("ShaderNodeMixShader")
    clear = tree.nodes.new("ShaderNodeBsdfTransparent")
    value = tree.nodes.new("ShaderNodeValue")
    value.name = "Fade"
    value.outputs[0].default_value = 1.0
    tree.links.new(value.outputs[0], mix.inputs[0])
    tree.links.new(clear.outputs[0], mix.inputs[1])
    tree.links.new(src, mix.inputs[2])
    tree.links.new(mix.outputs[0], out.inputs["Surface"])
    cache[mat.name] = (copy, value)
    return copy, value


def make_cutaway(roots):
    cut = bpy.data.objects.new("Cutaway", None)
    bpy.context.scene.collection.objects.link(cut)
    for obj in roots:
        world = obj.matrix_world.copy()
        obj.parent = cut
        obj.matrix_world = world
    cache, values = {}, []
    for obj in cut.children_recursive:
        if obj.type != "MESH":
            continue
        for slot_ in obj.material_slots:
            copy, value = fade_copy(slot_.material, cache)
            if copy is not None:
                slot_.link = "OBJECT"
                slot_.material = copy
    values = [v for _, v in cache.values()]
    return cut, values


# -------------------------------------------------------------------- camera

def catmull_rom_centripetal(points, t):
    """Same curve as three.js CatmullRomCurve3(points, false, 'centripetal').getPoint(t)."""
    count = len(points)
    p = (count - 1) * t
    index = math.floor(p)
    weight = p - index
    if weight == 0 and index == count - 1:
        index = count - 2
        weight = 1
    p1, p2 = points[index], points[index + 1]
    p0 = points[index - 1] if index > 0 else 2 * points[0] - points[1]
    p3 = points[index + 2] if index + 2 < count else 2 * points[count - 1] - points[count - 2]
    dt0 = (p0 - p1).length_squared ** 0.25
    dt1 = (p1 - p2).length_squared ** 0.25
    dt2 = (p2 - p3).length_squared ** 0.25
    if dt1 < 1e-4:
        dt1 = 1.0
    if dt0 < 1e-4:
        dt0 = dt1
    if dt2 < 1e-4:
        dt2 = dt1
    result = Vector()
    for axis in range(3):
        x0, x1, x2, x3 = p0[axis], p1[axis], p2[axis], p3[axis]
        t1 = ((x1 - x0) / dt0 - (x2 - x0) / (dt0 + dt1) + (x2 - x1) / dt1) * dt1
        t2 = ((x2 - x1) / dt1 - (x3 - x1) / (dt1 + dt2) + (x3 - x2) / dt2) * dt1
        c2 = -3 * x1 + 3 * x2 - 2 * t1 - t2
        c3 = 2 * x1 - 2 * x2 + t1 + t2
        w = weight
        result[axis] = x1 + t1 * w + c2 * w * w + c3 * w * w * w
    return result


def build_camera(scene, cut, fade_values, variant):
    data = bpy.data.cameras.new("Camera")
    data.angle = math.radians(variant["angle"])
    data.shift_x, data.shift_y = variant["shift"]
    scene.render.resolution_x, scene.render.resolution_y = variant["size"]
    data.clip_start = 0.1
    data.clip_end = 1000
    camera = bpy.data.objects.new("Camera", data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    target = bpy.data.objects.new("Target", None)
    scene.collection.objects.link(target)
    track = camera.constraints.new("TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    positions = [Vector(p) for p, _ in STOPS]
    targets = [Vector(t) for _, t in STOPS]
    lifted = [o for o in cut.children_recursive]
    for frame in range(FRAME_COUNT):
        position = stop_position(frame)
        u = position / (len(STOPS) - 1)
        camera.location = catmull_rom_centripetal(positions, u)
        target.location = catmull_rom_centripetal(targets, u)
        camera.keyframe_insert("location", frame=frame)
        target.keyframe_insert("location", frame=frame)
        offset = position - CUTAWAY_STOP
        if offset <= 0:
            t = min(1.0, max(0.0, 1 + offset * 1.6))
        else:
            # On the way out the camera drops past the back slope, so the roof stays up until it
            # is clear of the eave (about 0.45 of the swoop) and settles before the terrace stop.
            t = min(1.0, max(0.0, 1 - (offset - 0.45) / 0.45))
        lift = t * t * (3 - 2 * t)
        opacity = min(1.0, max(0.0, 1 - lift / 0.6))
        cut.location = (0, 0, lift * 14)
        cut.keyframe_insert("location", frame=frame)
        for value in fade_values:
            value.outputs[0].default_value = opacity
            value.outputs[0].keyframe_insert("default_value", frame=frame)
        for obj in lifted:
            obj.hide_render = opacity <= 0
            obj.keyframe_insert("hide_render", frame=frame)
    for obj in (camera, target, cut):
        action = obj.animation_data.action
        for curve in getattr(action, "fcurves", []):
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"


def stop_ground_points():
    """Where each stop's camera looks along the ground: the grass is densest there."""
    pts = []
    for (cx, cy, cz), (tx, ty, tz) in STOPS:
        pts.append(((cx * 2 + tx) / 3, (cy * 2 + ty) / 3))
    return pts


# ----------------------------------------------------------------------- main

def cloud_backplate(scene, plate_key="clouds", extra_turn=0.0):
    """Keeps the sky's sunlight but shows a cloudy sky behind the house: camera rays see the cloud
    HDRI, everything else is lit by the clear one. Turned so its sun sits where the clear one's does."""
    import numpy as np
    name, strength, sun_az = photo.SKIES[plate_key]
    img = bpy.data.images.load(str(parts.TUDOR / "hdri" / f"{name}.hdr"), check_existing=True)
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    lum = px.reshape(h, w, 4)[..., :3].sum(-1)
    col = int(np.unravel_index(int(np.argmax(lum)), lum.shape)[1])
    del px, lum
    turn = (0.5 - (col + 0.5) / w) * math.tau - math.radians(sun_az + extra_turn)
    tree = scene.world.node_tree
    out = next(n for n in tree.nodes if n.bl_idname == "ShaderNodeOutputWorld")
    lit = out.inputs[0].links[0].from_socket
    coords = pv.node(tree, "ShaderNodeTexCoord", (-300, -300))
    mapping = pv.node(tree, "ShaderNodeMapping", (-100, -300))
    mapping.inputs["Rotation"].default_value = (0, 0, turn)
    env = pv.node(tree, "ShaderNodeTexEnvironment", (100, -300))
    env.image = img
    bg = pv.node(tree, "ShaderNodeBackground", (400, -300))
    bg.inputs["Strength"].default_value = strength
    path = pv.node(tree, "ShaderNodeLightPath", (400, 300))
    mix = pv.node(tree, "ShaderNodeMixShader", (500, 0))
    pv.link(tree, coords.outputs["Generated"], mapping.inputs["Vector"])
    pv.link(tree, mapping.outputs[0], env.inputs[0])
    pv.link(tree, env.outputs[0], bg.inputs[0])
    pv.link(tree, path.outputs["Is Camera Ray"], mix.inputs[0])
    pv.link(tree, lit, mix.inputs[1])
    pv.link(tree, bg.outputs[0], mix.inputs[2])
    pv.link(tree, mix.outputs[0], out.inputs[0])
    return name


def atmosphere(scene, sky_name, haze=0.12, start=50.0, look="AgX - Medium High Contrast", exposure=0.55):
    """A photographic grade: a gentler tone curve, so shade holds detail instead of going black,
    and aerial haze from the mist pass, so things far off fade toward the colour of the horizon."""
    import numpy as np
    scene.view_settings.look = look
    scene.view_settings.exposure = exposure
    scene.view_layers[0].use_pass_mist = True
    mist = scene.world.mist_settings
    mist.start, mist.depth, mist.falloff = start, 220.0, "LINEAR"

    # The haze colour: the sky's average just above the horizon (2 to 9 degrees up).
    img = bpy.data.images[f"{sky_name}.hdr"]
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    band = px.reshape(h, w, 4)[int(h * (0.5 + 2 / 180)):int(h * (0.5 + 9 / 180)), :, :3]
    colour = band.reshape(-1, 3).mean(0)
    del px, band

    tree = scene.node_tree
    rl = next(n for n in tree.nodes if n.bl_idname == "CompositorNodeRLayers")
    glare = next(n for n in tree.nodes if n.bl_idname == "CompositorNodeGlare")
    weight = tree.nodes.new("CompositorNodeMath")
    weight.operation = "MULTIPLY"
    tree.links.new(rl.outputs["Mist"], weight.inputs[0])
    weight.inputs[1].default_value = haze
    mix = tree.nodes.new("CompositorNodeMixRGB")
    tree.links.new(weight.outputs[0], mix.inputs[0])
    tree.links.new(rl.outputs["Image"], mix.inputs[1])
    mix.inputs[2].default_value = (*[float(c) for c in colour], 1.0)
    tree.links.new(mix.outputs[0], glare.inputs["Image"])
    print(f"haze colour {colour.round(3)}")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    arg = lambda key, default: argv[argv.index(key) + 1] if key in argv else default  # noqa: E731
    name = arg("--variant", "wide")
    variant = VARIANTS[name]
    scene = photo.reset(variant["size"], int(arg("--samples", 32)), int(arg("--percent", 100)),
                        gpu="--cpu" not in argv)
    # Persistent data saves nothing here (the BVH is rebuilt each frame because the cutaway moves)
    # and costs a few GB, so it stays off.
    scene.render.use_persistent_data = False
    # Textures capped at 2K on the GPU. Only the sky HDRIs are larger (4K), so this saves little
    # (about 150 MB); a frame slowing from 2 to 30 minutes on a 16 GB Mac was other apps in swap.
    scene.render.use_simplify = True
    scene.cycles.texture_limit_render = arg("--texture-limit", "2048")
    # Grass blades as flat ribbons facing the camera: far cheaper than round 3D curves.
    scene.cycles_curves.shape = "RIBBONS"
    c = scene.cycles
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces = 6, 3, 2
    c.transmission_bounces, c.transparent_max_bounces = 6, 24
    c.adaptive_threshold = float(arg("--threshold", 0.025))
    prefs = bpy.context.preferences.addons["cycles"].preferences
    if hasattr(prefs, "metalrt") and "--metalrt" in argv:
        prefs.metalrt = "ON"
    scene.frame_start, scene.frame_end = 0, FRAME_COUNT - 1
    scene.render.use_overwrite = False
    scene.render.use_placeholder = True
    build_materials()
    sky_key = arg("--sky", "golden")
    photo.sky(scene, sky_key)
    photo.compositor(scene)
    if "--no-grade" not in argv:
        # The cloud plate is turned 150 degrees past the sun so its broken cloud sits in the sky the
        # tour looks at, away from the sun.
        seen = cloud_backplate(scene, arg("--plate", "clouds"), float(arg("--plate-turn", 150)))
        atmosphere(scene, seen, haze=float(arg("--haze", 0.12)), start=float(arg("--haze-start", 50)),
                   look=arg("--look", "AgX - Medium High Contrast"), exposure=float(arg("--exposure", 0.55)))

    photo.LAWN_Y1 = 34.0
    photo.DRIVE_END = 14.0
    photo.HEDGE_SPAN = (-8.5, 36.0)
    photo.OAKS = [((-17.5, -12.8), 11.0, 19.0, 7), ((27.0, -12.8), 10.0, 17.0, 8), ((-21.0, 9.0), 12.5, 18.0, 11),
                  ((-11.0, 27.0), 13.5, 20.0, 13), ((22.0, 38.0), 13.0, 19.0, 14),
                  ((-12.0, -30.0), 11.0, 18.0, 15), ((10.0, -31.0), 11.5, 18.0, 16)]

    neighbours()
    cut_roots = build_house()
    cut_roots += build_interior()
    build_front_grounds()
    build_clutter()
    photo.build_hardscape()
    photo.build_beds()
    photo.build_planting()
    build_terrace()
    photo.build_trees()
    photo.build_lawn(stop_ground_points(), strands=int(arg("--strands", 240000)))
    far_trees()
    cut, values = make_cutaway(cut_roots)
    build_camera(scene, cut, values, variant)
    if "--no-blur" not in argv:
        # Motion blur from the moving camera (and the lifting roof), 0.4 of a frame open. Nothing in
        # the scene deforms, so no object pays for deformation steps.
        scene.render.use_motion_blur = True
        scene.render.motion_blur_shutter = float(arg("--shutter", 0.4))
        for obj in scene.objects:
            obj.cycles.use_deform_motion = False

    out_dir = RENDER_DIR / name
    out_dir.mkdir(parents=True, exist_ok=True)
    finish = lambda path: photo.finish(path, vignette=0.18, grain=0.0)  # noqa: E731
    if "--cam" in argv:  # look from anywhere: --cam x,y,z,tx,ty,tz (stills only)
        v = [float(c) for c in arg("--cam", "").split(",")]
        cam = scene.camera
        cam.animation_data_clear()
        bpy.data.objects["Target"].animation_data_clear()
        cam.location = v[:3]
        bpy.data.objects["Target"].location = v[3:]
    if "--frames" in argv:  # a sub-range for timing tests: --frames 70-74
        a, b = arg("--frames", "0-0").split("-")
        scene.frame_start, scene.frame_end = int(a), int(b)
    if "--still" in argv:
        for frame in (int(f) for f in arg("--still", "0").split(",")):
            scene.frame_set(frame)
            path = out_dir / f"still_{frame:04d}.png"
            pv.render(scene, path)
            finish(path)
    if "--render" in argv:
        def on_write(scene_, *_):
            finish(pathlib.Path(scene_.render.frame_path(frame=scene_.frame_current)))
        bpy.app.handlers.render_write.append(on_write)
        scene.render.filepath = str(out_dir / "frame_")
        bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
