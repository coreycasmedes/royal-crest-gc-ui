"""Builds the tour house in Blender and keys the scroll camera path, one frame per step.

Run from the repo root (assets from fetch_assets.py must be in .tour-assets/):
  Blender -b --factory-startup --python scripts/tour/build_scene.py -- --variant wide --still 0   # test one frame
  Blender -b --factory-startup --python scripts/tour/build_scene.py -- --variant tall --render     # every frame

Positions are written in the web page's coordinates (metres, y up, the house facing +z) so the
camera stops match src/lib/house-tour.ts; T() converts them to Blender's z-up axes.
"""

import math
import pathlib
import random
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
ASSETS = REPO / ".tour-assets"

# Blender's own numpy needs macOS 13.3+; on older macOS, a PyPI build in .tour-assets/pylib
# (pip install --target .tour-assets/pylib numpy==1.26.4) is loaded first so glTF import works.
if (ASSETS / "pylib").exists():
    sys.path.insert(0, str(ASSETS / "pylib"))

import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

RENDER_DIR = ASSETS / "render"

# Keep in step with TOUR_STOPS in src/lib/house-tour.ts.
STOPS = [
    ((24, 13, 28), (-1, 3.5, 0)),
    ((12, 14, 14), (0.5, 8, 1.5)),
    ((-5.5, 2.4, 14), (-1, 3.2, 5)),
    ((3, 15, 9.5), (0, 0.4, -0.6)),
    ((9, 4.5, -18), (-1.5, 1, -7.5)),
    ((30, 18, 8), (0, 4, 0)),
]
CUTAWAY_STOP = 3
FRAMES_PER_SWOOP = 36
FRAME_COUNT = FRAMES_PER_SWOOP * (len(STOPS) - 1) + 1
# Two frame sets for a full-screen page. The lens shift moves the house clear of the text panel:
# to the right of the left-hand panel on desktop, above the bottom panel on phones.
# angle is the field of view across the longer side.
VARIANTS = {
    "wide": {"size": (1600, 900), "angle": 62, "shift": (-0.15, 0.0)},
    "tall": {"size": (608, 1080), "angle": 68, "shift": (0.0, -0.17)},
}
ROOF_TILE = 2.5

FOUNDATION, GROUND, SLAB, UPPER = 0.4, 3.2, 0.2, 3.0
WIDTH, DEPTH, WALL, RISE = 14.0, 10.0, 0.25, 3.6
UPPER_BASE = FOUNDATION + GROUND + SLAB
EAVE = UPPER_BASE + UPPER
FLOOR = FOUNDATION + 0.04
DECK = 0.38


def T(x, y, z):
    return Vector((x, -z, y))


# ---------------------------------------------------------------- scene setup

def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.get_devices()
    for device in prefs.devices:
        device.use = device.type == "METAL"
    scene.cycles.device = "GPU"
    scene.cycles.samples = 32
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 5
    scene.cycles.glossy_bounces = 2
    scene.cycles.diffuse_bounces = 3
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 16
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_depth = "8"
    scene.view_settings.view_transform = "AgX"
    for look in ("AgX - Medium High Contrast", "Medium High Contrast"):
        try:
            scene.view_settings.look = look
            break
        except TypeError:
            pass
    scene.frame_start, scene.frame_end = 0, FRAME_COUNT - 1
    # A stopped render can be restarted and carries on from the first missing frame.
    scene.render.use_overwrite = False
    scene.render.use_placeholder = True
    return scene


HOUSE = None


def collection():
    global HOUSE
    if HOUSE is None:
        HOUSE = bpy.data.collections.new("House")
        bpy.context.scene.collection.children.link(HOUSE)
    return HOUSE


def empty(name, pos=(0, 0, 0), rot_y=0.0, parent=None):
    obj = bpy.data.objects.new(name, None)
    collection().objects.link(obj)
    obj.location = T(*pos)
    obj.rotation_euler = (0, 0, rot_y)
    obj.parent = parent
    return obj


def finish(obj, mats, parent, pos, rot, bevel, size_min):
    collection().objects.link(obj)
    for mat in mats:
        obj.data.materials.append(mat)
    obj.location = T(*pos)
    obj.rotation_euler = (rot[0], 0, rot[1])
    obj.parent = parent
    width = min(bevel, size_min / 4)
    if width > 0.002:
        mod = obj.modifiers.new("Bevel", "BEVEL")
        mod.width = width
        mod.segments = 2
        mod.limit_method = "ANGLE"
    return obj


def box(name, size, pos, mat, parent=None, rot=(0.0, 0.0), bevel=0.008, inside=None, uv_tile=None):
    """size is (width x, height y, depth z) in page axes. `inside` paints the local -z face.
    uv_tile writes UVs in metres / uv_tile, for materials mapped by UV instead of box projection."""
    w, h, d = size
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(w, d, h), verts=bm.verts)
    if uv_tile:
        uv_layer = bm.loops.layers.uv.new()
        for face in bm.faces:
            n = face.normal
            for loop in face.loops:
                co = loop.vert.co
                if abs(n.z) > 0.5:
                    loop[uv_layer].uv = (co.x / uv_tile, co.y / uv_tile)
                elif abs(n.y) > 0.5:
                    loop[uv_layer].uv = (co.x / uv_tile, co.z / uv_tile)
                else:
                    loop[uv_layer].uv = (co.y / uv_tile, co.z / uv_tile)
    if inside is not None:
        for face in bm.faces:
            if face.normal.y > 0.9:
                face.material_index = 1
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    mats = [mat] if inside is None else [mat, inside]
    return finish(obj, mats, parent, pos, rot, bevel, min(size))


def cylinder(name, radius, height, pos, mat, parent=None, top_radius=None, axis="y", segments=28):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segments, radius1=radius,
                          radius2=radius if top_radius is None else top_radius, depth=height)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    for poly in mesh.polygons:
        poly.use_smooth = True
    rot = (0.0, 0.0) if axis == "y" else (0.0, 0.0)
    finish(obj, [mat], parent, pos, rot, 0, 0)
    if axis == "x":
        obj.rotation_euler = (0, math.pi / 2, 0)
    return obj


