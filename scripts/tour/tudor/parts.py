"""Tudor Revival parts for the house tour: reusable Blender builders, no scene, no render.

Import from a Blender script (nothing runs at import):

    sys.path.insert(0, str(REPO / "scripts/tour/tudor"))
    import parts
    root = parts.leaded_casement(1.6, 1.5, lights=3)
    root.location = (2.0, -5.0, 1.0)     # the integrator places, rotates and parents

Conventions (see README.md):
- Blender axes, metres, z up. Every part is built at the origin and faces -Y, like Poly Haven
  models. Wall-mounted parts put the wall's outer face on the plane y = 0; the wall runs into +y.
- Each function returns a root empty at the origin with the meshes parented to it (identity
  transforms, so nothing is rotated or scaled). Custom properties on the root give the sizes the
  integrator needs, such as the rough opening to cut in a wall.
- Materials are placeholders named by slot (brick, stucco, timber, stone, slate, glass, lead, iron,
  copper, clay, bark, leaf, door_wood, plus curtain, interior, glow, paving, mulch). Map them by
  material name.
- Every face carries a FACE float attribute `piece_rand` (0..1), the same for one brick, slate,
  timber, plank or stone, for per-piece tone and roughness variation. Every mesh has metre-scale
  UVs (`UVMap`, 1 unit = 1 m, box projected per face, or per piece with a random offset).
"""

import math
import pathlib
import random
import sys

REPO = pathlib.Path(__file__).resolve().parents[3]
ASSETS = REPO / ".tour-assets"
TUDOR = ASSETS / "tudor"

if (ASSETS / "pylib").exists() and str(ASSETS / "pylib") not in sys.path:
    sys.path.insert(0, str(ASSETS / "pylib"))

import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

# Viewport colours only, so a part is readable before the integrator maps real materials.
SLOTS = {
    "brick": (0.33, 0.13, 0.08), "stucco": (0.80, 0.76, 0.66), "timber": (0.07, 0.05, 0.035),
    "stone": (0.72, 0.66, 0.55), "slate": (0.15, 0.17, 0.17), "glass": (0.6, 0.66, 0.66),
    "lead": (0.10, 0.10, 0.11), "iron": (0.025, 0.025, 0.025), "copper": (0.55, 0.30, 0.17),
    "clay": (0.42, 0.18, 0.09), "bark": (0.10, 0.08, 0.06), "leaf": (0.08, 0.14, 0.04),
    "door_wood": (0.17, 0.09, 0.05), "curtain": (0.78, 0.72, 0.60), "interior": (0.05, 0.04, 0.03),
    "glow": (1.0, 0.62, 0.3), "paving": (0.55, 0.48, 0.38), "mulch": (0.12, 0.07, 0.04),
    "leaf_core": (0.03, 0.05, 0.02), "leaf_dry": (0.35, 0.24, 0.12),
}


def slot(name):
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.diffuse_color = (*SLOTS.get(name, (0.5, 0.5, 0.5)), 1)
    return mat


def rng_for(kind, seed):
    return random.Random(f"{kind}-{seed}")


# ------------------------------------------------------------------- geometry

def clip(poly, a, b, c):
    """Keep the part of a convex 2D polygon where a*x + b*y + c >= 0 (Sutherland-Hodgman)."""
    out = []
    count = len(poly)
    for i in range(count):
        p, q = poly[i], poly[(i + 1) % count]
        fp = a * p[0] + b * p[1] + c
        fq = a * q[0] + b * q[1] + c
        if fp >= 0:
            out.append(p)
        if (fp >= 0) != (fq >= 0):
            t = fp / (fp - fq)
            out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return out


def half_plane(p0, p1):
    """The half-plane to the left of the line p0 -> p1, as (a, b, c) for clip()."""
    a, b = -(p1[1] - p0[1]), p1[0] - p0[0]
    return a, b, -(a * p0[0] + b * p0[1])


def clip_all(poly, planes):
    for plane in planes:
        if len(poly) < 3:
            return []
        poly = clip(poly, *plane)
    return poly if len(poly) >= 3 else []


def rect_planes(x0, x1, z0, z1):
    return [(1, 0, -x0), (-1, 0, x1), (0, 1, -z0), (0, -1, z1)]


def poly_area(poly):
    return 0.5 * sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
                     for i in range(len(poly)))