def prism(name, half_span, rise, thickness, pos, mat, parent, rot_y):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    front, back = [], []
    for x, y in ((-half_span, 0), (half_span, 0), (0, rise)):
        front.append(bm.verts.new(T(x, y, thickness / 2)))
        back.append(bm.verts.new(T(x, y, -thickness / 2)))
    bm.faces.new(front)
    bm.faces.new(list(reversed(back)))
    for i in range(3):
        j = (i + 1) % 3
        bm.faces.new((front[i], back[i], back[j], front[j]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    return finish(obj, [mat], parent, pos, (0, rot_y), 0, 0)


# ------------------------------------------------------------------ materials

def node(tree, kind, location, **props):
    n = tree.nodes.new(kind)
    n.location = location
    for key, value in props.items():
        setattr(n, key, value)
    return n


def set_input(n, name, value):
    if name in n.inputs:
        n.inputs[name].default_value = value


class Materials:
    """One set per coordinate frame. The cutaway set is mapped to the lifting empty and can fade."""

    def __init__(self, ref, fade):
        self.ref = ref
        self.fade = fade
        self.fade_nodes = []
        self.cache = {}

    def _shell(self, name):
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        tree = mat.node_tree
        tree.nodes.clear()
        out = node(tree, "ShaderNodeOutputMaterial", (900, 0))
        bsdf = node(tree, "ShaderNodeBsdfPrincipled", (400, 0))
        if self.fade:
            mix = node(tree, "ShaderNodeMixShader", (700, 0))
            clear = node(tree, "ShaderNodeBsdfTransparent", (400, 250))
            value = node(tree, "ShaderNodeValue", (400, 400), name="Fade")
            value.outputs[0].default_value = 1.0
            tree.links.new(value.outputs[0], mix.inputs[0])
            tree.links.new(clear.outputs[0], mix.inputs[1])
            tree.links.new(bsdf.outputs[0], mix.inputs[2])
            tree.links.new(mix.outputs[0], out.inputs[0])
            self.fade_nodes.append(value)
        else:
            tree.links.new(bsdf.outputs[0], out.inputs[0])
        return mat, tree, bsdf

    def textured(self, key, folder, tile, tint=None, rough_scale=1.0, normal_strength=1.0, rot=0.0, by_uv=False):
        if key in self.cache:
            return self.cache[key]
        mat, tree, bsdf = self._shell(f"{key}{'_cut' if self.fade else ''}")
        coords = node(tree, "ShaderNodeTexCoord", (-900, 0), object=self.ref)
        mapping = node(tree, "ShaderNodeMapping", (-700, 0))
        scale = 1 if by_uv else 1 / tile
        mapping.inputs["Scale"].default_value = (scale, scale, scale)
        mapping.inputs["Rotation"].default_value = (0, 0, rot)
        tree.links.new(coords.outputs["UV" if by_uv else "Object"], mapping.inputs["Vector"])
        images = {}
        for i, (short, colour) in enumerate((("diff", "sRGB"), ("rough", "Non-Color"), ("nor", "Non-Color"))):
            tex = node(tree, "ShaderNodeTexImage", (-400, 300 - i * 300),
                       projection="FLAT" if by_uv else "BOX", projection_blend=0.25)
            tex.image = bpy.data.images.load(str(ASSETS / "textures" / folder / f"{short}.jpg"), check_existing=True)
            tex.image.colorspace_settings.name = colour
            tree.links.new(mapping.outputs[0], tex.inputs["Vector"])
            images[short] = tex
        colour_out = images["diff"].outputs["Color"]
        if tint is not None:
            mult = node(tree, "ShaderNodeMix", (0, 300), data_type="RGBA", blend_type="MULTIPLY")
            mult.inputs["Factor"].default_value = 1.0
            mult.inputs["B"].default_value = (*tint, 1)
            tree.links.new(colour_out, mult.inputs["A"])
            colour_out = mult.outputs["Result"]
        tree.links.new(colour_out, bsdf.inputs["Base Color"])
        rough = node(tree, "ShaderNodeMath", (0, 0), operation="MULTIPLY")
        rough.inputs[1].default_value = rough_scale
        tree.links.new(images["rough"].outputs["Color"], rough.inputs[0])
        tree.links.new(rough.outputs[0], bsdf.inputs["Roughness"])
        normal = node(tree, "ShaderNodeNormalMap", (0, -300))
        normal.inputs["Strength"].default_value = normal_strength
        tree.links.new(images["nor"].outputs["Color"], normal.inputs["Color"])
        tree.links.new(normal.outputs[0], bsdf.inputs["Normal"])
        self.cache[key] = mat
        return mat

    def plain(self, key, colour, roughness=0.5, metallic=0.0, sheen=0.0, emission=None, strength=0.0, bump=0.0):
        if key in self.cache:
            return self.cache[key]
        mat, tree, bsdf = self._shell(f"{key}{'_cut' if self.fade else ''}")
        set_input(bsdf, "Base Color", (*colour, 1))
        set_input(bsdf, "Roughness", roughness)
        set_input(bsdf, "Metallic", metallic)
        set_input(bsdf, "Sheen Weight", sheen)
        if emission is not None:
            set_input(bsdf, "Emission Color", (*emission, 1))
            set_input(bsdf, "Emission Strength", strength)
        if bump:
            noise = node(tree, "ShaderNodeTexNoise", (-300, -300))
            noise.inputs["Scale"].default_value = 180
            b = node(tree, "ShaderNodeBump", (100, -300))
            b.inputs["Strength"].default_value = bump
            tree.links.new(noise.outputs["Fac"], b.inputs["Height"])
            tree.links.new(b.outputs[0], bsdf.inputs["Normal"])
        self.cache[key] = mat
        return mat

    def glass(self):
        if "glass" in self.cache:
            return self.cache["glass"]
        mat, tree, bsdf = self._shell(f"glass{'_cut' if self.fade else ''}")
        set_input(bsdf, "Base Color", (0.85, 0.9, 0.9, 1))
        set_input(bsdf, "Roughness", 0.0)
        set_input(bsdf, "Transmission Weight", 1.0)
        set_input(bsdf, "IOR", 1.45)
        # Let sunlight through the panes so rooms are lit, while the camera still sees reflections.
        light_path = node(tree, "ShaderNodeLightPath", (100, 300))
        mix = node(tree, "ShaderNodeMixShader", (600, 150))
        clear = node(tree, "ShaderNodeBsdfTransparent", (400, 300))
        tree.links.new(light_path.outputs["Is Shadow Ray"], mix.inputs[0])
        tree.links.new(bsdf.outputs[0], mix.inputs[1])
        tree.links.new(clear.outputs[0], mix.inputs[2])
        target = next(link.to_socket for link in tree.links if link.from_node == bsdf and link.to_node != mix)
        tree.links.new(mix.outputs[0], target)
        self.cache["glass"] = mat
        return mat

    def foliage(self, key, colour):
        if key in self.cache:
            return self.cache[key]
        mat, tree, bsdf = self._shell(f"{key}{'_cut' if self.fade else ''}")
        noise = node(tree, "ShaderNodeTexNoise", (-500, 200))
        noise.inputs["Scale"].default_value = 9
        ramp = node(tree, "ShaderNodeValToRGB", (-250, 200))
        ramp.color_ramp.elements[0].color = (colour[0] * 0.6, colour[1] * 0.65, colour[2] * 0.55, 1)
        ramp.color_ramp.elements[1].color = (colour[0] * 1.25, colour[1] * 1.2, colour[2] * 1.1, 1)
        tree.links.new(noise.outputs["Fac"], ramp.inputs[0])
        tree.links.new(ramp.outputs[0], bsdf.inputs["Base Color"])
        set_input(bsdf, "Roughness", 0.75)
        set_input(bsdf, "Subsurface Weight", 0.15)
        leaves = node(tree, "ShaderNodeTexVoronoi", (-500, -200))
        leaves.inputs["Scale"].default_value = 60
        b = node(tree, "ShaderNodeBump", (0, -200))
        b.inputs["Strength"].default_value = 0.6
        tree.links.new(leaves.outputs["Distance"], b.inputs["Height"])
        tree.links.new(b.outputs[0], bsdf.inputs["Normal"])
        self.cache[key] = mat
        return mat

    def siding(self):
        """White board and batten: painted boards with a raised batten every 40 cm."""
        mat, tree, bsdf = self._shell(f"siding{'_cut' if self.fade else ''}")
        set_input(bsdf, "Base Color", (0.84, 0.83, 0.8, 1))
        set_input(bsdf, "Roughness", 0.45)
        coords = node(tree, "ShaderNodeTexCoord", (-900, 0), object=self.ref)
        xyz = node(tree, "ShaderNodeSeparateXYZ", (-700, 0))
        along = node(tree, "ShaderNodeMath", (-500, 0), operation="ADD")
        tree.links.new(coords.outputs["Object"], xyz.inputs[0])
        tree.links.new(xyz.outputs["X"], along.inputs[0])
        tree.links.new(xyz.outputs["Y"], along.inputs[1])
        batten = node(tree, "ShaderNodeMath", (-300, 0), operation="PINGPONG")
        batten.inputs[1].default_value = 0.2
        tree.links.new(along.outputs[0], batten.inputs[0])
        step = node(tree, "ShaderNodeMath", (-100, 0), operation="LESS_THAN")
        step.inputs[1].default_value = 0.025
        tree.links.new(batten.outputs[0], step.inputs[0])
        grain = node(tree, "ShaderNodeTexNoise", (-300, -250))
        grain.inputs["Scale"].default_value = 90
        height = node(tree, "ShaderNodeMath", (100, -100), operation="MULTIPLY_ADD")
        height.inputs[2].default_value = 0.0
        tree.links.new(step.outputs[0], height.inputs[0])
        height.inputs[1].default_value = 1.0
        b = node(tree, "ShaderNodeBump", (250, -150))
        b.inputs["Strength"].default_value = 0.8
        b.inputs["Distance"].default_value = 0.01
        tree.links.new(height.outputs[0], b.inputs["Height"])
        fine = node(tree, "ShaderNodeBump", (250, -350))
        fine.inputs["Strength"].default_value = 0.08
        tree.links.new(grain.outputs["Fac"], fine.inputs["Height"])
        tree.links.new(fine.outputs[0], b.inputs["Normal"])
        tree.links.new(b.outputs[0], bsdf.inputs["Normal"])
        return mat

    def lawn(self):
        mat, tree, bsdf = self._shell("lawn")
        coords = node(tree, "ShaderNodeTexCoord", (-1000, 0), object=self.ref)
        broad = node(tree, "ShaderNodeTexNoise", (-700, 250))
        broad.inputs["Scale"].default_value = 0.08
        broad.inputs["Detail"].default_value = 6
        fine = node(tree, "ShaderNodeTexNoise", (-700, -100))
        fine.inputs["Scale"].default_value = 40
        fine.inputs["Detail"].default_value = 10
        for n in (broad, fine):
            tree.links.new(coords.outputs["Object"], n.inputs["Vector"])
        ramp = node(tree, "ShaderNodeValToRGB", (-400, 250))
        ramp.color_ramp.elements[0].color = (0.055, 0.085, 0.03, 1)
        ramp.color_ramp.elements[1].color = (0.12, 0.15, 0.06, 1)
        tree.links.new(broad.outputs["Fac"], ramp.inputs[0])
        speck = node(tree, "ShaderNodeMix", (-100, 150), data_type="RGBA", blend_type="OVERLAY")
        speck.inputs["Factor"].default_value = 0.5
        tree.links.new(ramp.outputs[0], speck.inputs["A"])
        tree.links.new(fine.outputs["Color"], speck.inputs["B"])
        tree.links.new(speck.outputs["Result"], bsdf.inputs["Base Color"])
        set_input(bsdf, "Roughness", 0.95)
        b = node(tree, "ShaderNodeBump", (100, -200))
        b.inputs["Strength"].default_value = 0.5
        tree.links.new(fine.outputs["Fac"], b.inputs["Height"])
        tree.links.new(b.outputs[0], bsdf.inputs["Normal"])
        return mat

    def build(self):
        return {
            "brick": self.textured("brick", "brick_wall_001", 3.0),
            "roof": self.textured("roof", "grey_roof_tiles", ROOF_TILE, tint=(0.8, 0.82, 0.85), normal_strength=1.4, by_uv=True),
            "siding": self.siding(),
            "floor": self.textured("floor", "oak_wood_planks", 1.2, tint=(0.82, 0.72, 0.64)),
            "deck": self.textured("deck", "brown_planks_05", 1.0, tint=(1.15, 1.0, 0.85)),
            "marble": self.plain("marble", (0.86, 0.85, 0.83), 0.12, bump=0.02),
            "concrete": self.textured("concrete", "concrete_floor_02", 3.0, tint=(1.35, 1.33, 1.27), rough_scale=1.1),
            "trim": self.plain("trim", (0.86, 0.85, 0.82), 0.4),
            "plaster": self.plain("plaster", (0.80, 0.78, 0.73), 0.9, bump=0.05),
            "glass": self.glass(),
            "door": self.plain("door", (0.11, 0.15, 0.09), 0.35),
            "shutter": self.plain("shutter", (0.025, 0.028, 0.03), 0.4),
            "copper": self.plain("copper", (0.80, 0.42, 0.22), 0.3, metallic=1.0),
            "brass": self.plain("brass", (0.75, 0.55, 0.28), 0.25, metallic=1.0),
            "ridge": self.plain("ridge", (0.08, 0.085, 0.09), 0.6),
            "cabinet": self.plain("cabinet", (0.24, 0.30, 0.19), 0.35),
            "fabric": self.plain("fabric", (0.66, 0.62, 0.55), 1.0, sheen=0.4, bump=0.1),
            "rug": self.plain("rug", (0.52, 0.47, 0.38), 1.0, sheen=0.5, bump=0.2),
            "walnut": self.plain("walnut", (0.13, 0.07, 0.04), 0.35),
            "charcoal": self.plain("charcoal", (0.03, 0.03, 0.03), 0.6),
            "flame": self.plain("flame", (1.0, 0.5, 0.15), 0.5, emission=(1.0, 0.45, 0.12), strength=12),
            "hedge": self.foliage("hedge", (0.06, 0.13, 0.04)),
        }


# ---------------------------------------------------------------- house parts

def wall_pieces(length, height, openings):
    pieces, cursor = [], -length / 2
    for o in sorted(openings, key=lambda o: o["x"]):
        left, right = o["x"] - o["w"] / 2, o["x"] + o["w"] / 2
        if left > cursor:
            pieces.append((cursor, left, 0, height))
        if o["y"] > 0:
            pieces.append((left, right, 0, o["y"]))
        if o["y"] + o["h"] < height:
            pieces.append((left, right, o["y"] + o["h"], height))
        cursor = right
    if cursor < length / 2:
        pieces.append((cursor, length / 2, 0, height))
    return pieces


def wall(m, name, length, height, pos, rot_y, exterior, openings=(), shutters=False, parent=None):
    group = empty(name, pos, rot_y, parent)
    for i, (x0, x1, y0, y1) in enumerate(wall_pieces(length, height, openings)):
        box(f"{name}_{i}", (x1 - x0, y1 - y0, WALL), ((x0 + x1) / 2, (y0 + y1) / 2, 0), exterior,
            group, bevel=0.004, inside=m["plaster"])
    for i, o in enumerate(openings):
        opening(m, f"{name}_o{i}", o, group, shutters)
    return group


def opening(m, name, o, parent, shutters):
    kind = o.get("kind", "window")
    x, y, w, h = o["x"], o["y"], o["w"], o["h"]
    cy = y + h / 2
    face = WALL / 2
    frame = 0.09
    fz = face + 0.025
    if kind == "door":
        box(f"{name}_door", (w, h, 0.06), (x, cy, 0.02), m["door"], parent)
        for row in range(2):
            for col in range(2):
                box(f"{name}_panel{row}{col}", (w * 0.36, h * 0.36, 0.02),
                    (x + (col - 0.5) * w * 0.44, y + h * (0.27 + row * 0.44), 0.06), m["door"], parent, bevel=0.006)
        sphere = cylinder(f"{name}_knob", 0.035, 0.05, (x + w * 0.38, y + 1.0, 0.09), m["brass"], parent)
        sphere.rotation_euler = (math.pi / 2, 0, 0)
    else:
        box(f"{name}_glass", (w, h, 0.012), (x, cy, 0), m["glass"], parent, bevel=0)
        if kind == "window":
            cols = 2 if w < 1.4 else 3
            rows = 2 if h < 1.3 else 3
            for c in range(1, cols):
                box(f"{name}_mv{c}", (0.035, h, 0.04), (x - w / 2 + w * c / cols, cy, 0.025), m["trim"], parent, bevel=0.004)
            for r in range(1, rows):
                box(f"{name}_mh{r}", (w, 0.035, 0.04), (x, y + h * r / rows, 0.025), m["trim"], parent, bevel=0.004)
            box(f"{name}_sill", (w + 0.32, 0.07, 0.24), (x, y - 0.035, face + 0.07), m["trim"], parent)
        else:
            box(f"{name}_mv", (0.08, h, 0.06), (x, cy, 0.02), m["trim"], parent)
    box(f"{name}_head", (w + frame * 2 + 0.06, frame + 0.03, 0.11), (x, y + h + frame / 2 + 0.015, fz), m["trim"], parent)
    box(f"{name}_jl", (frame, h, 0.1), (x - w / 2 - frame / 2, cy, fz), m["trim"], parent)
    box(f"{name}_jr", (frame, h, 0.1), (x + w / 2 + frame / 2, cy, fz), m["trim"], parent)
    if shutters and kind == "window":
        sw = w * 0.5
        for side in (-1, 1):
            sx = x + side * (w / 2 + frame + sw / 2 + 0.02)
            box(f"{name}_sh{side}", (sw, h + 0.05, 0.04), (sx, cy, face + 0.03), m["shutter"], parent)
            for k in range(6):
                box(f"{name}_sl{side}{k}", (sw * 0.8, 0.02, 0.012),
                    (sx, y + 0.15 + k * (h - 0.3) / 5, face + 0.055), m["shutter"], parent, bevel=0)


def gable_roof(m, name, width, half_depth, rise, base_y, parent, cx=0.0, overhang=0.55, side_overhang=0.45):
    pitch = math.atan2(rise, half_depth)
    slope = math.hypot(half_depth, rise) + overhang
    thick = 0.14
    span = width + side_overhang * 2
    ridge = base_y + rise
    for side in (1, -1):
        down = (0, -math.sin(pitch), side * math.cos(pitch))
        up = (0, math.cos(pitch), side * math.sin(pitch))

        def along(dist, lift):
            return (ridge + down[1] * dist + up[1] * lift, down[2] * dist + up[2] * lift)

        cy, cz = along(slope / 2, thick / 2)
        box(f"{name}_plane{side}", (span, thick, slope), (cx, cy, cz), m["roof"], parent, rot=(side * pitch, 0),
            bevel=0.01, uv_tile=ROOF_TILE)
        ey, ez = along(slope, 0)
        box(f"{name}_fascia{side}", (span, 0.24, 0.05), (cx, ey - 0.09, ez + side * 0.01), m["trim"], parent)
        gutter = cylinder(f"{name}_gutter{side}", 0.085, span, (cx, ey - 0.1, ez + side * 0.1), m["copper"], parent, axis="x")
        gutter.location = T(cx, ey - 0.1, ez + side * 0.1)
        for end in (-1, 1):
            ry, rz = along(slope / 2, -0.06)
            box(f"{name}_rake{side}{end}", (0.05, 0.22, slope), (cx + end * span / 2, ry, rz), m["trim"], parent,
                rot=(side * pitch, 0))
    box(f"{name}_ridge", (span, 0.09, 0.32), (cx, ridge + 0.13, 0), m["ridge"], parent)


def downspout(m, name, x, z, top, parent):
    cylinder(name, 0.055, top - 0.05, (x, (top + 0.05) / 2, z), m["copper"], parent, segments=16)


# ------------------------------------------------------------------- assets

def import_asset(asset_id):
    path = ASSETS / "models" / asset_id / f"{asset_id}.gltf"
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before]
    group = bpy.data.collections.new(f"asset_{asset_id}")
    for obj in new:
        for owner in list(obj.users_collection):
            owner.objects.unlink(obj)
        group.objects.link(obj)
    bpy.context.view_layer.update()
    corners = [obj.matrix_world @ Vector(c) for obj in new if obj.type == "MESH" for c in obj.bound_box]
    lo = Vector((min(c.x for c in corners), min(c.y for c in corners), min(c.z for c in corners)))
    hi = Vector((max(c.x for c in corners), max(c.y for c in corners), max(c.z for c in corners)))
    group.instance_offset = ((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z)
    return group, hi - lo


ASSET_CACHE = {}


def place(asset_id, pos, facing=(0, 1), height=None, scale=1.0, parent=None):
    """facing is the page-axis (x, z) direction the front should point; Poly Haven fronts face -y."""
    if asset_id not in ASSET_CACHE:
        ASSET_CACHE[asset_id] = import_asset(asset_id)
    group, dims = ASSET_CACHE[asset_id]
    obj = bpy.data.objects.new(f"{asset_id}_inst", None)
    obj.instance_type = "COLLECTION"
    obj.instance_collection = group
    collection().objects.link(obj)
    obj.location = T(*pos)
    angle = math.atan2(-facing[1], facing[0])
    obj.rotation_euler = (0, 0, angle + math.pi / 2)
    s = (height / dims.z) if height else scale
    obj.scale = (s, s, s)
    obj.parent = parent
    return obj


# -------------------------------------------------------------------- scene

def hedge(m, name, pos, length, rot_y=0.0):
    group = empty(name, pos, rot_y)
    count = max(2, round(length / 0.6))
    rng = random.Random(name)
    for i in range(count):
        x = -length / 2 + i * length / (count - 1)
        r = 0.5 + rng.random() * 0.12
        mesh = bpy.data.meshes.new(f"{name}_{i}")
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=4, radius=r)
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(f"{name}_{i}", mesh)
        for poly in mesh.polygons:
            poly.use_smooth = True
        finish(obj, [m["hedge"]], group, (x, r * 0.8, rng.uniform(-0.05, 0.05)), (0, 0), 0, 0)
        obj.scale = (1.0, 0.95, 0.85)
        tex = bpy.data.textures.new(f"{name}_{i}_tex", "CLOUDS")
        tex.noise_scale = 0.18
        disp = obj.modifiers.new("Leaves", "DISPLACE")
        disp.texture = tex
        disp.strength = 0.14


# Page-axis rectangles (x0, x1, z0, z1) with no grass: house, wing, porch, deck, paths.
NO_GRASS = [(-7.2, 7.95, -5.2, 5.2), (-13.2, -6.8, -4.2, 4.2), (-3.3, 3.3, 5, 8.1), (-6.3, 4.3, -11.6, -4.9),
            (-12.6, -7.4, 4, 44), (-0.85, 0.85, 7.9, 19.6)]


def grass_patch(m):
    """Real grass blades within 26 m of the house; the procedural lawn carries on beyond it."""
    size, cuts = 52, 208
    mesh = bpy.data.meshes.new("grass_patch")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=cuts, y_segments=cuts, size=size / 2)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("grass_patch", mesh)
    finish(obj, [m["lawn"]], None, (0, 0.003, -2), (0, 0), 0, 0)
    group = obj.vertex_groups.new(name="density")
    for vert in mesh.vertices:
        x, z = vert.co.x, -vert.co.y - 2
        inside = any(x0 - 0.15 < x < x1 + 0.15 and z0 - 0.15 < z < z1 + 0.15 for x0, x1, z0, z1 in NO_GRASS)
        fade = max(0.0, min(1.0, (size / 2 - max(abs(vert.co.x), abs(vert.co.y))) / 4))
        group.add([vert.index], 0.0 if inside else fade, "REPLACE")
    modifier = obj.modifiers.new("Grass", "PARTICLE_SYSTEM")
    settings = modifier.particle_system.settings
    settings.type = "HAIR"
    settings.count = 120000
    settings.hair_length = 0.075
    settings.use_advanced_hair = True
    settings.child_type = "INTERPOLATED"
    settings.child_percent = 1
    settings.rendered_child_count = 4
    settings.child_length = 0.9
    settings.child_length_threshold = 0.4
    settings.roughness_1 = 0.3
    settings.roughness_endpoint = 0.06
    settings.root_radius = 0.0022
    settings.tip_radius = 0.0
    settings.radius_scale = 1.0
    settings.material_slot = "lawn"
    modifier.particle_system.vertex_group_density = "density"
    modifier.particle_system.vertex_group_length = "density"
    modifier.particle_system.seed = 3