def strip(points, width):
    """Quads (as 2D polygons) along a polyline, `width` wide, mitred at the joints."""
    half = width / 2
    left, right = [], []
    count = len(points)
    for i, p in enumerate(points):
        a = points[max(i - 1, 0)]
        b = points[min(i + 1, count - 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        length = math.hypot(tx, ty) or 1
        nx, ny = -ty / length, tx / length
        scale = 1.0
        if 0 < i < count - 1:
            ax, ay = p[0] - points[i - 1][0], p[1] - points[i - 1][1]
            la = math.hypot(ax, ay) or 1
            scale = 1 / max(0.3, (-ay / la) * nx + (ax / la) * ny)
        left.append((p[0] + nx * half * scale, p[1] + ny * half * scale))
        right.append((p[0] - nx * half * scale, p[1] - ny * half * scale))
    return [[right[i], right[i + 1], left[i + 1], left[i]] for i in range(count - 1)]


def offset_path(path, closed=False):
    """Unit left normals of a 2D path, mitred (scaled by 1/cos) at the joints."""
    count = len(path)
    normals = []
    for i in range(count):
        dirs = []
        if closed or i > 0:
            p, q = path[i - 1], path[i]
            dirs.append((q[0] - p[0], q[1] - p[1]))
        if closed or i < count - 1:
            p, q = path[i], path[(i + 1) % count]
            dirs.append((q[0] - p[0], q[1] - p[1]))
        ns = []
        for dx, dz in dirs:
            length = math.hypot(dx, dz) or 1
            ns.append((-dz / length, dx / length))
        mx = sum(n[0] for n in ns) / len(ns)
        mz = sum(n[1] for n in ns) / len(ns)
        length = math.hypot(mx, mz) or 1
        mx, mz = mx / length, mz / length
        cos = max(0.25, mx * ns[0][0] + mz * ns[0][1])
        normals.append((mx / cos, mz / cos))
    return normals


class Mesh:
    """Collects verts and faces, each face with a material slot, a piece_rand value and optional UVs."""

    def __init__(self):
        self.verts = []
        self.faces = []
        self.slots = []

    def mark(self):
        return len(self.verts)

    def v(self, co):
        self.verts.append(Vector(co))
        return len(self.verts) - 1

    def f(self, idx, slot_name, rand=0.0, uv=None):
        if slot_name not in self.slots:
            self.slots.append(slot_name)
        self.faces.append((tuple(idx), self.slots.index(slot_name), rand, uv))

    def transform(self, matrix, start=0):
        for i in range(start, len(self.verts)):
            self.verts[i] = matrix @ self.verts[i]

    def deform(self, fn, start=0):
        for i in range(start, len(self.verts)):
            self.verts[i] = Vector(fn(self.verts[i]))

    # Solids --------------------------------------------------------------
    def loft(self, rings, slot_name, rand=0.0, closed_section=True, closed_path=False, caps=True):
        """rings[k][i]: section point k at path point i. Quads join neighbours both ways."""
        ids = [[self.v(p) for p in ring] for ring in rings]
        sections, length = len(ids), len(ids[0])
        for k in range(sections if closed_section else sections - 1):
            a, b = ids[k], ids[(k + 1) % sections]
            for i in range(length if closed_path else length - 1):
                j = (i + 1) % length
                self.f((a[i], a[j], b[j], b[i]), slot_name, rand)
        if caps and not closed_path and closed_section:
            self.f([ids[k][0] for k in range(sections)], slot_name, rand)
            self.f([ids[k][-1] for k in reversed(range(sections))], slot_name, rand)

    def prism(self, front, offset, slot_name, rand=0.0):
        """A closed solid from a 3D polygon and its copy moved by offset."""
        offset = Vector(offset)
        back = [Vector(p) + offset for p in front]
        self.loft([list(front), back], slot_name, rand, closed_section=False, closed_path=True, caps=False)
        a = [self.v(p) for p in front]
        b = [self.v(p) for p in back]
        self.f(a, slot_name, rand)
        self.f(list(reversed(b)), slot_name, rand)

    def prism_xz(self, poly, y0, y1, slot_name, rand=0.0):
        """2D polygon in the wall plane (x, z), extruded from y0 to y1."""
        self.prism([(x, y0, z) for x, z in poly], (0, y1 - y0, 0), slot_name, rand)

    def prism_xy(self, poly, z0, z1, slot_name, rand=0.0):
        """2D polygon in plan (x, y), extruded from z0 to z1."""
        self.prism([(x, y, z0) for x, y in poly], (0, 0, z1 - z0), slot_name, rand)

    def prism_yz(self, poly, x0, x1, slot_name, rand=0.0):
        """2D section (y, z), extruded along x from x0 to x1."""
        self.prism([(x0, y, z) for y, z in poly], (x1 - x0, 0, 0), slot_name, rand)

    def box(self, lo, hi, slot_name, rand=0.0):
        (x0, y0, z0), (x1, y1, z1) = lo, hi
        self.prism_xz([(x0, z0), (x1, z0), (x1, z1), (x0, z1)], y0, y1, slot_name, rand)

    def sweep(self, path, section, slot_name, rand=0.0, y0=0.0, closed_path=False):
        """Sweep a section along a path in the wall plane. path: (x, z) points. section: (d, n)
        points, d out of the wall (toward -y, measured from y0) and n along the path's left normal."""
        normals = offset_path(path, closed_path)
        rings = []
        for d, n in section:
            rings.append([(p[0] + n * m[0], y0 - d, p[1] + n * m[1]) for p, m in zip(path, normals)])
        self.loft(rings, slot_name, rand, closed_section=True, closed_path=closed_path)

    def cylinder(self, base, height, radius, slot_name, rand=0.0, top_radius=None, segments=12, axis="z", cap=True):
        top_radius = radius if top_radius is None else top_radius
        rings = []
        for r, h in ((radius, 0.0), (top_radius, height)):
            ring = []
            for s in range(segments):
                a = s / segments * math.tau
                c, d = math.cos(a) * r, math.sin(a) * r
                if axis == "z":
                    ring.append((base[0] + c, base[1] + d, base[2] + h))
                elif axis == "y":
                    ring.append((base[0] + c, base[1] + h, base[2] + d))
                else:
                    ring.append((base[0] + h, base[1] + c, base[2] + d))
            rings.append(ring)
        ids = [[self.v(p) for p in ring] for ring in rings]
        for i in range(segments):
            j = (i + 1) % segments
            self.f((ids[0][i], ids[0][j], ids[1][j], ids[1][i]), slot_name, rand)
        if cap:
            self.f(ids[0], slot_name, rand)
            self.f(list(reversed(ids[1])), slot_name, rand)

    def lathe(self, profile, base, slot_name, rand=0.0, segments=20):
        """Revolve (radius, height) profile points around a vertical axis at base."""
        rings = []
        for r, h in profile:
            rings.append([(base[0] + math.cos(s / segments * math.tau) * r,
                           base[1] + math.sin(s / segments * math.tau) * r, base[2] + h) for s in range(segments)])
        self.loft(rings, slot_name, rand, closed_section=False, closed_path=True, caps=False)

    # Output --------------------------------------------------------------
    def build(self, name, bevel=0.0, segments=2, smooth=False, uv_random=False, seed=0):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([tuple(v) for v in self.verts], [], [f[0] for f in self.faces])
        for s in self.slots:
            mesh.materials.append(slot(s))
        count = len(mesh.polygons)
        mesh.polygons.foreach_set("material_index", [f[1] for f in self.faces])
        attr = mesh.attributes.new("piece_rand", "FLOAT", "FACE")
        attr.data.foreach_set("value", [f[2] for f in self.faces])
        mesh.polygons.foreach_set("use_smooth", [smooth] * count)
        uv_layer = mesh.uv_layers.new(name="UVMap")
        uvs = []
        jitter = {}
        rnd = random.Random(seed)
        for poly, face in zip(mesh.polygons, self.faces):
            if face[3] is not None:
                uvs.extend(c for uv in face[3] for c in uv)
                continue
            # Planar projection in the face's own plane (u level, v up the face): no streaks on
            # steep roof planes, and walls read x across and z up.
            n = poly.normal
            up = Vector((0, 1, 0)) if abs(n.z) > 0.95 else Vector((0, 0, 1))
            tu = up.cross(n).normalized()
            tv = n.cross(tu)
            if uv_random:
                key = face[2]
                if key not in jitter:
                    jitter[key] = (rnd.random() * 7, rnd.random() * 7)
                ox, oy = jitter[key]
            else:
                ox = oy = 0.0
            for li in poly.loop_indices:
                co = mesh.vertices[mesh.loops[li].vertex_index].co
                uvs.extend((co.dot(tu) + ox, co.dot(tv) + oy))
        uv_layer.data.foreach_set("uv", uvs)
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(mesh)
        bm.free()
        mesh.validate()
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        if bevel > 0.0005:
            mod = obj.modifiers.new("Bevel", "BEVEL")
            mod.width = bevel
            mod.segments = segments
            mod.limit_method = "ANGLE"
            mod.harden_normals = False
        return obj


def part(name, objects, **props):
    root = bpy.data.objects.new(name, None)
    root.empty_display_size = 0.5
    bpy.context.collection.objects.link(root)
    for obj in objects:
        if obj is not None:
            obj.parent = root
    for key, value in props.items():
        root[key] = value
    return root


def attach(child, parent, location=(0, 0, 0)):
    child.parent = parent
    child.location = location
    return child


# ------------------------------------------------------------------ windows

def _lights(width, lights, mullion):
    across = lights if isinstance(lights, int) else lights[0]
    up = 1 if isinstance(lights, int) else lights[1]
    lw = (width - (across - 1) * mullion) / across
    return across, up, lw


def _came_strip(p0, p1, width):
    dx, dz = p1[0] - p0[0], p1[1] - p0[1]
    length = math.hypot(dx, dz)
    nx, nz = -dz / length * width / 2, dx / length * width / 2
    return [(p0[0] - nx, p0[1] - nz), (p1[0] - nx, p1[1] - nz), (p1[0] + nx, p1[1] + nz), (p0[0] + nx, p0[1] + nz)]


def leaded_glass(mesh, x0, x1, z0, z1, y, cames, rnd, quarry=(0.11, 0.17), came=0.008):
    """Lead cames and per-quarry glass for one light. Each quarry is tilted a fraction of a degree,
    as old leaded glass is, so reflections break up."""
    planes = rect_planes(x0, x1, z0, z1)
    qw, qh = quarry
    cells, lines = [], []
    if cames == "diamond":
        def to_xz(u, v):
            return (x0 + qw * (u + v) / 2, z0 + qh * (u - v) / 2)
        umax = int((x1 - x0) / qw + (z1 - z0) / qh) + 2
        vmin, vmax = -int((z1 - z0) / qh) - 2, int((x1 - x0) / qw) + 2
        for k in range(-1, umax):
            for m in range(vmin, vmax):
                cells.append([to_xz(k, m), to_xz(k + 1, m), to_xz(k + 1, m + 1), to_xz(k, m + 1)])
        for k in range(-1, umax + 1):
            lines.append((to_xz(k, vmin - 1), to_xz(k, vmax + 1)))
        for m in range(vmin - 1, vmax + 2):
            lines.append((to_xz(-2, m), to_xz(umax + 1, m)))
    else:
        cols = max(1, round((x1 - x0) / 0.13))
        rows = max(1, round((z1 - z0) / 0.19))
        xs = [x0 + (x1 - x0) * i / cols for i in range(cols + 1)]
        zs = [z0 + (z1 - z0) * j / rows for j in range(rows + 1)]
        cells = [[(xs[i], zs[j]), (xs[i + 1], zs[j]), (xs[i + 1], zs[j + 1]), (xs[i], zs[j + 1])]
                 for i in range(cols) for j in range(rows)]
        lines = [((x, z0 - 1), (x, z1 + 1)) for x in xs[1:-1]] + [((x0 - 1, z), (x1 + 1, z)) for z in zs[1:-1]]
    glass_t = 0.0035
    for cell in cells:
        poly = clip_all(cell, planes)
        if not poly or abs(poly_area(poly)) < 1e-5:
            continue
        cx = sum(p[0] for p in poly) / len(poly)
        cz = sum(p[1] for p in poly) / len(poly)
        a, b = rnd.uniform(-0.009, 0.009), rnd.uniform(-0.009, 0.009)
        front = [(x, y - glass_t / 2 + a * (x - cx) + b * (z - cz), z) for x, z in poly]
        mesh.prism(front, (0, glass_t, 0), "glass", rnd.random())
    if cames:
        for p0, p1 in lines:
            poly = clip_all(_came_strip(p0, p1, came), planes)
            if poly:
                mesh.prism_xz(poly, y - 0.0055, y + 0.0055, "lead")
    border = 0.012
    for poly in ([(x0, z0), (x1, z0), (x1, z0 + border), (x0, z0 + border)],
                 [(x0, z1 - border), (x1, z1 - border), (x1, z1), (x0, z1)],
                 [(x0, z0), (x0 + border, z0), (x0 + border, z1), (x0, z1)],
                 [(x1 - border, z0), (x1, z0), (x1, z1), (x1 - border, z1)]):
        mesh.prism_xz(poly, y - 0.006, y + 0.006, "lead")


def casement_frame(mesh, x0, x1, z0, z1, y, bar=0.024, handle=True):
    """A thin wrought iron opening casement around one light, just in front of the glass."""
    for poly in ([(x0, z0), (x1, z0), (x1, z0 + bar), (x0, z0 + bar)],
                 [(x0, z1 - bar), (x1, z1 - bar), (x1, z1), (x0, z1)],
                 [(x0, z0), (x0 + bar, z0), (x0 + bar, z1), (x0, z1)],
                 [(x1 - bar, z0), (x1, z0), (x1, z1), (x1 - bar, z1)]):
        mesh.prism_xz(poly, y - 0.014, y - 0.002, "iron")
    if handle:
        zc = z0 + (z1 - z0) * 0.45
        mesh.box((x1 - bar - 0.006, y - 0.03, zc - 0.05), (x1 - bar + 0.008, y - 0.014, zc + 0.05), "iron")
        mesh.box((x1 - bar - 0.07, y - 0.04, zc - 0.007), (x1 - bar + 0.004, y - 0.028, zc + 0.007), "iron")


def curtains(mesh, x0, x1, z0, z1, y, rnd, cover=0.32):
    """Two pleated curtains drawn to the sides, so a window doesn't read as a black hole."""
    width = x1 - x0
    for side in (-1, 1):
        cw = width * cover * rnd.uniform(0.8, 1.15)
        xs = (x0, x0 + cw) if side < 0 else (x1 - cw, x1)
        cols = max(8, int(cw / 0.02))
        rows = 6
        start = mesh.mark()
        for j in range(rows + 1):
            z = z0 + (z1 - z0) * j / rows
            for i in range(cols + 1):
                t = i / cols
                x = xs[0] + (xs[1] - xs[0]) * t
                pleat = 0.025 * math.sin(t * cw / 0.11 * math.tau + side)
                mesh.v((x, y + pleat, z))
        for j in range(rows):
            for i in range(cols):
                a = start + j * (cols + 1) + i
                mesh.f((a, a + 1, a + cols + 2, a + cols + 1), "curtain", 0.3)


def room_box(mesh, x0, x1, z0, z1, y0, depth):
    """A dim room behind the glass: back wall, floor, ceiling and sides, faces pointing inward."""
    y1 = y0 + depth
    pad = 0.25
    a, b = x0 - pad, x1 + pad
    c, d = z0 - 0.6, z1 + 0.3
    quads = [
        [(a, y1, c), (b, y1, c), (b, y1, d), (a, y1, d)],
        [(a, y0, c), (b, y0, c), (b, y1, c), (a, y1, c)],
        [(a, y0, d), (a, y1, d), (b, y1, d), (b, y0, d)],
        [(a, y0, c), (a, y1, c), (a, y1, d), (a, y0, d)],
        [(b, y0, c), (b, y0, d), (b, y1, d), (b, y1, c)],
    ]
    for q in quads:
        mesh.f([mesh.v(p) for p in q], "interior", 0.5)


def label_mould(mesh, x0, x1, z, drop, slot_name="stone", rand=0.5, stops=True):
    """A hood (label) mould over an opening: across the top and returning down at both ends."""
    path = [(x0, z - drop), (x0, z), (x1, z), (x1, z - drop)]
    section = [(0.0, 0.0), (0.032, 0.0), (0.05, 0.018), (0.072, 0.04), (0.075, 0.075), (0.0, 0.118)]
    mesh.sweep(path, section, slot_name, rand)
    if stops:
        for xa, xb in ((x0 - 0.122, x0 + 0.004), (x1 - 0.004, x1 + 0.122)):
            mesh.box((xa, -0.08, z - drop - 0.085), (xb, 0.0, z - drop + 0.002), slot_name, rand)


def sill_profile(projection=0.06, thickness=0.055, depth=0.25, proud=0.015):
    """Section (y, z) of a weathered stone sill with a drip groove. Top back edge at (depth, 0)."""
    yn = -(projection + proud)
    return [(depth, 0.0), (0.0, 0.0), (yn, -0.016), (yn, -thickness), (yn + 0.02, -thickness),
            (yn + 0.02, -thickness + 0.01), (yn + 0.032, -thickness + 0.01), (yn + 0.032, -thickness),
            (depth, -thickness)]


def leaded_casement(width=1.6, height=1.45, lights=3, cames="diamond", stone_surround=True, transom=False,
                    reveal=0.18, label=True, interior="curtains", seed=0, name="casement"):
    """A group of leaded casements set `reveal` back in the wall, between stone (or oak) mullions.

    width, height: the daylight opening of the whole group (mullions included), sill top to head.
    lights: lights across, or (across, tiers) with stone transoms between tiers.
    cames: "diamond", "grid" or None. transom: adds a transom light across the top third.
    Origin: centre of the opening at sill-top level, on the wall face. Rough opening in props."""
    rnd = rng_for(name, seed)
    stone = "stone" if stone_surround else "timber"
    jw = 0.14 if stone_surround else 0.11
    mw = 0.10 if stone_surround else 0.085
    ch = 0.03 if stone_surround else 0.012
    proud = 0.015
    depth = reveal + 0.07
    W, H = width, height
    across, up, lw = _lights(W, lights, mw)
    surround, glazing, extra = Mesh(), Mesh(), Mesh()

    # Jambs and head: one swept profile so the chamfer mitres at the corners.
    path = [(-W / 2, 0.0), (-W / 2, H), (W / 2, H), (W / 2, 0.0)]
    section = [(proud, jw), (proud, ch), (proud - ch, 0.0), (-depth, 0.0), (-depth, jw)]
    surround.sweep(path, section, stone, rnd.random())

    # Mullions: chamfered both sides, glass in the middle of their depth.
    xs = [-W / 2 + lw * (i + 1) + mw * i for i in range(across - 1)]
    for x in xs:
        poly = [(x + ch, -proud), (x + mw - ch, -proud), (x + mw, -proud + ch), (x + mw, depth),
                (x, depth), (x, -proud + ch)]
        surround.prism_xy(poly, 0.0, H, stone, rnd.random())

    # Tiers: transoms (stone) across the whole width.
    tiers = []
    th = mw
    if transom:
        splits = [H * 0.68]
    else:
        splits = [H * (k + 1) / up for k in range(up - 1)]
    z = 0.0
    for s in splits:
        tiers.append((z, s - th / 2))
        z = s + th / 2
        sec = [(-proud, s - th / 2 + ch), (-proud + ch, s - th / 2), (depth, s - th / 2), (depth, s + th / 2),
               (-proud + ch, s + th / 2), (-proud, s + th / 2 - ch)]
        surround.prism_yz(sec, -W / 2, W / 2, stone, rnd.random())
    tiers.append((z, H))

    # Sill with horns past the jambs.
    horn = 0.05
    surround.prism_yz(sill_profile(depth=depth, proud=proud), -W / 2 - jw - horn, W / 2 + jw + horn, stone,
                      rnd.random())
    if label and stone_surround:
        label_mould(surround, -W / 2 - jw, W / 2 + jw, H + jw, 0.24, stone, rnd.random())

    # Glass, cames and opening casements in the lower tier.
    gy = reveal
    for i in range(across):
        x0 = -W / 2 + i * (lw + mw)
        x1 = x0 + lw
        for t, (z0, z1) in enumerate(tiers):
            leaded_glass(glazing, x0 - 0.01, x1 + 0.01, z0 - 0.01, z1 + 0.01, gy, cames, rnd)
            if t == 0 and (z1 - z0) > 0.5:
                casement_frame(glazing, x0 + 0.004, x1 - 0.004, z0 + 0.004, z1 - 0.004, gy,
                               handle=(i % 2 == 0))

    if interior:
        if interior == "curtains":
            curtains(extra, -W / 2, W / 2, 0.0, H, depth + 0.1, rnd)
        room_box(extra, -W / 2, W / 2, 0.0, H, depth + 0.02, 0.9)

    objs = [surround.build(f"{name}_surround", bevel=0.006 if stone_surround else 0.004),
            glazing.build(f"{name}_glazing"),
            extra.build(f"{name}_interior") if extra.faces else None]
    return part(name, objs, opening_width=W + 2 * jw, opening_bottom=-0.055, opening_top=H + jw,
                glass_depth=gy, wall_depth_min=depth)


# --------------------------------------------------------------------- doors

class TudorArch:
    """A four-centred (Tudor) arch over an opening `width` wide whose apex is `rise` above the
    springing line. Small haunch arcs (radius r1) turn through `theta`, then large arcs meet at a
    point. Outlines at an offset share the same centres, so mouldings stay parallel."""

    def __init__(self, width, rise, r1_frac=0.17, theta_deg=62):
        self.half = width / 2
        self.r1 = width * r1_frac
        self.theta = math.radians(theta_deg)
        c1x = self.half - self.r1
        px = c1x + self.r1 * math.cos(self.theta)
        pz = self.r1 * math.sin(self.theta)
        top = pz + px / math.tan(self.theta)
        if rise >= top:
            raise ValueError(f"rise {rise:.2f} too tall for this arch (max {top:.2f}); lower theta_deg")
        lo, hi = max(self.r1, px / (1 + math.cos(self.theta))) * 1.0001, width * 200
        for _ in range(80):
            mid = (lo + hi) / 2
            if self._apex(mid, px, pz) < rise:
                lo = mid
            else:
                hi = mid
        self.R = (lo + hi) / 2
        self.c1 = (c1x, 0.0)
        self.c2 = (px - self.R * math.cos(self.theta), pz - self.R * math.sin(self.theta))
        self.rise = rise

    def _apex(self, R, px, pz):
        c2x = px - R * math.cos(self.theta)
        c2z = pz - R * math.sin(self.theta)
        psi = math.acos(max(-1.0, min(1.0, -c2x / R)))
        return c2z + R * math.sin(psi)

    def outline(self, offset=0.0, springing=0.0, bottom=None, n1=6, n2=10):
        """Points from the bottom of the left jamb, over the arch, to the bottom of the right jamb.
        Every offset gives the same number of points, so outlines can be lofted together."""
        r1, R = self.r1 + offset, self.R + offset
        right = []
        for i in range(n1 + 1):
            a = self.theta * i / n1
            right.append((self.c1[0] + r1 * math.cos(a), self.c1[1] + r1 * math.sin(a)))
        psi_apex = math.acos(max(-1.0, min(1.0, -self.c2[0] / R)))
        for i in range(1, n2 + 1):
            a = self.theta + (psi_apex - self.theta) * i / n2
            right.append((self.c2[0] + R * math.cos(a), self.c2[1] + R * math.sin(a)))
        right[-1] = (0.0, right[-1][1])
        arch = [(-x, z) for x, z in right] + list(reversed(right[:-1]))
        arch = [(x, z + springing) for x, z in arch]
        if bottom is not None:
            arch = [(arch[0][0], bottom)] + arch + [(arch[-1][0], bottom)]
        return arch

    def top_at(self, outline, x):
        """Height of an outline's arch part above x."""
        best = None
        for (xa, za), (xb, zb) in zip(outline, outline[1:]):
            if min(xa, xb) - 1e-9 <= x <= max(xa, xb) + 1e-9 and abs(xb - xa) > 1e-9:
                z = za + (zb - za) * (x - xa) / (xb - xa)
                best = z if best is None else max(best, z)
        return best


def _ring(points, y):
    return [(x, y, z) for x, z in points]


def torus(mesh, centre, major, minor, slot_name, tilt=0.0, segments=(16, 6), rand=0.0):
    """A ring in the x-z plane (hanging on a door), tilted out of the wall by `tilt` radians."""
    cx, cy, cz = centre
    rings = []
    for j in range(segments[1]):
        b = j / segments[1] * math.tau
        ring = []
        for i in range(segments[0]):
            a = i / segments[0] * math.tau
            r = major + minor * math.cos(b)
            x, z, y = r * math.cos(a), r * math.sin(a), minor * math.sin(b)
            y, z = y * math.cos(tilt) - z * math.sin(tilt), y * math.sin(tilt) + z * math.cos(tilt)
            ring.append((cx + x, cy + y, cz + z))
        rings.append(ring)
    mesh.loft(rings, slot_name, rand, closed_section=True, closed_path=True, caps=False)


def strap_hinge(mesh, x0, length, z, y, rnd, side=1):
    """A wrought iron strap hinge: tapering strap, spear end, nail heads and a pintle knuckle."""
    xe = x0 + side * length
    w0, w1 = 0.028, 0.019
    poly = [(x0, z - w0), (xe, z - w1), (xe, z - 0.036), (xe + side * 0.075, z), (xe, z + 0.036), (xe, z + w1),
            (x0, z + w0)]
    if side < 0:
        poly = list(reversed(poly))
    mesh.prism_xz(poly, y - 0.006, y, "iron", rnd.random())
    count = max(3, int(length / 0.13))
    for k in range(count):
        x = x0 + side * (0.05 + k * (length - 0.06) / (count - 1))
        mesh.cylinder((x, y - 0.0105, z), height=0.0045, radius=0.008, slot_name="iron", segments=6, axis="y",
                      top_radius=0.004)
    mesh.cylinder((x0 - side * 0.006, y - 0.02, z - 0.05), height=0.1, radius=0.016, slot_name="iron", segments=10)


def tudor_arch_door(width=1.05, height=2.3, depth=0.36, rise=None, speakeasy=True, step=True, hood=True,
                    seed=0, name="arch_door"):
    """A four-centred arch doorway in cast stone with a recessed oak plank door.

    width: clear opening. height: threshold to the arch apex. depth: wall thickness the surround
    fills (the door sits near the back). Origin: centre of the opening at threshold level on the
    wall face. The square-headed outer frame is the rough opening (props)."""
    rnd = rng_for(name, seed)
    W, H = width, height
    rise = rise if rise is not None else W * 0.27
    hs = H - rise
    arch = TudorArch(W, rise)
    frame_w, frame_top = 0.26, 0.22
    Wo = W + 2 * frame_w
    top = H + frame_top
    proud = 0.025
    o2, o1 = 0.12, 0.06
    stone, wood, metal = Mesh(), Mesh(), Mesh()

    # Outer frame: square head with spandrels, the arch cut from it at offset o2.
    outer = arch.outline(o2, hs, bottom=0.0)
    mid = len(outer) // 2
    left = outer[:mid + 1]
    right = outer[mid:]
    stone.prism_xz([(-Wo / 2, 0.0)] + left + [(0.0, top), (-Wo / 2, top)], -proud, depth, "stone", rnd.random())
    stone.prism_xz(right + [(Wo / 2, 0.0), (Wo / 2, top), (0.0, top)], -proud, depth, "stone", rnd.random())

    # Inner order: a face stepped back to the wall plane, a chamfer and the soffit.
    rings = [_ring(arch.outline(o2 + 0.002, hs, bottom=0.0), 0.0),
             _ring(arch.outline(o1, hs, bottom=0.0), 0.0),
             _ring(arch.outline(0.0, hs, bottom=0.0), 0.055),
             _ring(arch.outline(0.0, hs, bottom=0.0), depth),
             _ring(arch.outline(o2 + 0.002, hs, bottom=0.0), depth)]
    stone.loft(rings, "stone", rnd.random())
    if hood:
        label_mould(stone, -Wo / 2, Wo / 2, top, 0.32, "stone", rnd.random())

    # Oak door frame inside the soffit, and the plank door behind its face.
    fy = depth - 0.11
    rings = [_ring(arch.outline(0.0, hs, bottom=0.0), fy), _ring(arch.outline(-0.06, hs, bottom=0.0), fy),
             _ring(arch.outline(-0.06, hs, bottom=0.0), depth), _ring(arch.outline(0.0, hs, bottom=0.0), depth)]
    wood.loft(rings, "door_wood", rnd.random())
    leaf_outline = arch.outline(-0.055, hs, bottom=0.0)
    dy0, dy1 = depth - 0.075, depth - 0.025
    x_lo, x_hi = leaf_outline[0][0], leaf_outline[-1][0]
    planks = max(4, round((x_hi - x_lo) / 0.15))
    pw = (x_hi - x_lo) / planks
    gap = 0.005
    for k in range(planks):
        xa, xb = x_lo + k * pw + gap / 2, x_lo + (k + 1) * pw - gap / 2
        top_pts = [(x, z) for x, z in leaf_outline if xa < x < xb and z > hs - 0.01]
        poly = [(xa, 0.012), (xb, 0.012), (xb, arch.top_at(leaf_outline, xb))]
        poly += sorted(top_pts, key=lambda p: -p[0])
        poly.append((xa, arch.top_at(leaf_outline, xa)))
        jitter = rnd.uniform(-0.004, 0.003)
        wood.prism_xz(poly, dy0 + jitter, dy1, "door_wood", rnd.random())
    # Ironmongery on the door face.
    hinge_x = x_lo + 0.02
    for z in (0.32, hs - 0.18):
        strap_hinge(metal, hinge_x, (x_hi - x_lo) * 0.7, z, dy0, rnd)
    rx, rz = x_hi - 0.17, 1.02
    metal.cylinder((rx, dy0 - 0.006, rz), height=0.006, radius=0.05, slot_name="iron", segments=16, axis="y")
    torus(metal, (rx, dy0 - 0.02, rz - 0.048), 0.05, 0.0075, "iron", tilt=0.25)
    metal.box((rx - 0.012, dy0 - 0.02, rz - 0.008), (rx + 0.012, dy0 - 0.004, rz + 0.012), "iron")
    metal.box((rx - 0.016, dy0 - 0.008, rz - 0.21), (rx + 0.016, dy0, rz - 0.13), "iron")
    if speakeasy:
        sz, s = 1.58, 0.1
        metal.prism_xz([(-s, sz - s), (s, sz - s), (s, sz + s), (-s, sz + s)], dy0 - 0.002, dy0, "interior")
        for poly in ([(-s - 0.02, sz - s - 0.02), (s + 0.02, sz - s - 0.02), (s + 0.02, sz - s), (-s - 0.02, sz - s)],
                     [(-s - 0.02, sz + s), (s + 0.02, sz + s), (s + 0.02, sz + s + 0.02), (-s - 0.02, sz + s + 0.02)],
                     [(-s - 0.02, sz - s), (-s, sz - s), (-s, sz + s), (-s - 0.02, sz + s)],
                     [(s, sz - s), (s + 0.02, sz - s), (s + 0.02, sz + s), (s, sz + s)]):
            metal.prism_xz(poly, dy0 - 0.012, dy0, "iron")
        for x in (-0.05, 0.0, 0.05):
            metal.cylinder((x, dy0 - 0.012, sz - s), height=2 * s, radius=0.007, slot_name="iron", segments=8)
    objs = [stone.build(f"{name}_stone", bevel=0.007), wood.build(f"{name}_wood", bevel=0.004),
            metal.build(f"{name}_iron", bevel=0.0015, segments=1)]

    if step:
        st = Mesh()
        st.box((-W / 2 - 0.22, -0.4, -0.17), (W / 2 + 0.22, depth - 0.11, 0.0), "stone", rnd.random())
        objs.append(st.build(f"{name}_step", bevel=0.018, segments=3))
        th = Mesh()
        th.box((x_lo - 0.02, fy - 0.03, 0.0), (x_hi + 0.02, depth, 0.022), "door_wood", rnd.random())
        objs.append(th.build(f"{name}_threshold", bevel=0.004))
    return part(name, objs, opening_width=Wo, opening_bottom=0.0, opening_top=top, wall_depth_min=depth,
                springing=hs)


# ----------------------------------------------------------- half-timbering

def subtract_rect(poly, rect):
    """Convex pieces of a convex polygon outside an axis-aligned rectangle (x0, x1, z0, z1)."""
    x0, x1, z0, z1 = rect
    pieces = []
    rest = poly
    for plane_out, plane_in in (((-1, 0, x0), (1, 0, -x0)), ((1, 0, -x1), (-1, 0, x1)),
                                ((0, -1, z0), (0, 1, -z0)), ((0, 1, -z1), (0, -1, z1))):
        if len(rest) < 3:
            break
        out = clip(rest, *plane_out)
        if len(out) >= 3 and abs(poly_area(out)) > 1e-6:
            pieces.append(out)
        rest = clip(rest, *plane_in)
    return pieces


def _cut(polys, openings):
    for rect in openings:
        polys = [piece for poly in polys for piece in subtract_rect(poly, rect)]
    return polys


class Framer:
    """Lays oak members in the wall plane, each bowed a little, clipped to a region and kept out of
    openings, then extruded proud of the stucco."""

    def __init__(self, rnd, planes, openings=(), face=0.0, depth=0.08, bow=0.007):
        self.rnd = rnd
        self.planes = planes
        self.openings = list(openings)
        self.mesh = Mesh()
        self.face, self.depth, self.bow = face, depth, bow
        self.pegs = []

    def member(self, points, width, extra_planes=(), pegs=True, bow=None):
        rnd = self.rnd
        bow = self.bow if bow is None else bow
        if len(points) == 2:
            (ax, az), (bx, bz) = points
            length = math.hypot(bx - ax, bz - az)
            nx, nz = -(bz - az) / length, (bx - ax) / length
            amount = rnd.uniform(-bow, bow) * min(1.0, length / 2.5)
            points = []
            for i in range(5):
                t = i / 4
                b = amount * math.sin(math.pi * t)
                points.append((ax + (bx - ax) * t + nx * b, az + (bz - az) * t + nz * b))
        rand = rnd.random()
        lift = rnd.uniform(-0.004, 0.004)
        twist = rnd.uniform(-0.003, 0.003)
        placed = False
        quads = strip(points, width)
        for k, quad in enumerate(quads):
            for piece in _cut([clip_all(quad, list(self.planes) + list(extra_planes))], self.openings):
                if not piece:
                    continue
                t = k / max(1, len(quads) - 1)
                y0 = self.face + lift + twist * (t - 0.5)
                self.mesh.prism_xz(piece, y0, self.face + self.depth, "timber", rand)
                placed = True
        if placed and pegs:
            for p in (points[0], points[-1]):
                self.pegs.append(p)
        return placed

    def add_pegs(self, inset=0.07):
        for x, z in self.pegs:
            if any(o[0] - 0.02 < x < o[1] + 0.02 and o[2] - 0.02 < z < o[3] + 0.02 for o in self.openings):
                continue
            inside = all(a * x + b * z + c >= -0.02 for a, b, c in self.planes)
            if inside:
                self.mesh.cylinder((x, self.face - 0.004, z), height=0.012, radius=0.011, slot_name="timber",
                                   rand=self.rnd.random(), segments=8, axis="y")


def _posts_between(x0, x1, spacing):
    n = max(1, round((x1 - x0) / spacing))
    return [x0 + (x1 - x0) * i / n for i in range(n + 1)]


def _frame_openings(framer, openings, width):
    """Posts beside and rails over and under each opening."""
    for x0, x1, z0, z1 in openings:
        framer.openings.remove((x0, x1, z0, z1))
        framer.member([(x0 - width / 2, z0 - width), (x0 - width / 2, z1 + width)], width, pegs=False)
        framer.member([(x1 + width / 2, z0 - width), (x1 + width / 2, z1 + width)], width, pegs=False)
        framer.member([(x0, z1 + width / 2), (x1, z1 + width / 2)], width, pegs=False)
        framer.member([(x0, z0 - width / 2), (x1, z0 - width / 2)], width, pegs=False)
        # Later members stop at the outside of this framing.
        framer.openings.append((x0 - width, x1 + width, z0 - width, z1 + width))


def _fill_panel(framer, x0, x1, z0, z1, pattern, toward, stud, brace, close_spacing):
    """Fill one panel between posts with studs or braces."""
    if pattern == "close_studs":
        for x in _posts_between(x0, x1, close_spacing)[1:-1]:
            framer.member([(x, z0), (x, z1)], stud)
    elif pattern == "cross":
        framer.member([(x0, z0), (x1, z1)], brace)
        framer.face -= 0.002
        framer.member([(x1, z0), (x0, z1)], brace)
        framer.face += 0.002
    elif pattern == "braced":
        planes = rect_planes(x0, x1, z0, z1)
        pts = []
        for i in range(9):
            a = i / 8 * math.pi / 2
            fx = 1 - math.cos(a)
            fz = math.sin(a)
            if toward > 0:
                pts.append((x0 + (x1 - x0) * fx, z0 + (z1 - z0) * fz))
            else:
                pts.append((x1 - (x1 - x0) * fx, z0 + (z1 - z0) * fz))
        framer.member(pts, brace, extra_planes=planes, bow=0.0)


def half_timber_gable(span=7.0, rise=4.5, thickness=0.2, pattern="braced", post_spacing=1.2, rail_frac=0.42,
                      openings=(), seed=0, name="ht_gable"):
    """Half-timbering filling a gable triangle `span` wide and `rise` tall, with stucco set 2 cm back.

    pattern: "braced" (posts, a rail and curved braces), "close_studs" or "cross".
    openings: (x0, x1, z0, z1) rectangles kept clear and framed, for windows set into the gable.
    Origin: centre of the gable's base on the timber face (y = 0); stucco face at y = 0.02, back at
    y = thickness."""
    rnd = rng_for(name, seed)
    S, R = span, rise
    rw, sill_h, rail_h, stud, brace = 0.2, 0.22, 0.18, 0.16, 0.14
    tri = [half_plane((S / 2, 0), (0, R)), half_plane((0, R), (-S / 2, 0)), (0, 1, 0)]
    framer = Framer(rnd, tri, openings)
    framer.member([(-S / 2 - 0.2, sill_h / 2), (S / 2 + 0.2, sill_h / 2)], sill_h, bow=0.004)
    L = math.hypot(S / 2, R)
    for side in (-1, 1):
        # Rafter centre line, rw/2 inside the rake, plumb-cut at the apex and sitting on the sill.
        dx, dz = -side * (S / 2) / L, R / L
        ix, iz = -side * R / L, -(S / 2) / L
        a = (side * S / 2 + ix * rw / 2 - dx * 0.5, iz * rw / 2 - dz * 0.5)
        b = (ix * rw / 2 + dx * 0.5, R + iz * rw / 2 + dz * 0.5)
        framer.member([a, b], rw, extra_planes=[(side, 0, 0), (0, 1, -sill_h)], bow=0.004)
    # Inner region: above the sill, inside the rafters.
    inner = [(0, 1, -sill_h)]
    for p0, p1 in (((S / 2, 0), (0, R)), ((0, R), (-S / 2, 0))):
        a, b, c = half_plane(p0, p1)
        norm = math.hypot(a, b)
        inner.append((a, b, c - rw * norm))
    framer.planes = tri + inner
    _frame_openings(framer, list(openings), stud)
    zr = R * rail_frac
    rail_top = zr + rail_h / 2
    rail_bot = zr - rail_h / 2
    framer.member([(-S / 2, zr), (S / 2, zr)], rail_h)
    # King post, then posts at post_spacing either side.
    framer.member([(0, sill_h), (0, rail_bot)], rw)
    framer.member([(0, rail_top), (0, R)], rw)
    half_w = S / 2 * (1 - rail_bot / R) - rw
    xs = [x for x in _posts_between(0, half_w, post_spacing)[1:]]
    xs = [x for x in xs if x < half_w - 0.25]
    for x in xs:
        for sx in (-x, x):
            framer.member([(sx, sill_h), (sx, rail_bot)], stud)
    # Lower panels.
    edges = [0.0] + xs + [S / 2 * (1 - (rail_bot + sill_h) / 2 / R)]
    for i in range(len(edges) - 1):
        a = edges[i] + (rw / 2 if i == 0 else stud / 2)
        b = edges[i + 1] - (stud / 2 if i + 1 < len(edges) - 1 else 0)
        for side in (-1, 1):
            x0, x1 = (a, b) if side > 0 else (-b, -a)
            if pattern == "braced" and i > 0:
                # Arch braces frame the middle; the outer panels get a plain stud.
                framer.member([((x0 + x1) / 2, sill_h), ((x0 + x1) / 2, rail_bot)], stud)
            else:
                _fill_panel(framer, x0, x1, sill_h, rail_bot, pattern, -side, stud, brace, 0.45)
    # Upper panels: studs between rail and rafters.
    upper_half = S / 2 * (1 - rail_top / R) - rw
    spacing = 0.45 if pattern == "close_studs" else 0.7
    for x in _posts_between(0, upper_half, spacing)[1:]:
        if x < upper_half - 0.12:
            for sx in (-x, x):
                framer.member([(sx, rail_top), (sx, R)], stud)
    framer.add_pegs()
    timber = framer.mesh.build(f"{name}_timber", bevel=0.006)
    infill = Mesh()
    for poly in _cut([[(-S / 2, 0.0), (S / 2, 0.0), (0.0, R)]], openings):
        infill.prism_xz(poly, 0.02, thickness, "stucco", rnd.random())
    stucco = infill.build(f"{name}_stucco", bevel=0.003)
    return part(name, [timber, stucco], span=S, rise=R, thickness=thickness)


def half_timber_wall(width=4.0, height=2.8, thickness=0.2, pattern="braced", post_spacing=1.2, rails=1,
                     openings=(), seed=0, name="ht_wall"):
    """A rectangular half-timbered wall panel: sill, top plate, corner posts, rails and infill.
    Same faces and patterns as half_timber_gable. Origin: bottom centre of the timber face."""
    rnd = rng_for(name, seed)
    W, H = width, height
    rw, sill_h, rail_h, stud, brace = 0.2, 0.2, 0.17, 0.16, 0.14
    region = rect_planes(-W / 2, W / 2, 0, H)
    framer = Framer(rnd, region, openings)
    framer.member([(-W / 2, sill_h / 2), (W / 2, sill_h / 2)], sill_h, bow=0.003)
    framer.member([(-W / 2, H - rw / 2), (W / 2, H - rw / 2)], rw, bow=0.003)
    inner = rect_planes(-W / 2 + rw, W / 2 - rw, sill_h, H - rw)
    for side in (-1, 1):
        framer.member([(side * (W / 2 - rw / 2), sill_h), (side * (W / 2 - rw / 2), H - rw)], rw)
    framer.planes = inner
    _frame_openings(framer, list(openings), stud)
    levels = [sill_h] + [sill_h + (H - rw - sill_h) * (k + 1) / (rails + 1) for k in range(rails)] + [H - rw]
    for z in levels[1:-1]:
        framer.member([(-W / 2, z), (W / 2, z)], rail_h)
    xs = _posts_between(-W / 2 + rw, W / 2 - rw, post_spacing)
    for x in xs[1:-1]:
        for k in range(len(levels) - 1):
            z0 = levels[k] + (rail_h / 2 if k > 0 else 0)
            z1 = levels[k + 1] - (rail_h / 2 if k + 1 < len(levels) - 1 else 0)
            framer.member([(x, z0), (x, z1)], stud)
    for i in range(len(xs) - 1):
        a = xs[i] + (0 if i == 0 else stud / 2)
        b = xs[i + 1] - (0 if i + 1 == len(xs) - 1 else stud / 2)
        z0 = levels[0]
        z1 = levels[1] - (rail_h / 2 if len(levels) > 2 else 0)
        toward = 1 if (a + b) / 2 < 0 else -1
        _fill_panel(framer, a, b, z0, z1, pattern, toward, stud, brace, 0.45)
    framer.add_pegs()
    timber = framer.mesh.build(f"{name}_timber", bevel=0.006)
    infill = Mesh()
    for poly in _cut([[(-W / 2, 0.0), (W / 2, 0.0), (W / 2, H), (-W / 2, H)]], openings):
        infill.prism_xz(poly, 0.02, thickness, "stucco", rnd.random())
    stucco = infill.build(f"{name}_stucco", bevel=0.003)
    return part(name, [timber, stucco], width=W, height=H, thickness=thickness)


# ------------------------------------------------------------------ chimney

def _weathering(mesh, x_out, x_in, z, y0, y1, slope_deg=48, rand=0.0):
    """A sloped cast stone cap where a chimney steps in, from x_out (outer face) to x_in (inner)."""
    rise = abs(x_out - x_in) * math.tan(math.radians(slope_deg))
    lip = 0.035 * (1 if x_out > x_in else -1)
    poly = [(x_out + lip, z - 0.05), (x_out + lip, z), (x_in, z + rise), (x_in, z - 0.05)]
    if x_out < x_in:
        poly = list(reversed(poly))
    mesh.prism_xz(poly, y0, y1, "stone", rand)
    return rise


def chimney_pot(mesh, base, height, rnd, radius=0.16):
    profile = [(radius, 0.0), (radius * 0.98, 0.06), (radius * 1.04, 0.07), (radius * 1.04, 0.11),
               (radius * 0.86, 0.13), (radius * 0.74, height * 0.8), (radius * 0.9, height * 0.93),
               (radius * 0.9, height), (radius * 0.68, height), (radius * 0.66, height * 0.86),
               (radius * 0.5, height * 0.6)]
    start = mesh.mark()
    mesh.lathe(profile, base, "clay", rnd.random(), segments=20)
    lean_x, lean_y = rnd.uniform(-0.02, 0.02), rnd.uniform(-0.02, 0.02)
    bx, by, bz = base
    mesh.deform(lambda v: (v.x + (v.z - bz) * lean_x, v.y + (v.z - bz) * lean_y, v.z), start)


def tudor_chimney(width=2.2, depth=0.75, height=11.5, pots=3, eave=6.2, back=0.9, seed=0, name="chimney"):
    """A massive Tudor front chimney: plinth, two stepped shoulders with stone weatherings, a
    panelled upper stack, a corbelled brick cap, a stone crown and clay pots.

    Stands against the wall face (y = 0) and projects `depth` toward -y. Above `eave` (where it
    passes the roof) the stack also runs `back` metres into +y so it stands free of the roof.
    Origin: centre of the base on the wall face."""
    rnd = rng_for(name, seed)
    W, D, H = width, depth, height
    brick, stone = Mesh(), Mesh()
    h1, h2 = H * 0.3, H * 0.6
    W2, W3 = W * 0.76, W * 0.56
    D2, D3 = D - 0.1, D - 0.16
    cap_h = 0.075 * 3
    stack_top = H - cap_h - 0.12

    # Plinth (stone) and base.
    stone.box((-W / 2 - 0.035, -D - 0.035, 0.0), (W / 2 + 0.035, 0.0, 0.32), "stone", rnd.random())
    brick.box((-W / 2, -D, 0.32), (W / 2, 0.0, h1), "brick", rnd.random())
    # Shoulder 1: sides step in, front steps back.
    for side in (-1, 1):
        _weathering(stone, side * W / 2, side * W2 / 2, h1, -D - 0.035, 0.0, rand=rnd.random())
    front_slope = [(-D - 0.035, h1 - 0.05), (-D - 0.035, h1), (-D2, h1 + 0.14), (-D2, h1 - 0.05)]
    stone.prism_yz(front_slope, -W2 / 2, W2 / 2, "stone", rnd.random())
    brick.box((-W2 / 2, -D2, h1), (W2 / 2, 0.0, h2), "brick", rnd.random())
    # Shoulder 2.
    for side in (-1, 1):
        _weathering(stone, side * W2 / 2, side * W3 / 2, h2, -D2 - 0.035, 0.0, rand=rnd.random())
    front_slope = [(-D2 - 0.035, h2 - 0.05), (-D2 - 0.035, h2), (-D3, h2 + 0.1), (-D3, h2 - 0.05)]
    stone.prism_yz(front_slope, -W3 / 2, W3 / 2, "stone", rnd.random())
    # Upper stack: below the eave against the wall, above it free-standing; a sunk panel in front.
    brick.box((-W3 / 2, -D3 + 0.03, h2), (W3 / 2, 0.0, eave), "brick", rnd.random())
    brick.box((-W3 / 2, -D3 + 0.03, eave), (W3 / 2, back, stack_top), "brick", rnd.random())
    pz0, pz1 = max(h2 + 0.6, eave - 1.2), stack_top - 0.5
    border = 0.14
    for lo, hi in (((-W3 / 2, -D3, h2), (-W3 / 2 + border, -D3 + 0.03, stack_top)),
                   ((W3 / 2 - border, -D3, h2), (W3 / 2, -D3 + 0.03, stack_top)),
                   ((-W3 / 2 + border, -D3, h2), (W3 / 2 - border, -D3 + 0.03, pz0)),
                   ((-W3 / 2 + border, -D3, pz1), (W3 / 2 - border, -D3 + 0.03, stack_top))):
        brick.box(lo, hi, "brick", rnd.random())
    # Corbelled cap: three courses stepping out, then the stone crown and flaunching.
    y_back = back
    for k in range(3):
        out = 0.04 * (k + 1)
        z0 = stack_top + 0.075 * k
        brick.box((-W3 / 2 - out, -D3 - out, z0), (W3 / 2 + out, y_back + out, z0 + 0.075), "brick", rnd.random())
    crown_z = stack_top + cap_h
    o = 0.12 + 0.05
    stone.box((-W3 / 2 - o, -D3 - o, crown_z), (W3 / 2 + o, y_back + o, crown_z + 0.1), "stone", rnd.random())
    cy = (-D3 + y_back) / 2
    flaunch = [(-W3 / 2 - 0.05, crown_z + 0.1), (W3 / 2 + 0.05, crown_z + 0.1), (W3 / 2 - 0.1, crown_z + 0.2),
               (-W3 / 2 + 0.1, crown_z + 0.2)]
    stone.prism_xz(flaunch, cy - (y_back + D3) / 2 - 0.05, cy + (y_back + D3) / 2 + 0.05, "stone", rnd.random())
    pot_mesh = Mesh()
    for i in range(pots):
        x = (i - (pots - 1) / 2) * min(0.42, (W3 - 0.1) / max(1, pots - 1) if pots > 1 else 0)
        chimney_pot(pot_mesh, (x, cy, crown_z + 0.17), rnd.uniform(0.5, 0.75), rnd)
    objs = [brick.build(f"{name}_brick", bevel=0.008), stone.build(f"{name}_stone", bevel=0.008),
            pot_mesh.build(f"{name}_pots", smooth=True)]
    return part(name, objs, width=W, depth=D, height=H, top=crown_z + 0.2)


# -------------------------------------------------------------------- roofs

class RoofFrame:
    """A roof plane: origin at the middle of the eave edge, U along the eave, V up the slope, N out.
    `bends` optionally lists (v, pitch) points where the slope changes (a catslide's kick)."""

    def __init__(self, origin, u_dir, pitch, bends=()):
        self.o = Vector(origin)
        self.u = Vector(u_dir).normalized()
        self.pitch = pitch
        self.segments = []
        horiz = Vector((-self.u.y, self.u.x, 0))  # up the slope, level
        start, pts = 0.0, list(bends) + [(1e9, pitch)]
        base = self.o.copy()
        first_pitch = bends[0][1] if bends else pitch
        current = first_pitch
        for v_end, next_pitch in pts:
            vdir = horiz * math.cos(current) + Vector((0, 0, math.sin(current)))
            self.segments.append((start, v_end, base.copy(), vdir, self.u.cross(vdir).normalized()))
            base = base + vdir * (v_end - start) if v_end < 1e8 else base
            start, current = v_end, next_pitch
        self.horiz = horiz

    def at(self, u, v, h=0.0):
        for v0, v1, base, vdir, n in self.segments:
            if v < v1 or v1 > 1e8:
                return base + self.u * u + vdir * (v - v0) + n * h
        return self.o

    def normal(self, v=1e6):
        for v0, v1, base, vdir, n in self.segments:
            if v < v1 or v1 > 1e8:
                return n
        return self.segments[-1][4]

    def half_plane(self, point, normal):
        """A 3D half-space (keep where (p - point) . normal >= 0) as a (u, v) half-plane on the last
        (main) segment of this plane."""
        v0, v1, base, vdir, n = self.segments[-1]
        point, normal = Vector(point), Vector(normal)
        a, b = self.u.dot(normal), vdir.dot(normal)
        c = (base - point).dot(normal) - v0 * b
        return a, b, c


def slate_field(mesh, frame, u_range, v_top, rnd, planes=(), eave_len=0.56, ridge_len=0.36, headlap=0.076,
                thick=(0.011, 0.0065), nip=0.15, deck=True):
    """Real slates, one solid each, in graduated courses: long at the eave, shorter toward the ridge,
    each overlapping the two courses below, with random widths, tilt, chipped corners and jitter."""
    u0, u1 = u_range
    region = [(1, 0, -u0), (-1, 0, u1), (0, 1, 0), (0, -1, v_top)] + list(planes)
    gap = 0.004
    courses = []
    v = -0.0
    # Under-eave course: short slates under the first full course, so the eave shows two thicknesses.
    courses.append((0.0, eave_len * 0.6, thick[0]))
    while v < v_top:
        f = min(1.0, v / max(v_top, 0.01))
        length = eave_len + (ridge_len - eave_len) * f
        t = thick[0] + (thick[1] - thick[0]) * f
        courses.append((v, length, t))
        v += (length - headlap) / 2
    shift = 0.0
    for k, (vb, length, t) in enumerate(courses):
        u = u0 - rnd.uniform(0.05, 0.25) - shift
        shift = 0.12 if shift == 0 else 0.0
        while u < u1:
            w = length * rnd.uniform(0.5, 0.72)
            ua, ub = u + gap / 2, u + w - gap / 2
            u += w
            va, vb2 = vb + rnd.uniform(-0.003, 0.003), vb + length
            uc, vc = (ua + ub) / 2, (va + vb2) / 2
            ang = rnd.uniform(-0.012, 0.012)
            ca, sa = math.cos(ang), math.sin(ang)
            corners = [(ua, va), (ub, va), (ub, vb2), (ua, vb2)]
            rect = [(uc + (x - uc) * ca - (y - vc) * sa, vc + (x - uc) * sa + (y - vc) * ca) for x, y in corners]
            if rnd.random() < nip:
                cut = rnd.uniform(0.015, 0.045)
                p0, p1 = (rect[0], rect[1]) if rnd.random() < 0.5 else (rect[1], rect[0])
                d = ((p1[0] - p0[0]), (p1[1] - p0[1]))
                dl = math.hypot(*d)
                e = (rect[3][0] - rect[0][0], rect[3][1] - rect[0][1])
                el = math.hypot(*e)
                a = (p0[0] + d[0] / dl * cut, p0[1] + d[1] / dl * cut)
                b = (p0[0] + e[0] / el * cut, p0[1] + e[1] / el * cut)
                plane = half_plane(a, b)
                if plane[0] * p0[0] + plane[1] * p0[1] + plane[2] > 0:
                    plane = tuple(-x for x in plane)
                rect = clip(rect, *plane)
            poly = clip_all(rect, region)
            if len(poly) < 3 or abs(poly_area(poly)) < 2e-4:
                continue
            # Bottom edge rests on two slates below, the head lies on the batten.
            h_low = 2 * t + rnd.uniform(0.0, 0.003) if k > 0 else t * 0.6
            h_high = t * 0.4
            tilt = rnd.uniform(-0.008, 0.008)

            def lift(p, top):
                fv = (p[1] - va) / (vb2 - va)
                h = h_low + (h_high - h_low) * fv + tilt * (p[0] - uc)
                return frame.at(p[0], p[1], h + (t if top else 0.0))

            top_ring = [lift(p, True) for p in poly]
            bottom_ring = [lift(p, False) for p in poly]
            rand = rnd.random()
            mesh.loft([top_ring, bottom_ring], "slate", rand, closed_section=False, closed_path=True, caps=False)
            mesh.f([mesh.v(p) for p in top_ring], "slate", rand)
            mesh.f([mesh.v(p) for p in reversed(bottom_ring)], "slate", rand)
    if deck:
        breaks = [0.0] + [seg[1] for seg in frame.segments if seg[1] < v_top] + [v_top]
        for va, vb in zip(breaks, breaks[1:]):
            outline = clip_all([(u0, va), (u1, va), (u1, vb), (u0, vb)], list(planes))
            if not outline:
                continue
            mid = (va + vb) / 2

            def at(u, v, h):
                # Evaluate on this strip's own segment so the deck bends with the slope.
                q = frame.at(u, mid, h)
                return q + (frame.at(u, v, 0) - frame.at(u, mid, 0))
            mesh.loft([[at(u, v, 0.0) for u, v in outline], [at(u, v, -0.025) for u, v in outline]],
                      "timber", 0.5, closed_section=False, closed_path=True, caps=False)
            mesh.f([mesh.v(at(u, v, 0.0)) for u, v in outline], "timber", 0.5)
            mesh.f([mesh.v(at(u, v, -0.025)) for u, v in reversed(outline)], "timber", 0.5)


def half_round_gutter(mesh, x0, x1, y_edge, z_top, radius=0.075, hangers=0.75):
    """Copper half-round gutter along x, its back edge at y_edge (toward +y), top at z_top."""
    r, t = radius, 0.0025
    outer, inner = [], []
    for i in range(13):
        a = math.pi * i / 12
        outer.append((r + r * math.cos(a), -r * math.sin(a)))
        inner.append((r + (r - t) * math.cos(a), -(r - t) * math.sin(a)))
    section = list(reversed(inner)) + outer
    mesh.sweep([(x0, z_top), (x1, z_top)], section, "copper", 0.5, y0=y_edge)
    # Rolled bead on the front lip and half-disc end caps.
    mesh.cylinder((x0, y_edge - 2 * r, z_top), height=x1 - x0, radius=0.006, slot_name="copper", segments=8, axis="x")
    cap = [(y_edge - (r + r * math.cos(math.pi * i / 12)), z_top - r * math.sin(math.pi * i / 12)) for i in range(13)]
    mesh.prism_yz(cap, x0, x0 + 0.003, "copper")
    mesh.prism_yz(cap, x1 - 0.003, x1, "copper")
    n = max(2, int((x1 - x0) / hangers))
    for i in range(n + 1):
        x = x0 + 0.1 + (x1 - x0 - 0.2) * i / n
        mesh.box((x - 0.012, y_edge - 2 * r - 0.008, z_top - 0.004), (x + 0.012, y_edge + 0.03, z_top + 0.004), "copper")


def _ridge_tiles(mesh, x0, x1, z, rnd, radius=0.13, tile=0.33):
    """Half-round clay ridge tiles along x at height z, each a little off line."""
    x = x0
    while x < x1 - 0.02:
        length = min(tile, x1 - x)
        rings = []
        for kind in ("outer", "inner"):
            r = radius if kind == "outer" else radius - 0.016
            ring = []
            for i in range(11):
                a = math.radians(15 + 150 * i / 10)
                ring.append((math.cos(a) * r, math.sin(a) * r))
            rings.append(ring if kind == "outer" else list(reversed(ring)))
        section = rings[0] + rings[1]
        dz = rnd.uniform(-0.004, 0.004)
        dy = rnd.uniform(-0.006, 0.006)
        a_rot = rnd.uniform(-0.03, 0.03)
        start = mesh.mark()
        loops = []
        for xx in (x, x + length + 0.02):
            loops.append([(xx, cy, cz) for cy, cz in section])
        mesh.loft([[loops[0][k], loops[1][k]] for k in range(len(section))], "clay", rnd.random())
        cos, sin = math.cos(a_rot), math.sin(a_rot)
        mesh.deform(lambda p: (p[0], p[1] * cos - p[2] * sin + dy, p[1] * sin + p[2] * cos + z - radius * 0.35 + dz),
                    start)
        x += length


def _bargeboard(mesh, x, y_eave, z_eave, z_apex, depth=0.3, thick=0.045, finial=True, rnd=None):
    """Bargeboards on a gable end at plane x, an inverted V from eave to apex to eave."""
    top = [(-y_eave, z_eave), (0.0, z_apex), (y_eave, z_eave)]
    k = depth
    poly = [(-y_eave, z_eave), (0.0, z_apex), (y_eave, z_eave), (y_eave, z_eave - k * 0.7),
            (0.0, z_apex - k), (-y_eave, z_eave - k * 0.7)]
    mesh.prism([(x - thick / 2, y, z) for y, z in poly], (thick, 0, 0), "timber", rnd.random() if rnd else 0.5)
    if finial:
        mesh.box((x - 0.06, -0.06, z_apex - k - 0.55), (x + 0.06, 0.06, z_apex - k * 0.5), "timber",
                 rnd.random() if rnd else 0.5)
        mesh.box((x - 0.045, -0.045, z_apex - k - 0.72), (x + 0.045, 0.045, z_apex - k - 0.55), "timber",
                 rnd.random() if rnd else 0.5)
    return top


def _rot_z90(mesh, start=0):
    mesh.deform(lambda p: (-p[1], p[0], p[2]), start)


def steep_roof(width=10.0, depth=8.0, pitch=52, ridge="x", eave_overhang=0.35, gable_overhang=0.3, sag=0.02,
               gutters=True, bargeboards=True, ridge_tiles=True, clip=(), seed=0, name="roof"):
    """A steep slate gable roof over a width x depth footprint.

    ridge "x": the ridge runs along x, eaves face front (-y) and back, gable ends at +-x.
    ridge "y": a front-facing gable (gable ends face -y and +y).
    bargeboards: True for both gable ends, "front" for the -y end of a ridge "y" roof (a dormer or a
      cross gable whose back runs into the main roof), False for none.
    clip: (point, normal) pairs in this part's coordinates; slates are kept where
      (p - point) . normal >= 0, which is how a cross gable stops cleanly at the main roof.
    Origin: centre of the footprint at wall-plate (eave) height. Props give the ridge height."""
    rnd = rng_for(name, seed)
    p = math.radians(pitch)
    if ridge == "y":
        width, depth = depth, width
        clip = [((pt[1], -pt[0], pt[2]), (nm[1], -nm[0], nm[2])) for pt, nm in clip]
    half = depth / 2
    rise = half * math.tan(p)
    ov = eave_overhang
    y_e = half + ov
    z_e = -ov * math.tan(p)
    v_top = y_e / math.cos(p)
    u_half = width / 2 + gable_overhang
    slates, trim, metal = Mesh(), Mesh(), Mesh()
    for side in (-1, 1):
        # side -1: front plane (eave at -y), side +1: back plane.
        frame = RoofFrame((0, side * y_e, z_e), (-side, 0, 0), p)
        planes = [frame.half_plane(pt, nm) for pt, nm in clip]
        slate_field(slates, frame, (-u_half, u_half), v_top, rnd, planes)
        # Boxed eave: fascia and soffit.
        fy = side * (y_e - 0.02)
        trim.box((-u_half, min(fy, fy + side * -0.035), z_e - 0.2), (u_half, max(fy, fy + side * -0.035), z_e - 0.01),
                 "timber", rnd.random())
        trim.box((-u_half + 0.08, min(side * half, side * (y_e - 0.05)), z_e - 0.2),
                 (u_half - 0.08, max(side * half, side * (y_e - 0.05)), z_e - 0.18), "stucco", rnd.random())
        if gutters:
            start = metal.mark()
            half_round_gutter(metal, -u_half + 0.05, u_half - 0.05, -(y_e - 0.04), z_e - 0.04)
            if side > 0:
                metal.deform(lambda q: (-q[0], -q[1], q[2]), start)
    if ridge_tiles:
        _ridge_tiles(trim, -u_half - 0.02, u_half + 0.02, rise + 0.02, rnd)
    if bargeboards:
        for side in ((-1,) if bargeboards == "front" else (-1, 1)):
            _bargeboard(trim, side * (u_half - 0.05), y_e, z_e - 0.02, rise - 0.03, rnd=rnd)
    if sag:
        x_span = 2 * u_half

        def sag_fn(q):
            f = max(0.0, min(1.0, (q[2] - z_e) / (rise - z_e)))
            s = math.sin(math.pi * max(0.0, min(1.0, (q[0] + u_half) / x_span)))
            return (q[0], q[1], q[2] - sag * f * s)
        slates.deform(sag_fn)
        trim.deform(sag_fn)
    if ridge == "y":
        for m in (slates, trim, metal):
            _rot_z90(m)
    objs = [slates.build(f"{name}_slates", uv_random=True, seed=seed),
            trim.build(f"{name}_trim", bevel=0.006),
            metal.build(f"{name}_copper", smooth=True) if metal.faces else None]
    return part(name, objs, pitch=pitch, rise=rise, eave_z=z_e, ridge_axis=ridge)


def catslide(width=4.0, run=4.5, pitch=52, kick=0.8, kick_pitch=32, gable_overhang=0.25, gutters=True,
             bargeboards=True, clip=(), seed=0, name="catslide"):
    """One long slate slope sweeping low toward -y, with a gentler kick at the eave (sprocket).

    run: horizontal distance from the top edge to the eave. Origin: centre of the top edge, which
    meets the main roof; the slope falls toward -y. Props give the eave height (negative)."""
    rnd = rng_for(name, seed)
    p, pk = math.radians(pitch), math.radians(kick_pitch)
    drop = (run - kick) * math.tan(p) + kick * math.tan(pk)
    lk = kick / math.cos(pk)
    lm = (run - kick) / math.cos(p)
    frame = RoofFrame((0, -run, -drop), (1, 0, 0), p, bends=[(lk, pk)] if kick > 0 else ())
    # RoofFrame with bends starts at the kick pitch, then the main pitch past lk.
    frame.segments = []
    horiz = Vector((0, 1, 0))
    base = Vector((0, -run, -drop))
    vk = horiz * math.cos(pk) + Vector((0, 0, math.sin(pk)))
    vm = horiz * math.cos(p) + Vector((0, 0, math.sin(p)))
    u = Vector((1, 0, 0))
    frame.segments.append((0.0, lk, base, vk, u.cross(vk).normalized()))
    frame.segments.append((lk, 1e9, base + vk * lk, vm, u.cross(vm).normalized()))
    u_half = width / 2 + gable_overhang
    slates, trim, metal = Mesh(), Mesh(), Mesh()
    planes = [frame.half_plane(pt, nm) for pt, nm in clip]
    slate_field(slates, frame, (-u_half, u_half), lk + lm, rnd, planes)
    z_e = -drop
    trim.box((-u_half, -run + 0.0, z_e - 0.2), (u_half, -run + 0.035, z_e - 0.01), "timber", rnd.random())
    if gutters:
        half_round_gutter(metal, -u_half + 0.05, u_half - 0.05, -run + 0.04, z_e - 0.04)
    if bargeboards:
        for side in (-1, 1):
            x = side * (u_half - 0.05)
            prof_top = [frame.at(0, v, -0.03) for v in (0.0, lk, lk + lm)]
            prof = [(q.y, q.z) for q in prof_top]
            poly = prof + [(y, z - 0.28) for y, z in reversed(prof)]
            trim.prism([(x - 0.0225, y, z) for y, z in poly], (0.045, 0, 0), "timber", rnd.random())
    objs = [slates.build(f"{name}_slates", uv_random=True, seed=seed), trim.build(f"{name}_trim", bevel=0.006),
            metal.build(f"{name}_copper", smooth=True) if metal.faces else None]
    return part(name, objs, eave_z=z_e, run=run, pitch=pitch)


def dormer(width=1.7, height=1.5, pitch=55, roof_pitch=52, front="half_timber", window=True, seed=0,
           name="dormer"):
    """A gabled dormer: a framed front with a leaded window, a small half-timbered gable, cheeks and
    its own slate roof, all running back until they meet the host roof.

    Origin: centre of the front's base, where it stands on the host roof (or wall plate); the host
    roof rises toward +y at roof_pitch from there."""
    rnd = rng_for(name, seed)
    W, H = width, height
    rp = math.radians(roof_pitch)
    p = math.radians(pitch)
    rise = W / 2 * math.tan(p)
    back = (H + rise) / math.tan(rp) + 0.15
    children = []
    win_w, win_h = W - 0.55, H - 0.55
    if front == "half_timber":
        wall = half_timber_wall(W, H, thickness=0.12, pattern="close_studs", post_spacing=0.5,
                                openings=[(-win_w / 2, win_w / 2, 0.3, 0.3 + win_h)] if window else (),
                                rails=0, seed=seed, name=f"{name}_front")
        children.append(wall)
        gable = half_timber_gable(W, rise, thickness=0.12, pattern="close_studs", post_spacing=0.4, rail_frac=0.5,
                                  seed=seed, name=f"{name}_gable")
        gable.location = (0, 0, H)
        children.append(gable)
    else:
        m = Mesh()
        m.prism_xz([(-W / 2, 0), (W / 2, 0), (W / 2, H), (0, H + rise), (-W / 2, H)], 0.0, 0.12, "stucco",
                   rnd.random())
        children.append(m.build(f"{name}_front", bevel=0.003))
    if window:
        win = leaded_casement(win_w, win_h, lights=2, cames="diamond", stone_surround=False, reveal=0.08,
                              label=False, seed=seed, name=f"{name}_window")
        win.location = (0, 0, 0.3)
        children.append(win)
    cheeks = Mesh()
    for side in (-1, 1):
        x = side * (W / 2 - 0.05)
        poly = [(0.12, 0.0), (0.12, H), (H / math.tan(rp), H)]
        cheeks.prism([(x - 0.05, y, z) for y, z in poly], (0.1, 0, 0), "stucco", rnd.random())
    children.append(cheeks.build(f"{name}_cheeks", bevel=0.003))
    host_point = Vector((0, -back / 2, -H))
    host_normal = Vector((0, -math.sin(rp), math.cos(rp)))
    roof = steep_roof(W, back, pitch, ridge="y", eave_overhang=0.15, gable_overhang=0.22, sag=0.01, gutters=False,
                      bargeboards="front",
                      clip=[(host_point + host_normal * 0.0, host_normal)], seed=seed, name=f"{name}_roof")
    roof.location = (0, back / 2, H)
    children.append(roof)
    root = part(name, [], width=W, height=H, depth=back)
    for c in children:
        loc = c.location.copy()
        c.parent = root
        c.location = loc
    return root


def valley_flashing(p_top, p_bottom, normal_a, normal_b, width=0.36, name="valley"):
    """A copper valley between two roof planes, folded along the line p_top -> p_bottom."""
    a, b = Vector(p_top), Vector(p_bottom)
    d = (a - b).normalized()
    m = Mesh()
    for normal in (normal_a, normal_b):
        n = Vector(normal).normalized()
        side = n.cross(d).normalized()
        if side.dot(Vector((0, 0, 1))) < 0:
            side = -side
        lift = n * 0.012
        quad = [b + lift, a + lift, a + side * width / 2 + lift + n * 0.01, b + side * width / 2 + lift + n * 0.01]
        m.prism(quad, n * 0.002, "copper", 0.5)
    return part(name, [m.build(f"{name}_copper")])


def downspout(height=6.0, offset=0.09, leader_head=True, seed=0, name="downspout"):
    """A copper downspout with a leader (conductor) head, wall straps and a shoe.
    Origin: on the wall face at ground level; the pipe stands `offset` in front of the wall."""
    rnd = rng_for(name, seed)
    m = Mesh()
    r = 0.045
    y = -offset
    m.cylinder((0, y, 0.12), height=height - 0.5, radius=r, slot_name="copper", segments=14)
    m.lathe([(r * 1.1, 0.0), (r * 1.25, 0.03), (r * 1.25, 0.06), (r * 1.1, 0.1)], (0, y, 0.12 + height - 0.6), "copper",
            segments=14)
    m.cylinder((0, y, 0.0), height=0.12, radius=r, slot_name="copper", segments=14)
    m.box((-r, y - 0.18, 0.0), (r, y + 0.0, 0.05), "copper")
    for z in [0.8 + k * 1.6 for k in range(int((height - 1.2) / 1.6) + 1)]:
        m.box((-r - 0.012, y - 0.004, z), (r + 0.012, 0.0, z + 0.03), "copper")
    if leader_head:
        top = height - 0.38
        head = [(-0.17, top), (0.17, top), (0.11, top - 0.26), (-0.11, top - 0.26)]
        m.prism_xz(head, y - 0.12, 0.0, "copper", rnd.random())
        m.prism_xz([(-0.19, top), (0.19, top), (0.19, top + 0.04), (-0.19, top + 0.04)], y - 0.14, 0.0, "copper")
    return part(name, [m.build(f"{name}_copper", bevel=0.003, segments=1)], height=height)


# --------------------------------------------------------------- vegetation

def _hash(n, seed=0.0):
    x = math.sin(n * 12.9898 + seed * 78.233) * 43758.5453
    return (x - math.floor(x)) * 2 - 1


def _noise1(x, seed=0.0):
    i = math.floor(x)
    f = x - i
    t = f * f * (3 - 2 * f)
    return _hash(i, seed) * (1 - t) + _hash(i + 1, seed) * t


def _noise2(x, y, seed=0.0):
    return 0.5 * (_noise1(x + _noise1(y * 1.7, seed + 3) * 2.0, seed) + _noise1(y + x * 0.37, seed + 9))


ATLAS = {"oak": "live_oak_leaves.png", "dry": "dry_leaves.png"}


def _draw_leaf_atlas(path, kind="oak", size=1024):
    """Four leaf sprigs (2 x 2 cells) drawn with numpy: small, glossy elliptic live oak leaves on
    thin stems. Supersampled, straight alpha, sRGB colours. Made here, so it is CC0 by construction."""
    import numpy as np
    ss = 2
    big = size * ss
    rnd = random.Random(f"atlas-{kind}")
    if kind == "oak":
        bg = (0.2, 0.26, 0.12)
        greens = [(0.2, 0.27, 0.11), (0.24, 0.31, 0.13), (0.17, 0.24, 0.1), (0.28, 0.33, 0.15), (0.22, 0.3, 0.16)]
        under = (0.42, 0.46, 0.33)
        stem_c = (0.3, 0.25, 0.15)
    else:
        bg = (0.42, 0.3, 0.17)
        greens = [(0.48, 0.34, 0.18), (0.4, 0.27, 0.14), (0.55, 0.42, 0.24), (0.36, 0.3, 0.2)]
        under = (0.6, 0.5, 0.36)
        stem_c = (0.35, 0.25, 0.15)
    img = np.zeros((big, big, 4), dtype=np.float32)
    img[..., 0], img[..., 1], img[..., 2] = bg
    cell = big // 2

    def paint(cx, cy, length, width, angle, colour, ox, oy, midrib=True):
        # Leaf: pointed ellipse along `angle`, base at (cx, cy) in cell pixels.
        ca, sa = math.cos(angle), math.sin(angle)
        ex = abs(ca) * length + abs(sa) * width
        ey = abs(sa) * length + abs(ca) * width
        x0, x1 = int(cx - ex) - 2, int(cx + ex) + 2
        y0, y1 = int(cy - ey) - 2, int(cy + ey) + 2
        x0, y0 = max(x0, 0), max(y0, 0)
        x1, y1 = min(x1, cell - 1), min(y1, cell - 1)
        if x1 <= x0 or y1 <= y0:
            return
        ys, xs = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        dx, dy = xs - cx, ys - cy
        s = (dx * ca + dy * sa) / length
        t = (-dx * sa + dy * ca) / (width / 2)
        prof = np.clip(np.sin(np.clip(s, 0, 1) * math.pi), 0, 1) ** 0.75
        inside = (s >= 0) & (s <= 1) & (np.abs(t) <= prof)
        if not inside.any():
            return
        shade = 0.82 + 0.25 * (1 - np.abs(t)) + 0.08 * s
        col = np.stack([np.full_like(s, c) for c in colour], -1) * shade[..., None]
        if midrib:
            rib = (np.abs(t) < 0.09) & inside
            col[rib] = np.array(colour) * 1.35
        region = img[oy + y0:oy + y1, ox + x0:ox + x1]
        region[inside, :3] = col[inside]
        region[inside, 3] = 1.0

    def line(p0, p1, w, colour, ox, oy):
        n = int(math.hypot(p1[0] - p0[0], p1[1] - p0[1]) / 2) + 1
        for i in range(n + 1):
            t = i / n
            x, y = p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t
            r = w * (1 - 0.5 * t)
            xa, xb = int(max(0, x - r)), int(min(cell - 1, x + r + 1))
            ya, yb = int(max(0, y - r)), int(min(cell - 1, y + r + 1))
            img[oy + ya:oy + yb, ox + xa:ox + xb, :3] = colour
            img[oy + ya:oy + yb, ox + xa:ox + xb, 3] = 1.0

    for gy in range(2):
        for gx in range(2):
            ox, oy = gx * cell, gy * cell
            stems = []
            base = (cell * 0.5, cell * 0.03)
            tip = (cell * (0.5 + rnd.uniform(-0.12, 0.12)), cell * 0.92)
            bend = rnd.uniform(-0.12, 0.12) * cell
            main = [(base[0] + (tip[0] - base[0]) * t + bend * math.sin(math.pi * t), base[1] + (tip[1] - base[1]) * t)
                    for t in (i / 12 for i in range(13))]
            stems.append(main)
            for k, t in enumerate((0.25, 0.4, 0.55, 0.7)):
                i = int(t * 12)
                side = -1 if k % 2 == 0 else 1
                p0 = main[i]
                p1 = (p0[0] + side * cell * rnd.uniform(0.25, 0.38), p0[1] + cell * rnd.uniform(0.1, 0.25))
                stems.append([(p0[0] + (p1[0] - p0[0]) * u, p0[1] + (p1[1] - p0[1]) * u + math.sin(u * 3) * 6)
                              for u in (j / 6 for j in range(7))])
            for st in stems:
                for a, b in zip(st, st[1:]):
                    line(a, b, 2.2 * ss, stem_c, ox, oy)
            leaves = []
            for st in stems:
                for a, b in zip(st, st[1:]):
                    seg = math.atan2(b[1] - a[1], b[0] - a[0])
                    for j in range(2):
                        u = rnd.random()
                        x, y = a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u
                        side = 1 if j == 0 else -1
                        ang = seg + side * rnd.uniform(0.5, 1.1)
                        length = rnd.uniform(0.07, 0.1) * cell
                        leaves.append((x, y, length, length * rnd.uniform(0.36, 0.46), ang))
                end = st[-1]
                prev = st[-2]
                leaves.append((end[0], end[1], 0.09 * cell, 0.04 * cell, math.atan2(end[1] - prev[1], end[0] - prev[0])))
            rnd.shuffle(leaves)
            for x, y, length, width, ang in leaves:
                colour = under if rnd.random() < 0.14 else rnd.choice(greens)
                paint(x, y, length, width, ang, colour, ox, oy)
    small = img.reshape(size, ss, size, ss, 4).mean(axis=(1, 3))
    image = bpy.data.images.new(f"atlas_{kind}", size, size, alpha=True)
    image.pixels.foreach_set(small.ravel())
    path.parent.mkdir(parents=True, exist_ok=True)
    image.filepath_raw = str(path)
    image.file_format = "PNG"
    image.save()
    bpy.data.images.remove(image)


def leaf_atlas(kind="oak"):
    """The leaf-card texture (generated on first use into .tour-assets/tudor/generated/)."""
    path = TUDOR / "generated" / ATLAS[kind]
    if not path.exists():
        _draw_leaf_atlas(path, kind)
    image = bpy.data.images.load(str(path), check_existing=True)
    image.alpha_mode = "STRAIGHT"
    return image


def _tube(mesh, pts, radii, segs, slot_name, rand, bark=0.0, flare=0.0, seed=0.0):
    """A branch as rings along a path, framed by parallel transport so it never twists, with
    explicit bark UVs (u around in metres, v along in metres)."""
    count = len(pts)
    tangents = []
    for i in range(count):
        a, b = pts[max(0, i - 1)], pts[min(count - 1, i + 1)]
        tangents.append((b - a).normalized())
    ref = Vector((0, 0, 1)) if abs(tangents[0].z) < 0.9 else Vector((1, 0, 0))
    normal = (ref - tangents[0] * ref.dot(tangents[0])).normalized()
    rings, along, length = [], [], 0.0
    for i in range(count):
        t = tangents[i]
        normal = (normal - t * normal.dot(t)).normalized()
        binormal = t.cross(normal)
        if i > 0:
            length += (pts[i] - pts[i - 1]).length
        along.append(length)
        ring = []
        for s in range(segs):
            a = s / segs * math.tau
            r = radii[i]
            if bark:
                r *= 1 + bark * (0.6 * math.sin(a * 7 + _noise1(length * 0.8, seed) * 3)
                                 + 0.5 * _noise2(a * 2.5, length * 1.3, seed))
            if flare and pts[i].z < 0.9:
                k = (1 - pts[i].z / 0.9) ** 2
                r *= 1 + flare * k * (0.55 + 0.45 * math.cos(5 * a + seed))
            ring.append(mesh.v(pts[i] + (normal * math.cos(a) + binormal * math.sin(a)) * r))
        rings.append(ring)
    for i in range(count - 1):
        ca, cb = math.tau * radii[i], math.tau * radii[i + 1]
        for s in range(segs):
            j = (s + 1) % segs
            uv = [(s / segs * ca, along[i]), ((s + 1) / segs * ca, along[i]),
                  ((s + 1) / segs * cb, along[i + 1]), (s / segs * cb, along[i + 1])]
            mesh.f((rings[i][s], rings[i][j], rings[i + 1][j], rings[i + 1][s]), slot_name, rand, uv)
    mesh.f(list(reversed(rings[-1])), slot_name, rand)


def _grow(start, azimuth, elevations, length, r0, r1, step, rnd, wander=0.08, floor=0.6):
    """Points along a limb whose elevation follows a quadratic curve through `elevations`."""
    e0, em, e1 = elevations
    n = max(2, int(length / step))
    pts, radii = [start.copy()], [r0]
    p = start.copy()
    az = azimuth
    for i in range(1, n + 1):
        t = i / n
        e = (1 - t) ** 2 * e0 + 2 * (1 - t) * t * em + t * t * e1
        az += rnd.uniform(-wander, wander)
        d = Vector((math.cos(e) * math.cos(az), math.cos(e) * math.sin(az), math.sin(e)))
        p = p + d * step
        if p.z < floor:
            p.z = floor + (floor - p.z) * 0.2
        pts.append(p.copy())
        radii.append(r0 + (r1 - r0) * t ** 0.7)
    return pts, radii


def live_oak(height=9.0, spread=16.0, seed=0, leaf_cards=12000, name="live_oak"):
    """A Texas live oak: a short, buttressed trunk splitting low into a few massive limbs that run
    out nearly level (some drooping toward the lawn), tips turning up, under a wide, low, broken
    crown of leaf cards. About 25k bark faces and 2 x leaf_cards leaf faces (24k by default).

    height: top of the crown. spread: crown width. Origin: base of the trunk."""
    rnd = rng_for(name, seed)
    sd = float(seed) + 0.5
    branches = []  # (points, radii, level, rand)
    rt = spread * 0.034
    trunk_h = height * rnd.uniform(0.2, 0.26)
    lean = Vector((rnd.uniform(-0.12, 0.12), rnd.uniform(-0.12, 0.12), 1)).normalized()
    pts, radii = [], []
    n = int(trunk_h / 0.12) + 1
    for i in range(n + 1):
        t = i / n
        p = lean * trunk_h * t + Vector((math.sin(t * 2.3 + sd) * 0.07, math.cos(t * 1.9 + sd) * 0.06, 0))
        pts.append(p)
        radii.append(rt * (1 - 0.2 * t))
    branches.append((pts, radii, 0, rnd.random()))
    trunk = pts
    count = rnd.randint(6, 8)
    a0 = rnd.random() * math.tau
    reach = spread / 2
    limbs = []
    for k in range(count):
        az = a0 + k * math.tau / count + rnd.uniform(-0.25, 0.25)
        low = k < 2
        start = trunk[int(len(trunk) * (rnd.uniform(0.6, 0.72) if low else rnd.uniform(0.86, 1.0))) - 1].copy()
        r0 = rt * rnd.uniform(0.42, 0.55)
        if low:
            el = (math.radians(rnd.uniform(6, 16)), math.radians(rnd.uniform(-26, -14)), math.radians(rnd.uniform(8, 24)))
        else:
            el = (math.radians(rnd.uniform(40, 65)), math.radians(rnd.uniform(14, 30)), math.radians(rnd.uniform(8, 28)))
        length = reach * rnd.uniform(0.95, 1.12) * (1.08 if low else 1.3)
        p, r = _grow(start, az, el, length, r0, 0.05, 0.25, rnd, floor=0.9)
        branches.append((p, r, 1, rnd.random()))
        limbs.append((p, r, az))
    # Level 2 off the limbs, level 3 twigs off those.
    twigs = []
    for p, r, az in limbs:
        total = len(p)
        i = int(total * 0.12)
        side = 1
        while i < total - 2:
            d = (p[i + 1] - p[i]).normalized()
            paz = math.atan2(d.y, d.x)
            pel = math.asin(max(-1, min(1, d.z)))
            caz = paz + side * rnd.uniform(0.5, 1.15)
            side = -side
            e0 = pel + rnd.uniform(-0.7, 0.8)
            t = i / total
            length = rnd.uniform(1.8, 3.6) * (1 - 0.4 * t)
            cp, cr = _grow(p[i], caz, (e0, e0 - 0.15, e0 + 0.25), length, max(0.03, r[i] * 0.5), 0.02, 0.3, rnd,
                           floor=1.4)
            rand = rnd.random()
            branches.append((cp, cr, 2, rand))
            twigs.append((cp, cr, rand, True))
            j = 1
            while j < len(cp) - 1:
                d2 = (cp[j + 1] - cp[j]).normalized()
                taz = math.atan2(d2.y, d2.x) + rnd.choice((-1, 1)) * rnd.uniform(0.4, 1.2)
                tel = math.asin(max(-1, min(1, d2.z))) + rnd.uniform(-0.3, 0.6)
                tp, tr = _grow(cp[j], taz, (tel, tel, tel + 0.3), rnd.uniform(0.5, 1.1), min(0.03, cr[j] * 0.6), 0.008,
                               0.25, rnd, wander=0.15)
                branches.append((tp, tr, 3, rand))
                twigs.append((tp, tr, rand, False))
                j += 1 if rnd.random() < 0.7 else 2
            i += max(2, int(rnd.uniform(0.45, 0.7) / 0.25))
        # The limb's own tip carries leaves too.
        twigs.append((p[int(total * 0.7):], r[int(total * 0.7):], rnd.random(), True))
    # Keep the crown under `height`: a soft limit that only compresses what rises too high.
    room = height - trunk_h - 0.6
    for b in branches:
        for q in b[0]:
            if q.z > trunk_h:
                q.z = trunk_h + room * math.tanh((q.z - trunk_h) / room)
    wood = Mesh()
    segs = {0: 30, 1: 14, 2: 7, 3: 4}
    for pts, radii, level, rand in branches:
        _tube(wood, pts, radii, segs[level], "bark", rand, bark=0.07 if level == 0 else (0.05 if level == 1 else 0.0),
              flare=0.6 if level == 0 else 0.0, seed=sd + level)
    # Leaf cards, clumped on the twigs and the outer part of the branches.
    anchors = []
    for pts, radii, rand, outer in twigs:
        for q in pts[1:] if not outer else pts[len(pts) // 3:]:
            anchors.append((q, rand))
    leaves = Mesh()
    centre = Vector((0, 0, trunk_h))
    per = max(1, leaf_cards // max(1, len(anchors)))
    extra = leaf_cards - per * len(anchors)
    for idx, (q, rand) in enumerate(anchors):
        for _ in range(per + (1 if idx < extra else 0)):
            size = rnd.uniform(0.55, 0.9)
            pos = q + Vector((rnd.gauss(0, 0.18), rnd.gauss(0, 0.18), rnd.gauss(0.05, 0.12)))
            out = Vector((pos.x - centre.x, pos.y - centre.y, 0))
            out = out.normalized() if out.length > 0.01 else Vector((1, 0, 0))
            rv = Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1))).normalized()
            nrm = (Vector((0, 0, 1)) * rnd.uniform(0.3, 1.0) + rv * 0.9 + out * 0.3).normalized()
            axis = out + Vector((0, 0, rnd.uniform(-0.2, 0.5))) + rv * 0.6
            axis = (axis - nrm * axis.dot(nrm)).normalized()
            side = nrm.cross(axis)
            cell = (rnd.randint(0, 1) * 0.5, rnd.randint(0, 1) * 0.5)
            base = pos - axis * size * 0.15
            droop = Vector((0, 0, -0.1 * size))
            rows = [base, base + axis * size * 0.5 + droop * 0.3, base + axis * size + droop]
            ids = [(leaves.v(c - side * size / 2), leaves.v(c + side * size / 2)) for c in rows]
            prand = min(1.0, max(0.0, rand * 0.75 + rnd.random() * 0.25))
            for k in range(2):
                v0, v1 = k * 0.25, (k + 1) * 0.25
                uv = [(cell[0], cell[1] + v0 * 2), (cell[0] + 0.5, cell[1] + v0 * 2),
                      (cell[0] + 0.5, cell[1] + v1 * 2), (cell[0], cell[1] + v1 * 2)]
                leaves.f((ids[k][0], ids[k][1], ids[k + 1][1], ids[k + 1][0]), "leaf", prand, uv)
    bark_obj = wood.build(f"{name}_wood", smooth=True)
    leaf_obj = leaves.build(f"{name}_leaves", smooth=False)
    slot("leaf")["atlas"] = str(TUDOR / "generated" / ATLAS["oak"])
    leaf_atlas("oak")
    return part(name, [bark_obj, leaf_obj], height=height, spread=spread,
                faces_wood=len(bark_obj.data.polygons), faces_leaves=len(leaf_obj.data.polygons))


# --------------------------------------------------------------- stone trim

def quoins(height=3.2, course=0.3, long=0.46, short=0.26, proud=0.015, seed=0, name="quoins"):
    """Cast stone quoins on an outside corner, alternating long and short faces.
    The corner is at the origin: the front wall's face is y = 0 running toward -x, the side wall's
    face is x = 0 running toward +y. Blocks stand `proud` of both faces."""
    rnd = rng_for(name, seed)
    m = Mesh()
    z, k = 0.0, 0
    while z < height - 0.05:
        h = min(course - 0.012, height - z)
        a, b = (long, short) if k % 2 == 0 else (short, long)
        poly = [(-a, -proud), (proud, -proud), (proud, b), (0.0, b), (0.0, 0.0), (-a, 0.0)]
        m.prism_xy(poly, z, z + h, "stone", rnd.random())
        z += course
        k += 1
    return part(name, [m.build(f"{name}_stone", bevel=0.006)], height=height)


def sill(width=1.4, projection=0.06, thickness=0.055, depth=0.25, horns=0.05, seed=0, name="sill"):
    """A weathered stone sill with a drip groove. Origin: centre of its top back edge on the wall face."""
    rnd = rng_for(name, seed)
    m = Mesh()
    m.prism_yz(sill_profile(projection, thickness, depth), -width / 2 - horns, width / 2 + horns, "stone", rnd.random())
    return part(name, [m.build(f"{name}_stone", bevel=0.005)], width=width)


def lintel(width=1.4, height=0.24, depth=0.25, proud=0.015, keystone=False, seed=0, name="lintel"):
    """A flat stone lintel with a chamfered soffit edge. Origin: centre of its underside on the wall face."""
    rnd = rng_for(name, seed)
    m = Mesh()
    sec = [(-proud, 0.03), (-proud + 0.03, 0.0), (depth, 0.0), (depth, height), (-proud, height)]
    m.prism_yz(sec, -width / 2, width / 2, "stone", rnd.random())
    if keystone:
        m.prism_xz([(-0.09, -0.04), (0.09, -0.04), (0.12, height + 0.03), (-0.12, height + 0.03)], -proud - 0.015,
                   depth, "stone", rnd.random())
    return part(name, [m.build(f"{name}_stone", bevel=0.005)], width=width)


def coping(length=3.0, width=0.36, kind="saddleback", seed=0, name="coping"):
    """Coping for a parapet or garden wall: saddleback (ridged) or weathered (one slope), with drips
    both sides, in 0.6 m stones. Runs along x. Origin: centre of its underside, wall centred on y = 0."""
    rnd = rng_for(name, seed)
    m = Mesh()
    hw = width / 2 + 0.04
    if kind == "saddleback":
        sec = [(-hw, 0.0), (-hw, 0.06), (0.0, 0.13), (hw, 0.06), (hw, 0.0), (hw - 0.02, 0.0), (hw - 0.02, 0.012),
               (hw - 0.032, 0.012), (hw - 0.032, 0.0), (-hw + 0.032, 0.0), (-hw + 0.032, 0.012), (-hw + 0.02, 0.012),
               (-hw + 0.02, 0.0)]
    else:
        sec = [(-hw, 0.0), (-hw, 0.06), (hw, 0.11), (hw, 0.0)]
    n = max(1, round(length / 0.6))
    for i in range(n):
        x0 = -length / 2 + i * length / n + 0.004
        x1 = -length / 2 + (i + 1) * length / n - 0.004
        m.prism_yz(sec, x0, x1, "stone", rnd.random())
    return part(name, [m.build(f"{name}_stone", bevel=0.005)], length=length)


def string_course(length=6.0, height=0.15, projection=0.05, seed=0, name="string_course"):
    """A moulded stone band across a wall (a drip course). Origin: centre of its underside on the face."""
    rnd = rng_for(name, seed)
    m = Mesh()
    sec = [(0.0, 0.0), (-0.02, 0.0), (-projection, 0.035), (-projection, height - 0.04), (0.0, height)]
    n = max(1, round(length / 0.9))
    for i in range(n):
        m.prism_yz(sec, -length / 2 + i * length / n + 0.003, -length / 2 + (i + 1) * length / n - 0.003, "stone",
                   rnd.random())
    return part(name, [m.build(f"{name}_stone", bevel=0.004)], length=length)


def label(width=1.6, drop=0.24, seed=0, name="label_mould"):
    """A stand-alone hood (label) mould for an opening `width` wide. Origin: centre of its underside."""
    rnd = rng_for(name, seed)
    m = Mesh()
    label_mould(m, -width / 2, width / 2, 0.0, drop, "stone", rnd.random())
    return part(name, [m.build(f"{name}_stone", bevel=0.004)], width=width)


# ----------------------------------------------------------------- grounds

def gas_lantern(kind="post", height=2.2, seed=0, name="gas_lantern"):
    """A wrought iron gas lantern: tapered glass head with a pyramid cap, on a post or a wall bracket.
    The flame is a small `glow` shape. Origin: base of the post, or the wall face for kind="wall"
    (bracket centre at z = 0, lantern hanging forward toward -y)."""
    rnd = rng_for(name, seed)
    iron, glass, glow = Mesh(), Mesh(), Mesh()
    if kind == "post":
        iron.lathe([(0.16, 0.0), (0.16, 0.06), (0.12, 0.09), (0.12, 0.2), (0.075, 0.26), (0.06, 0.32),
                    (0.05, height - 0.45), (0.065, height - 0.42), (0.065, height - 0.38), (0.03, height - 0.37)],
                   (0, 0, 0), "iron", rnd.random(), segments=16)
        hx, hy, hz = 0.0, 0.0, height - 0.37
    else:
        iron.box((-0.07, -0.015, -0.16), (0.07, 0.0, 0.16), "iron", rnd.random())
        arm = [(0.0, 0.0), (-0.12, 0.02), (-0.26, 0.06), (-0.36, 0.13)]
        for (ya, za), (yb, zb) in zip(arm, arm[1:]):
            iron.prism([(-0.012, ya, za - 0.012), (0.012, ya, za - 0.012), (0.012, yb, zb - 0.012),
                        (-0.012, yb, zb - 0.012)], (0, 0, 0.024), "iron")
        iron.cylinder((0, -0.36, -0.4), height=0.55, radius=0.01, slot_name="iron", segments=8)
        hx, hy, hz = 0.0, -0.36, -0.55
    # Head: tapered square cage, wider at the top.
    b, t, h = 0.1, 0.14, 0.4
    corners = lambda r, z: [(hx - r, hy - r, z), (hx + r, hy - r, z), (hx + r, hy + r, z), (hx - r, hy + r, z)]  # noqa: E731
    iron.prism(corners(b + 0.015, hz), (0, 0, 0.03), "iron")
    bot, top = corners(b, hz + 0.03), corners(t, hz + 0.03 + h)
    for k in range(4):
        p0, p1 = bot[k], top[k]
        iron.prism([(p0[0] - 0.008, p0[1] - 0.008, p0[2]), (p0[0] + 0.008, p0[1] - 0.008, p0[2]),
                    (p0[0] + 0.008, p0[1] + 0.008, p0[2]), (p0[0] - 0.008, p0[1] + 0.008, p0[2])],
                   (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]), "iron")
    glass.loft([bot, top], "glass", 0.5, closed_section=False, closed_path=True, caps=False)
    ztop = hz + 0.03 + h
    iron.prism(corners(t + 0.03, ztop), (0, 0, 0.035), "iron")
    apex = (hx, hy, ztop + 0.035 + 0.2)
    ring = corners(t + 0.03, ztop + 0.035)
    for k in range(4):
        iron.f([iron.v(ring[k]), iron.v(ring[(k + 1) % 4]), iron.v(apex)], "iron")
    iron.lathe([(0.03, 0.0), (0.045, 0.03), (0.0, 0.09)], apex, "iron", segments=10)
    glow.lathe([(0.0, 0.0), (0.018, 0.02), (0.012, 0.06), (0.0, 0.09)], (hx, hy, hz + 0.1), "glow", segments=10)
    iron.cylinder((hx, hy, hz + 0.03), height=0.07, radius=0.012, slot_name="iron", segments=8)
    objs = [iron.build(f"{name}_iron", bevel=0.002, segments=1), glass.build(f"{name}_glass"),
            glow.build(f"{name}_flame", smooth=True)]
    root = part(name, objs, height=height)
    light = bpy.data.lights.new(f"{name}_light", "POINT")
    light.energy = 15
    light.color = (1.0, 0.62, 0.32)
    light.shadow_soft_size = 0.03
    lamp = bpy.data.objects.new(f"{name}_light", light)
    bpy.context.collection.objects.link(lamp)
    lamp.location = (hx, hy, hz + 0.16)
    lamp.parent = root
    return root