def build_site(m):
    lawn = bpy.data.meshes.new("lawn")
    bm = bmesh.new()
    bmesh.ops.create_circle(bm, cap_ends=True, radius=160, segments=96)
    bm.to_mesh(lawn)
    bm.free()
    obj = bpy.data.objects.new("lawn", lawn)
    finish(obj, [m["lawn"]], None, (0, 0, 0), (0, 0), 0, 0)
    grass_patch(m)
    box("driveway", (5, 0.04, 40), (-10, 0.02, 24), m["concrete"])
    box("walk", (1.6, 0.04, 11.5), (0, 0.02, 13.75), m["concrete"])
    hedge(m, "hedge_fl", (-5.25, 0, 5.85), 3.0)
    hedge(m, "hedge_fr", (5.25, 0, 5.85), 3.0)
    hedge(m, "hedge_side", (8.6, 0, -7), 5.0, math.pi / 2)
    trees = [
        ("island_tree_01", (-19, 0, -9), 9.5), ("island_tree_01", (-23, 0, 15), 10.5),
        ("island_tree_01", (-6, 0, -22), 9.0), ("tree_small_02", (15, 0, -17), 7.0),
        ("tree_small_02", (21, 0, -3), 6.5), ("tree_small_02", (-15, 0, 24), 6.0),
    ]
    # A loose ring near the lot and a dense tree line further out hide the ground's edge.
    rng = random.Random(7)
    for i in range(22):
        angle = i / 22 * math.tau + rng.uniform(-0.1, 0.1)
        radius = rng.uniform(38, 60)
        trees.append((rng.choice(["island_tree_01", "tree_small_02"]),
                      (math.cos(angle) * radius, 0, math.sin(angle) * radius), rng.uniform(8, 13)))
    for i in range(90):
        angle = i / 90 * math.tau + rng.uniform(-0.03, 0.03)
        radius = rng.uniform(70, 95)
        trees.append((rng.choice(["island_tree_01", "tree_small_02"]),
                      (math.cos(angle) * radius, 0, math.sin(angle) * radius), rng.uniform(8, 13)))
    for asset_id, pos, height in trees:
        place(asset_id, pos, facing=(math.cos(pos[0]), math.sin(pos[2])), height=height)


def build_ground_floor(m):
    box("foundation", (WIDTH + 0.1, FOUNDATION, DEPTH + 0.1), (0, FOUNDATION / 2, 0), m["concrete"])
    box("floor", (WIDTH - WALL * 2, 0.04, DEPTH - WALL * 2), (0, FOUNDATION + 0.02, 0), m["floor"], bevel=0)
    side = DEPTH - WALL * 2
    wall(m, "g_front", WIDTH, GROUND, (0, FOUNDATION, DEPTH / 2 - WALL / 2), 0, m["brick"], [
        {"x": 0, "y": 0, "w": 1.15, "h": 2.5, "kind": "door"},
        {"x": -3, "y": 0.7, "w": 1.3, "h": 1.9}, {"x": 3, "y": 0.7, "w": 1.3, "h": 1.9},
        {"x": -5.7, "y": 0.7, "w": 1.0, "h": 1.9}, {"x": 5.7, "y": 0.7, "w": 1.0, "h": 1.9},
    ], shutters=True)
    wall(m, "g_back", WIDTH, GROUND, (0, FOUNDATION, -DEPTH / 2 + WALL / 2), math.pi, m["brick"], [
        {"x": 4.7, "y": 1.45, "w": 1.8, "h": 1.1},
        {"x": -1.5, "y": 0, "w": 4.2, "h": 2.6, "kind": "slider"},
        {"x": -5.4, "y": 0.7, "w": 1.1, "h": 1.9},
    ])
    wall(m, "g_right", side, GROUND, (WIDTH / 2 - WALL / 2, FOUNDATION, 0), math.pi / 2, m["brick"], [
        {"x": -3, "y": 0.7, "w": 1.1, "h": 1.9}, {"x": 3, "y": 0.7, "w": 1.1, "h": 1.9},
    ])
    wall(m, "g_left", side, GROUND, (-WIDTH / 2 + WALL / 2, FOUNDATION, 0), -math.pi / 2, m["brick"])
    # Baseboards along the inside of the outer walls
    for name, size, pos in (
        ("bb_f", (WIDTH - 0.5, 0.12, 0.02), (0, FLOOR + 0.06, DEPTH / 2 - WALL - 0.01)),
        ("bb_b", (WIDTH - 0.5, 0.12, 0.02), (0, FLOOR + 0.06, -DEPTH / 2 + WALL + 0.01)),
        ("bb_r", (0.02, 0.12, DEPTH - 0.5), (WIDTH / 2 - WALL - 0.01, FLOOR + 0.06, 0)),
        ("bb_l", (0.02, 0.12, DEPTH - 0.5), (-WIDTH / 2 + WALL + 0.01, FLOOR + 0.06, 0)),
    ):
        box(name, size, pos, m["trim"], bevel=0)