def boxwood(size=(1.0, 1.0, 0.9), shape="ball", cards=700, seed=0, name="boxwood"):
    """Clipped boxwood: a dark core shaped as a ball or a hedge block, covered in small leaf cards
    facing out. size is (x, y, z) for "ball", or (length, depth, height) for "hedge". Origin: base."""
    rnd = rng_for(name, seed)
    sx, sy, sz = size
    core, leaves = Mesh(), Mesh()

    def surface(u, v):
        th, ph = u * math.tau, (v - 0.5) * math.pi
        n = Vector((math.cos(ph) * math.cos(th), math.cos(ph) * math.sin(th), math.sin(ph)))
        return Vector((n.x * sx / 2, n.y * sy / 2, sz / 2 + n.z * sz / 2)), n

    rings, segs = 10, 16
    grid = []
    for j in range(rings + 1):
        row = []
        for i in range(segs):
            v = 0.02 + 0.96 * j / rings
            if shape == "ball":
                p, n = surface(i / segs, v)
            else:
                th = i / segs * math.tau
                ph = (v - 0.5) * math.pi
                e = 0.22
                cx, sxn = math.cos(th), math.sin(th)
                cp, sp = math.cos(ph), math.sin(ph)
                p = Vector((math.copysign(abs(cp * cx) ** e, cp * cx) * sx / 2,
                            math.copysign(abs(cp * sxn) ** e, cp * sxn) * sy / 2,
                            sz / 2 + math.copysign(abs(sp) ** e, sp) * sz / 2))
            row.append(core.v(p * 0.94 + Vector((0, 0, 0.03))))
        grid.append(row)
    for j in range(rings):
        for i in range(segs):
            k = (i + 1) % segs
            core.f((grid[j][i], grid[j][k], grid[j + 1][k], grid[j + 1][i]), "leaf_core", 0.5)
    core.f(list(reversed(grid[0])), "leaf_core", 0.5)
    core.f(grid[-1], "leaf_core", 0.5)
    core_obj = core.build(f"{name}_core", smooth=True)
    bpy.context.view_layer.update()
    # Cards: scatter on the core surface, facing out, with a little depth.
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromObject(core_obj, bpy.context.evaluated_depsgraph_get())
    for _ in range(cards):
        d = Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), abs(rnd.gauss(0, 1)) * 0.8 + 0.05)).normalized()
        origin = Vector((0, 0, sz * 0.45))
        hit = tree.ray_cast(origin + d * max(sx, sy, sz) * 2, -d)
        if hit[0] is None:
            continue
        pos, n = hit[0], hit[1]
        if pos.z < 0.06:
            continue
        pos = pos + n * rnd.uniform(-0.02, 0.03)
        size_c = rnd.uniform(0.16, 0.24)
        rv = Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1))).normalized()
        nrm = (n + rv * 0.5).normalized()
        axis = (rv - nrm * rv.dot(nrm)).normalized()
        side = nrm.cross(axis)
        base = pos - axis * size_c * 0.5
        cell = (rnd.randint(0, 1) * 0.5, rnd.randint(0, 1) * 0.5)
        q = [base - side * size_c / 2, base + side * size_c / 2, base + axis * size_c + side * size_c / 2,
             base + axis * size_c - side * size_c / 2]
        leaves.f([leaves.v(c) for c in q], "leaf", rnd.uniform(0.3, 0.7),
                 [(cell[0], cell[1]), (cell[0] + 0.5, cell[1]), (cell[0] + 0.5, cell[1] + 0.5), (cell[0], cell[1] + 0.5)])
    leaf_atlas("oak")
    return part(name, [core_obj, leaves.build(f"{name}_leaves")], size=list(size))