def build_upper(m, cut):
    side = DEPTH - WALL * 2

    def win(x):
        return {"x": x, "y": 0.75, "w": 1.25, "h": 1.6}

    box("slab", (WIDTH + 0.12, SLAB, DEPTH + 0.12), (0, FOUNDATION + GROUND + SLAB / 2, 0), m["trim"], cut)
    wall(m, "u_front", WIDTH, UPPER, (0, UPPER_BASE, DEPTH / 2 - WALL / 2), 0, m["siding"],
         [win(x) for x in (-5.2, -2, 2, 5.2)], shutters=True, parent=cut)
    wall(m, "u_back", WIDTH, UPPER, (0, UPPER_BASE, -DEPTH / 2 + WALL / 2), math.pi, m["siding"],
         [win(x) for x in (-4.5, 0, 4.5)], parent=cut)
    wall(m, "u_right", side, UPPER, (WIDTH / 2 - WALL / 2, UPPER_BASE, 0), math.pi / 2, m["siding"],
         [win(x) for x in (-2.6, 2.6)], parent=cut)
    wall(m, "u_left", side, UPPER, (-WIDTH / 2 + WALL / 2, UPPER_BASE, 0), -math.pi / 2, m["siding"],
         [win(x) for x in (-2.6, 2.6)], parent=cut)
    prism("gable_r", DEPTH / 2, RISE, WALL, (WIDTH / 2 - WALL / 2, EAVE, 0), m["siding"], cut, math.pi / 2)
    prism("gable_l", DEPTH / 2, RISE, WALL, (-WIDTH / 2 + WALL / 2, EAVE, 0), m["siding"], cut, -math.pi / 2)
    gable_roof(m, "roof", WIDTH, DEPTH / 2, RISE, EAVE, cut)
    for sx in (-1, 1):
        for sz in (-1, 1):
            downspout(m, f"ds{sx}{sz}", sx * (WIDTH / 2 - 0.2), sz * (DEPTH / 2 + 0.12), EAVE - 0.3, cut)
    # Porch roof: from above it would hide the front rooms, so it lifts with the cutaway.
    run, drop = 2.75, 0.52
    pitch = math.atan2(drop, run)
    length = math.hypot(run, drop) + 0.3
    box("porch_beam", (6.4, 0.28, 0.3), (0, 3.18, 7.25), m["trim"], cut)
    box("porch_roof", (6.9, 0.12, length),
        (0, 3.85 - math.sin(pitch) * length / 2 + 0.06, DEPTH / 2 + math.cos(pitch) * length / 2),
        m["roof"], cut, rot=(pitch, 0), uv_tile=ROOF_TILE)
    box("porch_ceiling", (6.4, 0.03, 2.4), (0, 3.04, 6.3), m["trim"], cut)
    box("porch_fascia", (6.95, 0.2, 0.05), (0, 3.85 - math.sin(pitch) * length - 0.02, DEPTH / 2 + math.cos(pitch) * length),
        m["trim"], cut)


def build_wing(m):
    x = -10.0
    box("wing_found", (6.2, FOUNDATION, 8.2), (x, FOUNDATION / 2, 0), m["concrete"])
    box("wing", (6, GROUND, 8), (x, FOUNDATION + GROUND / 2, 0), m["brick"], bevel=0.004)
    box("garage_door", (4.4, 2.5, 0.06), (x, FOUNDATION + 1.25, 4.03), m["trim"])
    for k in range(1, 4):
        box(f"garage_groove{k}", (4.36, 0.02, 0.02), (x, FOUNDATION + k * 2.5 / 4, 4.065), m["ridge"], bevel=0)
    for k in range(4):
        box(f"garage_win{k}", (0.85, 0.32, 0.02), (x - 1.65 + k * 1.1, FOUNDATION + 2.1, 4.07), m["glass"], bevel=0)
    box("garage_head", (4.7, 0.14, 0.1), (x, FOUNDATION + 2.57, 4.06), m["trim"])
    for side in (-1, 1):
        box(f"garage_jamb{side}", (0.14, 2.5, 0.1), (x + side * 2.27, FOUNDATION + 1.25, 4.06), m["trim"])
    prism("wing_gable", 4, 2.2, WALL, (-12.875, FOUNDATION + GROUND, 0), m["siding"], None, -math.pi / 2)
    gable_roof(m, "wing_roof", 5.55, 4, 2.2, FOUNDATION + GROUND, None, cx=-10.225)
    downspout(m, "ds_wing", -12.8, 4.55, FOUNDATION + GROUND - 0.3, None)