def _voronoi_cells(points, bounds):
    """Convex Voronoi cells of 2D points inside a rectangle, by half-plane clipping."""
    x0, x1, y0, y1 = bounds
    cells = []
    for i, p in enumerate(points):
        poly = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        for j, q in enumerate(points):
            if i == j or (abs(q[0] - p[0]) > 2.0 or abs(q[1] - p[1]) > 2.0):
                continue
            mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
            a, b = p[0] - q[0], p[1] - q[1]
            poly = clip(poly, a, b, -(a * mx + b * my))
            if len(poly) < 3:
                break
        cells.append(poly)
    return cells


def _shrink(poly, joint):
    cx = sum(p[0] for p in poly) / len(poly)
    cy = sum(p[1] for p in poly) / len(poly)
    planes = []
    count = len(poly)
    area = poly_area(poly)
    for k in range(count):
        p0, p1 = poly[k], poly[(k + 1) % count]
        if area < 0:
            p0, p1 = p1, p0
        a, b, c = half_plane(p0, p1)
        norm = math.hypot(a, b) or 1
        planes.append((a, b, c - joint * norm))
    return clip_all(poly, planes)


def flagstone_walk(length=8.0, width=1.5, stone=0.55, joint=0.018, seed=0, name="flagstone_walk"):
    """Irregular flagstones (Voronoi cells) along a walk running from the origin toward -y, each
    4 cm thick, a few millimetres proud or sunk and slightly tilted. Origin: centre of the walk's
    start at ground level; stones sit on z = 0."""
    rnd = rng_for(name, seed)
    pts = []
    rows = int(length / stone) + 2
    cols = max(1, round(width / stone)) + 1
    for r in range(rows):
        for c in range(cols):
            pts.append((-width / 2 + (c + rnd.uniform(0.15, 0.85)) * width / cols,
                        -(r + rnd.uniform(0.1, 0.9)) * length / rows))
    cells = _voronoi_cells(pts, (-width / 2, width / 2, -length, 0.0))
    m = Mesh()
    for cell in cells:
        if len(cell) < 3:
            continue
        poly = _shrink(cell, joint / 2)
        if not poly or abs(poly_area(poly)) < 0.01:
            continue
        rough = []
        for x, y in poly:
            rough.append((x + rnd.uniform(-0.006, 0.006), y + rnd.uniform(-0.006, 0.006)))
        cx = sum(p[0] for p in rough) / len(rough)
        cy = sum(p[1] for p in rough) / len(rough)
        h = 0.04 + rnd.uniform(-0.004, 0.006)
        a, b = rnd.uniform(-0.01, 0.01), rnd.uniform(-0.01, 0.01)
        top = [(x, y, h + a * (x - cx) + b * (y - cy)) for x, y in rough]
        bottom = [(x, y, -0.03) for x, y in rough]
        rand = rnd.random()
        m.loft([top, bottom], "paving", rand, closed_section=False, closed_path=True, caps=False)
        m.f([m.v(p) for p in top], "paving", rand)
        m.f([m.v(p) for p in reversed(bottom)], "paving", rand)
    return part(name, [m.build(f"{name}_stones", bevel=0.006, uv_random=True, seed=seed)], length=length, width=width)


def leaf_litter(size=(6.0, 6.0), count=900, density_falloff=True, seed=0, name="leaf_litter"):
    """Fallen live oak leaves: small curled leaf shapes scattered on the ground, thicker toward the
    middle. Origin: centre of the area at ground level."""
    rnd = rng_for(name, seed)
    m = Mesh()
    for _ in range(count):
        if density_falloff:
            x, y = rnd.gauss(0, size[0] / 4), rnd.gauss(0, size[1] / 4)
            if abs(x) > size[0] / 2 or abs(y) > size[1] / 2:
                continue
        else:
            x, y = rnd.uniform(-size[0] / 2, size[0] / 2), rnd.uniform(-size[1] / 2, size[1] / 2)
        length = rnd.uniform(0.035, 0.06)
        w = length * 0.42
        a = rnd.random() * math.tau
        ca, sa = math.cos(a), math.sin(a)
        curl = rnd.uniform(0.002, 0.008)
        local = [(0.0, 0.0, 0.002), (length * 0.5, w / 2, 0.002 + curl), (length, 0.0, 0.003),
                 (length * 0.5, -w / 2, 0.002 + curl), (length * 0.5, 0.0, 0.0015)]
        pts = [(x + px * ca - py * sa, y + px * sa + py * ca, pz) for px, py, pz in local]
        ids = [m.v(p) for p in pts]
        rand = rnd.random()
        m.f((ids[0], ids[1], ids[2], ids[4]), "leaf_dry", rand)
        m.f((ids[0], ids[4], ids[2], ids[3]), "leaf_dry", rand)
    return part(name, [m.build(f"{name}_leaves", smooth=True)])