def build_porch(m):
    box("porch", (6.4, FOUNDATION, 2.6), (0, FOUNDATION / 2, 6.3), m["concrete"])
    box("porch_step", (2.4, 0.26, 0.4), (0, 0.13, 7.8), m["concrete"])
    for x in (-2.9, 2.9):
        box(f"col_base{x}", (0.34, 0.3, 0.34), (x, FOUNDATION + 0.15, 7.25), m["trim"])
        cylinder(f"col{x}", 0.14, 2.5, (x, FOUNDATION + 1.55, 7.25), m["trim"], top_radius=0.12)
        box(f"col_cap{x}", (0.32, 0.1, 0.32), (x, FOUNDATION + 2.85, 7.25), m["trim"])
    for x in (-0.95, 0.95):
        place("potted_plant_02", (x, FOUNDATION, 6.0), height=0.9)


def build_chimney(m):
    box("chimney", (0.9, 11.4, 1.6), (7.45, 5.7, 0), m["brick"])
    box("chimney_cap", (1.1, 0.18, 1.8), (7.45, 11.49, 0), m["concrete"])
    cylinder("flue", 0.13, 0.45, (7.45, 11.8, 0.3), m["charcoal"])


def cabinet_run(m, name, size, pos, along_x):
    w, h, d = size
    box(name, size, pos, m["cabinet"], bevel=0.004)
    length = w if along_x else d
    doors = max(1, round(length / 0.6))
    for k in range(doors):
        offset = -length / 2 + (k + 0.5) * length / doors
        door = (length / doors - 0.012, h - 0.12, 0.018)
        if along_x:
            box(f"{name}_d{k}", door, (pos[0] + offset, pos[1] - 0.02, pos[2] + d / 2 + 0.008), m["cabinet"], bevel=0.003)
        else:
            box(f"{name}_d{k}", (door[2], door[1], door[0]), (pos[0] + w / 2 + 0.008, pos[1] - 0.02, pos[2] + offset),
                m["cabinet"], bevel=0.003)


def build_interior(m):
    on = lambda y: FLOOR + y  # noqa: E731
    cabinet_run(m, "k_back", (3.8, 0.88, 0.62), (-4.75, on(0.44), -4.44), True)
    box("k_back_top", (3.86, 0.04, 0.66), (-4.75, on(0.9), -4.43), m["marble"])
    box("k_sink", (0.7, 0.02, 0.4), (-4.7, on(0.925), -4.45), m["charcoal"], bevel=0)
    cabinet_run(m, "k_side", (0.62, 0.88, 3.4), (-6.44, on(0.44), -2.4), False)
    box("k_side_top", (0.66, 0.04, 3.4), (-6.43, on(0.9), -2.4), m["marble"])
    cabinet_run(m, "k_upper", (0.38, 0.8, 3.4), (-6.56, on(1.95), -2.4), False)
    box("k_pantry", (0.66, 2.3, 0.9), (-6.42, on(1.15), 0.05), m["cabinet"])
    cabinet_run(m, "k_island", (2.6, 0.88, 1.1), (-3.9, on(0.44), -1.6), True)
    box("k_island_top", (2.78, 0.05, 1.26), (-3.9, on(0.905), -1.55), m["marble"])
    for x in (-4.7, -3.9, -3.1):
        place("bar_chair_round_01", (x, FLOOR, -0.65), facing=(0, -1))

    box("dining_top", (2.2, 0.05, 1.0), (0.3, on(0.75), 1.6), m["walnut"])
    for x, z in ((-0.65, 1.2), (1.25, 1.2), (-0.65, 2.0), (1.25, 2.0)):
        box(f"dining_leg{x}{z}", (0.07, 0.72, 0.07), (x, on(0.36), z), m["walnut"])
    for x in (-0.45, 0.3, 1.05):
        place("dining_chair_02", (x, FLOOR, 0.85), facing=(0, 1))
        place("dining_chair_02", (x, FLOOR, 2.35), facing=(0, -1))

    box("rug", (3.8, 0.015, 3.0), (4.2, on(0.008), 0), m["rug"], bevel=0.004)
    box("fireplace", (0.35, 1.3, 1.9), (6.58, on(0.65), 0), m["marble"])
    box("firebox", (0.05, 0.62, 0.8), (6.4, on(0.4), 0), m["charcoal"], bevel=0)
    box("mantel", (0.45, 0.08, 2.2), (6.53, on(1.34), 0), m["walnut"])
    place("Sofa_01", (2.5, FLOOR, 0), facing=(1, 0))
    place("ArmChair_01", (5.0, FLOOR, 1.6), facing=(0, -1))
    place("ArmChair_01", (5.0, FLOOR, -1.6), facing=(0, 1))
    box("coffee_top", (0.7, 0.05, 1.2), (3.8, on(0.42), 0), m["walnut"])
    box("coffee_base", (0.6, 0.38, 1.1), (3.8, on(0.2), 0), m["walnut"])
    place("potted_plant_01", (6.2, FLOOR, 3.9), height=1.3)
    place("potted_plant_02", (-1.2, FLOOR, -4.3), height=1.1)

    for x, z in ((-3.9, -1.6), (2.0, 0.6), (4.5, -2.5)):
        lamp = bpy.data.lights.new(f"room{x}", "POINT")
        lamp.energy = 120
        lamp.color = (1.0, 0.82, 0.6)
        lamp.shadow_soft_size = 0.5
        obj = bpy.data.objects.new(f"room{x}", lamp)
        collection().objects.link(obj)
        obj.location = T(x, 2.9, z)