def creeping_fig(width=2.0, height=3.0, density=90, ragged=0.6, seed=0, name="creeping_fig"):
    """Creeping fig (or ivy) pressed flat on a wall: small leaf cards on the face, thick at the foot,
    thinning to a ragged top edge. Covers x in [-width/2, width/2], z in [0, height] on the wall face
    y = 0, sitting just in front of it. density: cards per square metre at the foot."""
    rnd = rng_for(name, seed)
    m = Mesh()
    sd = float(seed) + 0.3
    count = int(width * height * density)
    for _ in range(count):
        x = rnd.uniform(-width / 2, width / 2)
        z = height * rnd.random() ** 1.6
        edge = height * (1 - ragged * 0.5 * (1 + _noise1(x * 1.3, sd)))
        if z > edge or rnd.random() < 0.12 * z / max(edge, 0.01):
            continue
        size = rnd.uniform(0.2, 0.32)
        a = rnd.uniform(-math.pi, math.pi) * 0.35 + math.pi / 2
        ax = Vector((math.cos(a), 0, math.sin(a)))
        side = Vector((-ax.z, 0, ax.x))
        tilt = rnd.uniform(0.0, 0.25)
        base = Vector((x, -rnd.uniform(0.006, 0.04), z)) - ax * size * 0.4
        tip = base + ax * size + Vector((0, -tilt * size, 0))
        cell = (rnd.randint(0, 1) * 0.5, rnd.randint(0, 1) * 0.5)
        q = [base - side * size / 2, base + side * size / 2, tip + side * size / 2, tip - side * size / 2]
        m.f([m.v(c) for c in q], "leaf", rnd.uniform(0.15, 0.6),
            [(cell[0], cell[1]), (cell[0] + 0.5, cell[1]), (cell[0] + 0.5, cell[1] + 0.5), (cell[0], cell[1] + 0.5)])
    leaf_atlas("oak")
    return part(name, [m.build(f"{name}_leaves")], width=width, height=height)