def build_patio(m):
    box("deck", (10.4, DECK, 6), (-1, DECK / 2, -8), m["deck"], bevel=0.006)
    box("deck_step", (3, DECK / 2, 0.5), (-1, DECK / 4, -11.25), m["deck"])
    for x, z in ((-5.8, -5.6), (3.8, -5.6), (-5.8, -10.6), (3.8, -10.6)):
        box(f"post{x}{z}", (0.18, 2.8, 0.18), (x, DECK + 1.4, z), m["trim"])
    for z in (-5.6, -10.6):
        box(f"beam{z}", (10.2, 0.26, 0.12), (-1, DECK + 2.9, z), m["trim"])
    for i in range(18):
        x = -5.8 + i * 9.6 / 17
        box(f"rafter{i}", (0.06, 0.2, 5.8), (x, DECK + 3.12, -8.1), m["trim"], bevel=0.004)
    soft = 0.07
    box("sofa_seat", (2.6, 0.38, 0.85), (-3.6, DECK + 0.19, -10), m["fabric"], bevel=soft)
    box("sofa_back", (2.6, 0.42, 0.22), (-3.6, DECK + 0.58, -10.33), m["fabric"], bevel=soft)
    box("sofa_side", (0.85, 0.38, 1.6), (-4.475, DECK + 0.19, -8.78), m["fabric"], bevel=soft)
    box("sofa_side_back", (0.22, 0.42, 1.6), (-4.79, DECK + 0.58, -8.78), m["fabric"], bevel=soft)
    box("fire_table", (1.3, 0.42, 0.8), (-2.4, DECK + 0.21, -8.4), m["concrete"])
    box("fire", (0.8, 0.04, 0.2), (-2.4, DECK + 0.44, -8.4), m["flame"], bevel=0)
    place("outdoor_table_chair_set_01", (1.6, DECK, -8.4), facing=(1, 1))
    place("potted_plant_01", (3.4, DECK, -10.2), height=1.2)
    place("potted_plant_01", (-5.4, DECK, -6.0), height=1.2)
    place("stone_fire_pit", (-8, 0, -15), scale=1.0)


def build_lighting(scene):
    world = bpy.data.worlds.new("Sky")
    scene.world = world
    world.use_nodes = True
    tree = world.node_tree
    tree.nodes.clear()
    out = node(tree, "ShaderNodeOutputWorld", (400, 0))
    bg = node(tree, "ShaderNodeBackground", (200, 0))
    sky = node(tree, "ShaderNodeTexSky", (0, 0))
    for kind in ("MULTIPLE_SCATTERING", "NISHITA", "SINGLE_SCATTERING"):
        try:
            sky.sky_type = kind
            break
        except TypeError:
            continue
    for attr, value in (("sun_disc", False), ("sun_elevation", math.radians(48)), ("sun_rotation", math.radians(140))):
        if hasattr(sky, attr):
            setattr(sky, attr, value)
    bg.inputs["Strength"].default_value = 0.3
    tree.links.new(sky.outputs[0], bg.inputs[0])
    tree.links.new(bg.outputs[0], out.inputs[0])

    sun = bpy.data.lights.new("Sun", "SUN")
    sun.energy = 4.2
    sun.angle = math.radians(1.2)
    sun.color = (1.0, 0.95, 0.88)
    obj = bpy.data.objects.new("Sun", sun)
    scene.collection.objects.link(obj)
    obj.rotation_euler = T(18, 28, 14).normalized().to_track_quat("Z", "Y").to_euler()


# --------------------------------------------------------------- camera path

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


def build_camera(scene, cut, fade_nodes, variant):
    cam_data = bpy.data.cameras.new("Camera")
    cam_data.angle = math.radians(variant["angle"])
    cam_data.shift_x, cam_data.shift_y = variant["shift"]
    scene.render.resolution_x, scene.render.resolution_y = variant["size"]
    cam_data.clip_start = 0.1
    cam_data.clip_end = 600
    camera = bpy.data.objects.new("Camera", cam_data)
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
    for frame in range(FRAME_COUNT):
        u = frame / (FRAME_COUNT - 1)
        camera.location = T(*catmull_rom_centripetal(positions, u))
        target.location = T(*catmull_rom_centripetal(targets, u))
        camera.keyframe_insert("location", frame=frame)
        target.keyframe_insert("location", frame=frame)

        stop_distance = abs(frame / FRAMES_PER_SWOOP - CUTAWAY_STOP)
        t = min(1.0, max(0.0, 1 - stop_distance * 1.6))
        lift = t * t * (3 - 2 * t)
        opacity = min(1.0, max(0.0, 1 - lift / 0.6))
        cut.location = (0, 0, lift * 14)
        cut.keyframe_insert("location", frame=frame)
        for value in fade_nodes:
            value.outputs[0].default_value = opacity
            value.outputs[0].keyframe_insert("default_value", frame=frame)
        hidden = opacity <= 0
        for obj in cut.children_recursive:
            obj.hide_render = hidden
            obj.keyframe_insert("hide_render", frame=frame)
    for obj in (camera, target, cut):
        for curve in obj.animation_data.action.fcurves if hasattr(obj.animation_data.action, "fcurves") else []:
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"


def bake_rotations(cut):
    """Box-projected textures follow each mesh's own axes, so turn every part's rotation and scale
    into its vertices. Then a side wall's bricks run the same way as the front wall's."""
    bpy.context.view_layer.update()
    cutaway_parts = set(cut.children_recursive)
    for obj in list(collection().objects):
        if obj.type != "MESH":
            continue
        world = obj.matrix_world.copy()
        in_cutaway = obj in cutaway_parts
        obj.parent = None
        obj.data.transform(world.to_3x3().to_4x4())
        obj.matrix_world = Matrix.Translation(world.translation)
        if in_cutaway:
            obj.parent = cut


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    scene = reset()
    ref = empty("TextureFrame")
    cut = empty("Cutaway")
    m = Materials(ref, fade=False).build()
    cut_materials = Materials(cut, fade=True)
    mc = cut_materials.build()
    mc["lawn"] = None
    m["lawn"] = Materials(ref, fade=False).lawn()

    build_lighting(scene)
    build_site(m)
    build_ground_floor(m)
    build_interior(m)
    build_wing(m)
    build_porch(m)
    build_patio(m)
    build_chimney(m)
    build_upper(mc, cut)
    bake_rotations(cut)
    name = args[args.index("--variant") + 1] if "--variant" in args else "wide"
    build_camera(scene, cut, cut_materials.fade_nodes, VARIANTS[name])
    out_dir = RENDER_DIR / name

    out_dir.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(ASSETS / f"tour-{name}.blend"))
    if "--still" in args:
        frames = [int(f) for f in args[args.index("--still") + 1].split(",")]
        if "--samples" in args:
            scene.cycles.samples = int(args[args.index("--samples") + 1])
        if "--percent" in args:
            scene.render.resolution_percentage = int(args[args.index("--percent") + 1])
        for frame in frames:
            scene.frame_set(frame)
            scene.render.filepath = str(out_dir / f"still_{frame:04d}.png")
            bpy.ops.render.render(write_still=True)
    if "--render" in args:
        scene.render.filepath = str(out_dir / "frame_")
        bpy.ops.render.render(animation=True)


main()
