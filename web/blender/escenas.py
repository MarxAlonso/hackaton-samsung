"""Escenas 3D animadas de Alerta Salud Niño (Blender 4.2+ / 5.x, motor EEVEE).

Cada escena es un bucle perfecto: todo se mueve en función de t (0..1) con periodos enteros.
Se renderiza con fondo transparente; `render.sh` pone el cielo y codifica los videos.

Uso:
  blender -b --factory-startup -P escenas.py -- <escena> <carpeta_salida> [--frames 0,40] [--escala 50]
"""
import math
import random
import sys

import bpy
from mathutils import Vector

TAU = math.tau

# ---------------------------------------------------------------- utilidades


def hexc(h):
    """#rrggbb (sRGB) a color lineal."""
    h = h.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (*out, 1.0)


_mats = {}


def mat(color, rough=0.55, emit=0.0, alpha=1.0, metal=0.0, name=None):
    key = name or (color, rough, emit, alpha, metal)
    if key in _mats:
        return _mats[key]
    m = bpy.data.materials.new(str(key))
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = hexc(color)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = hexc(color)
        b.inputs["Emission Strength"].default_value = emit
    if alpha < 1:
        b.inputs["Alpha"].default_value = alpha
        if hasattr(m, "surface_render_method"):
            m.surface_render_method = "BLENDED"
        else:
            m.blend_method = "BLEND"
    _mats[key] = m
    return m


def glow_alpha(m, value):
    m.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = value


def emit_strength(m, value):
    m.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = value


def link(obj):
    bpy.context.scene.collection.objects.link(obj)
    return obj


def finish(obj, m, parent=None, bevel=0.0, smooth=True):
    if m is not None:
        obj.data.materials.append(m)
    if parent is not None:
        obj.parent = parent
    if bevel:
        mod = obj.modifiers.new("bisel", "BEVEL")
        mod.width = bevel
        mod.segments = 3
        mod.limit_method = "ANGLE"
    if smooth and hasattr(obj.data, "polygons"):
        if bevel:
            for p in obj.data.polygons:
                p.use_smooth = True
        else:
            obj.data.set_sharp_from_angle(angle=math.radians(40))
            for p in obj.data.polygons:
                p.use_smooth = True
    return obj


def mesh(name, verts, faces):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    return link(bpy.data.objects.new(name, me))


def empty(loc=(0, 0, 0), parent=None):
    o = link(bpy.data.objects.new("nodo", None))
    o.location = loc
    if parent:
        o.parent = parent
    return o


def box(loc, size, m, parent=None, bevel=0.04, rot=(0, 0, 0)):
    sx, sy, sz = (s / 2 for s in size)
    v = [(-sx, -sy, -sz), (sx, -sy, -sz), (sx, sy, -sz), (-sx, sy, -sz),
         (-sx, -sy, sz), (sx, -sy, sz), (sx, sy, sz), (-sx, sy, sz)]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    o = mesh("caja", v, f)
    o.location = loc
    o.rotation_euler = rot
    return finish(o, m, parent, min(bevel, min(size) * 0.45))


def cyl(loc, r, h, m, parent=None, r2=None, seg=40, bevel=0.02, rot=(0, 0, 0), cap=True):
    r2 = r if r2 is None else r2
    v, f = [], []
    for z, rr in ((-h / 2, r), (h / 2, r2)):
        for i in range(seg):
            a = TAU * i / seg
            v.append((rr * math.cos(a), rr * math.sin(a), z))
    for i in range(seg):
        j = (i + 1) % seg
        f.append((i, j, seg + j, seg + i))
    if cap:
        f.append(tuple(reversed(range(seg))))
        f.append(tuple(range(seg, 2 * seg)))
    o = mesh("cilindro", v, f)
    o.location = loc
    o.rotation_euler = rot
    return finish(o, m, parent, bevel)


def sphere(loc, r, m, parent=None, scale=(1, 1, 1), seg=24, rot=(0, 0, 0)):
    rings = max(8, seg // 2)
    v = [(0, 0, -r)]
    for k in range(1, rings):
        th = math.pi * k / rings - math.pi / 2
        for i in range(seg):
            a = TAU * i / seg
            v.append((r * math.cos(th) * math.cos(a), r * math.cos(th) * math.sin(a), r * math.sin(th)))
    v.append((0, 0, r))
    top = len(v) - 1
    f = [(0, 1 + (i + 1) % seg, 1 + i) for i in range(seg)]
    for k in range(rings - 2):
        base = 1 + k * seg
        for i in range(seg):
            j = (i + 1) % seg
            f.append((base + i, base + j, base + seg + j, base + seg + i))
    base = 1 + (rings - 2) * seg
    f += [(base + i, base + (i + 1) % seg, top) for i in range(seg)]
    o = mesh("esfera", v, f)
    o.location = loc
    o.scale = scale
    o.rotation_euler = rot
    return finish(o, m, parent)


def torus(loc, R, r, m, parent=None, rot=(0, 0, 0), seg=64, sub=12):
    v, f = [], []
    for i in range(seg):
        a = TAU * i / seg
        for j in range(sub):
            b = TAU * j / sub
            v.append(((R + r * math.cos(b)) * math.cos(a), (R + r * math.cos(b)) * math.sin(a), r * math.sin(b)))
    for i in range(seg):
        for j in range(sub):
            a, b = i * sub + j, ((i + 1) % seg) * sub + j
            c, d = ((i + 1) % seg) * sub + (j + 1) % sub, i * sub + (j + 1) % sub
            f.append((a, b, c, d))
    o = mesh("aro", v, f)
    o.location = loc
    o.rotation_euler = rot
    return finish(o, m, parent)


def prism(loc, pts, depth, m, parent=None, rot=(0, 0, 0), bevel=0.02):
    """Extruye un polígono dibujado en el plano XZ (de frente a la cámara)."""
    n = len(pts)
    v = [(x, -depth / 2, z) for x, z in pts] + [(x, depth / 2, z) for x, z in pts]
    f = [tuple(range(n)), tuple(reversed(range(n, 2 * n)))]
    f += [(i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(n)]
    o = mesh("prisma", v, f)
    o.location = loc
    o.rotation_euler = rot
    return finish(o, m, parent, bevel)


def tube(points, r, m, parent=None):
    cu = bpy.data.curves.new("tubo", "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = r
    cu.bevel_resolution = 4
    cu.use_fill_caps = True
    sp = cu.splines.new("POLY")
    sp.points.add(len(points) - 1)
    for p, c in zip(sp.points, points):
        p.co = (*c, 1)
    o = link(bpy.data.objects.new("tubo", cu))
    cu.materials.append(m)
    if parent:
        o.parent = parent
    return o


def smooth01(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def pulse(t, at, width=0.16):
    """Campana periódica centrada en `at` (en fracción del bucle)."""
    d = abs((t - at + 0.5) % 1.0 - 0.5)
    return smooth01(1 - d / width)


# ---------------------------------------------------------------- piezas


def island(w, d, h=0.5, top="#e9d9ae", side="#c59a66", center=(0, 0)):
    cx, cy = center
    box((cx, cy, -0.12), (w, d, 0.24), mat(top, 0.85), bevel=0.11)
    box((cx, cy, -0.24 - h / 2), (w * 0.96, d * 0.96, h), mat(side, 0.9), bevel=0.14)


class Water:
    def __init__(self, x0, x1, y0, y1, z, color="#2f8fd8", warm="#ff7a45", nx=46, ny=30, amp=0.06):
        self.amp, self.z = amp, z
        verts, faces = [], []
        for j in range(ny + 1):
            for i in range(nx + 1):
                verts.append((x0 + (x1 - x0) * i / nx, y0 + (y1 - y0) * j / ny, z))
        for j in range(ny):
            for i in range(nx):
                a = j * (nx + 1) + i
                faces.append((a, a + 1, a + nx + 2, a + nx + 1))
        self.obj = mesh("mar", verts, faces)
        self.base = verts
        self.x0, self.x1, self.y0, self.y1 = x0, x1, y0, y1
        m = mat(color, 0.2, name=f"mar{x0}{y0}{color}")
        self.obj.data.materials.append(m)
        self.warm_m = m
        self.warm = bool(warm)
        if warm:
            # mancha de agua caliente con borde difuminado (mezcla de colores según la distancia al centro)
            nt = m.node_tree
            bsdf = nt.nodes["Principled BSDF"]
            cx, cy = x0 + (x1 - x0) * 0.45, y0 + (y1 - y0) * 0.45
            rx, ry = (x1 - x0) * 0.46, (y1 - y0) * 0.44
            geo = nt.nodes.new("ShaderNodeTexCoord")

            def vmath(op, a_, b_):
                n = nt.nodes.new("ShaderNodeVectorMath")
                n.operation = op
                nt.links.new(a_, n.inputs[0])
                n.inputs[1].default_value = b_
                return n.outputs[0]

            v = vmath("SUBTRACT", geo.outputs["Object"], (cx, cy, 0))
            v = vmath("MULTIPLY", v, (1 / rx, 1 / ry, 0))
            length = nt.nodes.new("ShaderNodeVectorMath")
            length.operation = "LENGTH"
            nt.links.new(v, length.inputs[0])
            noise = nt.nodes.new("ShaderNodeTexNoise")
            noise.inputs["Scale"].default_value = 1.6
            nt.links.new(geo.outputs["Object"], noise.inputs["Vector"])
            add = nt.nodes.new("ShaderNodeMath")
            add.operation = "ADD"
            nt.links.new(length.outputs["Value"], add.inputs[0])
            nt.links.new(noise.outputs["Fac"], add.inputs[1])
            ramp = nt.nodes.new("ShaderNodeValToRGB")
            els = ramp.color_ramp.elements
            els[0].position, els[0].color = 0.55, hexc("#ff4a2f")
            els[1].position, els[1].color = 1.0, hexc(color)
            mid = els.new(0.78)
            mid.color = hexc(warm)
            half = nt.nodes.new("ShaderNodeMath")
            half.operation = "MULTIPLY"
            half.inputs[1].default_value = 0.66
            nt.links.new(add.outputs[0], half.inputs[0])
            nt.links.new(half.outputs[0], ramp.inputs["Fac"])
            nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
            nt.links.new(ramp.outputs["Color"], bsdf.inputs["Emission Color"])
        # faldón frontal y lateral para que el agua tenga volumen
        side = mat("#1f6fb5", 0.35)
        box(((x0 + x1) / 2, y0 + 0.02, z - 0.2), (x1 - x0, 0.06, 0.34), side, bevel=0.01)
        box((x0 + 0.02, (y0 + y1) / 2, z - 0.2), (0.06, y1 - y0, 0.34), side, bevel=0.01)
        box(((x0 + x1) / 2, (y0 + y1) / 2, z - 0.28), (x1 - x0 - 0.05, y1 - y0 - 0.05, 0.16), side, bevel=0.01)

    def height(self, x, y, t):
        return self.amp * (math.sin(x * 3.0 + y * 1.4 + TAU * t * 2) * 0.6 + math.sin(y * 4.2 - x * 1.1 - TAU * t * 3) * 0.4)

    def update(self, t):
        co = []
        for x, y, z in self.base:
            edge = 0 if (x in (self.x0, self.x1) or y in (self.y0, self.y1)) else 1
            co.extend((x, y, z + edge * self.height(x, y, t)))
        self.obj.data.vertices.foreach_set("co", co)
        self.obj.data.update()
        if self.warm:
            emit_strength(self.warm_m, 0.06 + 0.2 * (0.5 + 0.5 * math.sin(TAU * t * 2)))


class Thermo:
    def __init__(self, loc, h=1.5, parent=None):
        n = empty(loc, parent)
        glass = mat("#ffffff", 0.1, alpha=0.35)
        red = mat("#e5362f", 0.3, emit=0.5)
        cyl((0, 0, h / 2 + 0.2), 0.14, h, glass, n)
        sphere((0, 0, h + 0.2), 0.14, glass, n)
        sphere((0, 0, 0.2), 0.25, red, n)
        self.h = h
        self.col = cyl((0, 0, 0.2), 0.075, 1, red, n, bevel=0)
        for k in range(5):
            box((0.17, -0.06, 0.55 + k * (h - 0.5) / 4), (0.12, 0.03, 0.035), mat("#31485f"), n, bevel=0.005)

    def set(self, level):
        h = 0.12 + level * (self.h - 0.18)
        self.col.scale = (1, 1, h)
        self.col.location.z = 0.2 + h / 2


class Cloud:
    def __init__(self, loc, s=1.0, color="#f4f8ff"):
        self.base = Vector(loc)
        self.n = empty(loc)
        m = mat(color, 0.95)
        for x, y, z, r in ((0, 0, 0, 0.55), (-0.55, 0, -0.12, 0.4), (0.55, 0.05, -0.1, 0.42),
                           (-0.2, -0.2, 0.18, 0.36), (0.25, 0.1, 0.25, 0.4), (0.95, 0, -0.22, 0.25), (-0.95, 0, -0.22, 0.24)):
            sphere((x * s, y * s, z * s), r * s, m, self.n, seg=32)

    def update(self, t, phase=0.0):
        self.n.location = self.base + Vector((0.1 * math.sin(TAU * (t + phase)), 0, 0.06 * math.sin(TAU * (2 * t + phase))))


class Rain:
    def __init__(self, center, wx, wy, top, bottom, n=40, seed=3):
        rnd = random.Random(seed)
        m = mat("#2d8cff", 0.2, emit=0.5)
        self.top, self.bottom = top, bottom
        self.drops = []
        for _ in range(n):
            x = center[0] + rnd.uniform(-wx, wx)
            y = center[1] + rnd.uniform(-wy, wy)
            o = sphere((x, y, top), 0.045, m, scale=(0.8, 0.8, 2.4), seg=10)
            self.drops.append((o, rnd.random(), rnd.choice((3, 4))))

    def update(self, t, intensity=1.0):
        shown = len(self.drops) * intensity
        for idx, (o, ph, speed) in enumerate(self.drops):
            k = (ph + t * speed) % 1.0
            o.location.z = self.top + (self.bottom - self.top) * k
            s = min(1.0, k * 6, (1 - k) * 6) * (1.0 if idx < shown else 0.0)
            o.scale = (0.8 * s, 0.8 * s, 2.4 * s)


class Mosquito:
    def __init__(self, s=1.0):
        self.n = empty()
        self.n.scale = (s, s, s)
        dark = mat("#242b3a", 0.4)
        wing = mat("#bfe3ff", 0.15, alpha=0.55, emit=0.15)
        white = mat("#f5f7fa", 0.5)
        sphere((0.02, 0, 0), 0.13, dark, self.n, scale=(1.1, 0.9, 0.9))
        sphere((-0.24, 0, -0.04), 0.12, dark, self.n, scale=(1.8, 0.75, 0.75), rot=(0, -0.25, 0))
        for k in range(3):
            torus((-0.17 - k * 0.1, 0, -0.025 - k * 0.025), 0.085 - k * 0.01, 0.014, white, self.n, rot=(0, math.pi / 2 - 0.25, 0), seg=24, sub=6)
        sphere((0.19, 0, 0.04), 0.085, dark, self.n)
        for y in (-0.055, 0.055):
            sphere((0.23, y, 0.065), 0.035, mat("#ff4d3d", 0.2, emit=0.8), self.n, seg=12)
        tube([(0.25, 0, 0.01), (0.37, 0, -0.07), (0.45, 0, -0.17)], 0.013, dark, self.n)
        for x, dx in ((0.08, 0.2), (-0.01, 0.0), (-0.1, -0.22)):
            for side in (-1, 1):
                tube([(x, side * 0.06, -0.06), (x + dx * 0.6, side * 0.24, -0.02), (x + dx, side * 0.34, -0.3)], 0.011, dark, self.n)
        self.wings = []
        for side in (-1, 1):
            hinge = empty((0, side * 0.06, 0.09), self.n)
            sphere((-0.1, side * 0.21, 0), 0.22, wing, hinge, scale=(0.75, 1.0, 0.05), rot=(0, 0, side * 0.35))
            self.wings.append((hinge, side))

    def update(self, t, pos, heading, wing_cycles=40):
        self.n.location = pos
        self.n.rotation_euler = (0.08 * math.sin(TAU * t * 6), 0.1 * math.sin(TAU * t * 4), heading)
        a = 0.55 * math.sin(TAU * t * wing_cycles + 0.7)
        for hinge, side in self.wings:
            hinge.rotation_euler = (side * (0.25 + a), 0, 0)


def house(loc, s=1.0, wall="#ffd9a0", roof="#d9573b", parent=None, rot=0.0):
    n = empty(loc, parent)
    n.scale = (s, s, s)
    n.rotation_euler.z = rot
    box((0, 0, 0.45), (1.2, 1.0, 0.9), mat(wall, 0.8), n)
    prism((0, 0, 0.9), [(-0.74, 0), (0.74, 0), (0, 0.58)], 1.16, mat(roof, 0.65), n, bevel=0.035)
    box((-0.22, -0.505, 0.3), (0.3, 0.05, 0.6), mat("#6b4a35"), n)
    box((0.27, -0.505, 0.52), (0.3, 0.05, 0.28), mat("#9fd4ff", 0.1, emit=0.35), n)
    return n


def health_post(loc, s=1.0, parent=None):
    n = empty(loc, parent)
    n.scale = (s, s, s)
    white, red = mat("#f7f9fc", 0.7), mat("#e5362f", 0.4, emit=0.25)
    box((0, 0, 0.55), (1.45, 1.0, 1.1), white, n)
    box((0, 0, 1.17), (1.6, 1.12, 0.16), mat("#1c5cab", 0.5), n)
    box((0, -0.515, 0.78), (0.42, 0.04, 0.13), red, n, bevel=0.015)
    box((0, -0.52, 0.78), (0.13, 0.04, 0.42), red, n, bevel=0.015)
    box((0, -0.505, 0.26), (0.36, 0.05, 0.52), mat("#4a7fb8", 0.2), n)
    for x in (-0.48, 0.48):
        box((x, -0.505, 0.5), (0.24, 0.05, 0.3), mat("#9fd4ff", 0.1, emit=0.35), n)
    return n


def palm(loc, s=1.0, phase=0.0):
    n = empty(loc)
    n.scale = (s, s, s)
    trunk = [(0, 0, 0), (0.06, 0, 0.42), (0.16, 0, 0.82), (0.3, 0, 1.18)]
    tube(trunk, 0.08, mat("#9a6a3f", 0.9), n)
    crown = empty(trunk[-1], n)
    leaf = mat("#2fa35a", 0.7)
    for k in range(6):
        a = TAU * k / 6 + 0.3
        sphere((0.34 * math.cos(a), 0.34 * math.sin(a), -0.03), 0.4, leaf, crown, scale=(1, 0.28, 0.09), rot=(0, 0.35, a))
    sphere((0.02, -0.06, -0.08), 0.09, mat("#7c4a22"), crown)
    return crown, phase


def sway(crown_phase, t):
    crown, ph = crown_phase
    crown.rotation_euler = (0.05 * math.sin(TAU * (t * 2 + ph)), 0.07 * math.sin(TAU * (t + ph)), 0.08 * math.sin(TAU * (t + ph)))


LAST_WATER = [None]  # el agua del último balde creado (la escena del simulador la sube y la baja)


def bucket(loc, s=1.0, color="#2f7fd0", parent=None):
    n = empty(loc, parent)
    n.scale = (s, s, s)
    cyl((0, 0, 0.3), 0.27, 0.6, mat(color, 0.4), n, r2=0.36, cap=False, bevel=0)
    cyl((0, 0, 0.04), 0.27, 0.06, mat(color, 0.4), n)
    torus((0, 0, 0.6), 0.36, 0.035, mat("#d9ecff", 0.3), n)
    LAST_WATER[0] = cyl((0, 0, 0.5), 0.33, 0.02, mat("#59c3ff", 0.05, emit=0.3), n, bevel=0)
    return n


def tire(loc, s=1.0):
    n = empty(loc)
    n.scale = (s, s, s)
    torus((0, 0, 0.13), 0.28, 0.13, mat("#2b2f36", 0.8), n)
    cyl((0, 0, 0.1), 0.18, 0.02, mat("#59c3ff", 0.05, emit=0.3), n, bevel=0)
    return n


class Ripple:
    def __init__(self, loc, r, color="#d7f2ff", n=2):
        self.items = []
        for k in range(n):
            m = mat(color, 0.2, emit=0.6, alpha=0.8, name=f"onda{loc}{k}")
            o = torus(loc, r, 0.012, m, sub=6)
            self.items.append((o, m, k / n))

    def update(self, t, cycles=3):
        for o, m, ph in self.items:
            k = (t * cycles + ph) % 1.0
            o.scale = (0.2 + 0.85 * k,) * 3
            glow_alpha(m, 0.9 * (1 - k))


class Pulse:
    """Anillos que se expanden (alerta)."""

    def __init__(self, loc, r, color="#ff3b30", n=3, rot=(0, 0, 0), thick=0.03):
        self.items = []
        for k in range(n):
            m = mat(color, 0.3, emit=2.0, alpha=0.8, name=f"pulso{loc}{k}{color}")
            o = torus(loc, r, thick, m, rot=rot, sub=8)
            self.items.append((o, m, k / n))

    def update(self, t, cycles=2, strength=1.0):
        for o, m, ph in self.items:
            k = (t * cycles + ph) % 1.0
            o.scale = (0.25 + k,) * 3
            glow_alpha(m, (1 - k) ** 1.5 * 0.9 * strength)


class Flow:
    """Puntos que viajan por un arco: «esto lleva a aquello»."""

    def __init__(self, a, b, lift=0.8, n=7, color="#ffffff", r=0.055):
        self.a, self.b, self.lift = Vector(a), Vector(b), lift
        m = mat(color, 0.3, emit=1.1)
        self.dots = [(sphere(a, r, m, seg=12), k / n) for k in range(n)]

    def update(self, t, cycles=2):
        for o, ph in self.dots:
            k = (ph + t * cycles) % 1.0
            p = self.a.lerp(self.b, k)
            p.z += self.lift * math.sin(math.pi * k)
            o.location = p
            s = min(1.0, k * 5, (1 - k) * 5)
            o.scale = (s, s, s)


def pin(loc, h, color, s=1.0, label_ring=False):
    n = empty(loc)
    n.scale = (s, s, s)
    m = mat(color, 0.35, emit=0.15, name=f"pin{loc}{color}")
    cyl((0, 0, h / 2), 0.045, h, mat("#ffffff", 0.4), n)
    head = sphere((0, 0, h + 0.12), 0.22, m, n)
    cyl((0, 0, 0.02), 0.2, 0.03, mat(color, 0.6), n)
    return n, head, m


def check(loc, s=1.0):
    n = empty(loc)
    cyl((0, 0, 0), 0.42, 0.14, mat("#12a34a", 0.35, emit=0.25), n, rot=(math.pi / 2, 0, 0), bevel=0.04)
    tube([(-0.2, -0.1, 0.0), (-0.05, -0.1, -0.15), (0.23, -0.1, 0.16)], 0.055, mat("#ffffff", 0.4, emit=0.4), n)
    n.scale = (s, s, s)
    return n


def bell(loc, s=1.0):
    n = empty(loc)
    n.scale = (s, s, s)
    gold = mat("#ffb81f", 0.3, emit=0.25, metal=0.2)
    sphere((0, 0, 0.12), 0.27, gold, n, scale=(1, 1, 1.15))
    cyl((0, 0, -0.08), 0.37, 0.22, gold, n, r2=0.27)
    torus((0, 0, -0.19), 0.37, 0.04, gold, n)
    sphere((0, 0, -0.28), 0.09, gold, n)
    sphere((0, 0, 0.46), 0.07, gold, n)
    return n


def person(loc, s=1.0, shirt="#7a5cd6"):
    n = empty(loc)
    n.scale = (s, s, s)
    for x in (-0.1, 0.1):
        cyl((x, 0, 0.22), 0.075, 0.44, mat("#2f4560"), n)
    cyl((0, 0, 0.66), 0.23, 0.5, mat(shirt, 0.7), n, r2=0.17, bevel=0.06)
    sphere((0, 0, 1.12), 0.19, mat("#d99a6c", 0.7), n)
    sphere((0, 0.02, 1.2), 0.19, mat("#3a271c", 0.9), n, scale=(1.05, 1.02, 0.75))
    arm = empty((0.2, 0, 0.84), n)
    tube([(0, 0, 0), (0.18, -0.1, -0.18), (0.36, -0.18, -0.14)], 0.055, mat(shirt, 0.7), arm)
    tube([(-0.2, 0, 0.84), (-0.31, 0, 0.55), (-0.33, -0.05, 0.38)], 0.055, mat(shirt, 0.7), n)
    return n, arm


# ---------------------------------------------------------------- escenas
# Cada una devuelve (camara, actualizar). camara = (objetivo, ancho_ortográfico, elevación°, azimut°)


def scene_hero():
    """Del mar caliente a la alerta, en cinco pasos que se iluminan uno tras otro."""
    island(10.6, 5.0, center=(0.4, 0))
    water = Water(-4.8, -1.55, -2.42, 2.42, 0.1, nx=34, ny=44, amp=0.075)
    # 1. mar caliente
    buoy = empty((-3.35, -0.55, 0.15))
    torus((0, 0, 0.05), 0.34, 0.13, mat("#ffb81f", 0.45), buoy)
    thermo = Thermo((0, 0, -0.05), 1.65, buoy)
    heat = []
    for k, (x, y) in enumerate(((-4.0, 0.5), (-2.55, 0.15), (-3.5, 1.4), (-2.3, -1.35), (-4.2, -1.35))):
        m = mat("#ff8a4c", 0.3, emit=1.0, alpha=0.7, name=f"calor{k}")
        pts = [(0.09 * math.sin(i * 1.1), 0, i * 0.09) for i in range(8)]
        o = tube(pts, 0.032, m)
        heat.append((o, m, x, y, k / 5))
    # 2. nube y lluvia
    cloud = Cloud((-0.65, 0.85, 3.15), 0.95, "#e7eefb")
    rain = Rain((-0.65, 0.75), 1.05, 0.65, 2.65, 0.1, n=46)
    # 3. casa y criaderos
    house((0.15, 1.25, 0), 0.95)
    bk = bucket((0.4, -0.85, 0), 1.15)
    tire((1.25, -0.25, 0), 0.95)
    ripple = Ripple((0.4, -0.85, 0.6), 0.34)
    # 4. zancudos
    m1, m2, m3 = Mosquito(1.35), Mosquito(0.85), Mosquito(0.7)
    # 5. puesto de salud y alerta
    health_post((3.85, 0.75, 0), 1.08)
    bl = bell((3.85, 0.55, 2.35), 1.0)
    alert = Pulse((3.85, 0.55, 2.3), 0.85, rot=(math.pi / 2, 0, 0), thick=0.028)
    beacon_m = mat("#ff3b30", 0.2, emit=2.0, name="baliza")
    cyl((4.35, 0.75, 1.39), 0.12, 0.2, beacon_m)
    family = person((3.0, -0.95, 0), 0.85)
    person((3.6, -1.15, 0), 0.62, "#eb6834")
    palms = [palm((-1.05, 1.9, 0), 1.0, 0.1), palm((5.15, -1.5, 0), 0.9, 0.55), palm((2.05, 1.85, 0), 0.75, 0.8)]
    flows = [
        Flow((-2.75, -0.6, 1.5), (-1.55, 0.5, 2.8), 0.5),
        Flow((-0.75, 0.2, 2.2), (0.25, -0.8, 0.95), 0.35),
        Flow((0.75, -0.85, 0.9), (1.75, -0.6, 1.5), 0.45),
        Flow((2.15, -0.35, 1.75), (3.15, 0.3, 2.3), 0.4),
    ]
    stage_x = (-3.35, -0.65, 0.4, 1.85, 3.85)
    stage_y = (-0.55, 0.15, -0.85, -0.55, -0.35)
    halos = []
    for k in range(5):
        hm = mat("#ffffff", 0.3, emit=1.6, alpha=0.0, name=f"foco{k}")
        z = 0.27 if k == 0 else 0.03
        halos.append((torus((stage_x[k], stage_y[k], z), 0.72, 0.035, hm), hm))
    bell_base = bl.location.copy()

    def update(t):
        water.update(t)
        buoy.location.z = 0.14 + 0.05 * math.sin(TAU * t * 2)
        buoy.rotation_euler.y = 0.07 * math.sin(TAU * t * 2 + 1)
        thermo.set(0.45 + 0.5 * smooth01(0.5 - 0.5 * math.cos(TAU * t)) if t < 0.5 else 0.95 - 0.5 * smooth01((t - 0.55) / 0.45))
        for o, m, x, y, ph in heat:
            k = (t * 3 + ph) % 1.0
            o.location = (x, y, 0.2 + k * 1.1)
            glow_alpha(m, 0.85 * math.sin(math.pi * k))
        cloud.update(t)
        rain.update(t)
        ripple.update(t, 4)
        a = TAU * t
        m1.update(t, (1.85 + 0.42 * math.cos(a * 2), -0.65 + 0.38 * math.sin(a * 2), 1.65 + 0.2 * math.sin(a * 4)), math.pi - 0.45 + 0.35 * math.sin(a * 2))
        m2.update(t + 0.3, (0.7 + 0.55 * math.cos(-a * 2 + 2), -0.75 + 0.4 * math.sin(-a * 2 + 2), 1.15 + 0.15 * math.sin(a * 6)), 0.4 + 0.6 * math.sin(a * 2))
        m3.update(t + 0.6, (1.4 + 0.3 * math.cos(a * 3), 0.15 + 0.3 * math.sin(a * 3), 1.25 + 0.12 * math.sin(a * 5)), -2.4 + 0.5 * math.sin(a * 3))
        for f in flows:
            f.update(t, 4)
        strong = pulse(t, 0.9, 0.22)
        alert.update(t, 4, 0.35 + 0.65 * strong)
        bl.rotation_euler.y = (0.12 + 0.28 * strong) * math.sin(TAU * t * 12)
        bl.location = bell_base + Vector((0, 0, 0.05 * math.sin(TAU * t * 2)))
        emit_strength(beacon_m, 0.5 + 4.0 * (0.5 + 0.5 * math.sin(TAU * t * 8)))
        family[1].rotation_euler.y = -0.15 + 0.15 * math.sin(TAU * t * 4)
        for p in palms:
            sway(p, t)
        for k, (o, hm) in enumerate(halos):
            v = pulse(t, 0.1 + 0.2 * k, 0.14)
            glow_alpha(hm, 0.95 * v)
            o.scale = (0.75 + 0.35 * v,) * 3

    return ((0.35, -0.2, 1.32), 11.3, 30, -4), update


def scene_ciudadano():
    """Mira el semáforo, tapa el agua y avisa."""
    island(6.2, 4.2, top="#cfe6b8")
    house((-1.55, 0.7, 0), 1.25)
    # semáforo
    cyl((1.7, 0.5, 0.55), 0.09, 1.1, mat("#33415c"))
    box((1.7, 0.5, 1.95), (0.78, 0.45, 1.85), mat("#252f45", 0.5), bevel=0.2)
    lights = []
    for z, col, name in ((2.52, "#ff3b30", "sr"), (1.95, "#ffb81f", "sa"), (1.38, "#18c25a", "sv")):
        m = mat(col, 0.25, emit=0.1, name=name)
        sphere((1.7, 0.27, z), 0.23, m, scale=(1, 0.45, 1))
        lights.append(m)
    ring = Pulse((1.7, 0.2, 2.52), 0.55, rot=(math.pi / 2, 0, 0), thick=0.022)
    bk = bucket((0.55, -0.9, 0), 1.2)
    lid = empty((0.55, -0.9, 1.6))
    cyl((0, 0, 0), 0.47, 0.09, mat("#ff8a4c", 0.4), lid)
    sphere((0, 0, 0.1), 0.1, mat("#ff8a4c", 0.4), lid)
    ok = check((0.55, -1.0, 1.65), 0.85)
    pn, arm = person((-0.5, -0.95, 0), 1.15, "#1c5cab")
    mq = Mosquito(1.0)
    p = palm((-2.5, -1.1, 0), 0.85)
    tire((2.35, -1.1, 0), 0.9)

    def update(t):
        for k, m in enumerate(lights):
            emit_strength(m, (2.2 + 1.2 * math.sin(TAU * t * 6)) if k == 0 else 0.04)
        ring.update(t, 3)
        # la tapa baja, se queda y sube
        down = smooth01((t - 0.18) / 0.22) * (1 - smooth01((t - 0.82) / 0.16))
        lid.location.z = 1.75 - 0.97 * down
        lid.rotation_euler.y = -0.35 * (1 - down)
        arm.rotation_euler.y = -0.35 * (1 - down) + 0.1 * down
        v = smooth01((t - 0.44) / 0.1) * (1 - smooth01((t - 0.8) / 0.08))
        ok.scale = (0.85 * v * (1 + 0.25 * math.sin(math.pi * v)),) * 3
        ok.location.z = 1.4 + 0.4 * v
        # el zancudo se aleja cuando el balde queda tapado
        away = down
        a = TAU * t
        mq.update(t, (0.75 + 0.35 * math.cos(a * 2) - 1.6 * away * 0.0 + 1.9 * away, -0.8 + 0.3 * math.sin(a * 2), 1.45 + 0.15 * math.sin(a * 4) + 1.5 * away), math.pi - 0.4 + math.sin(a * 2) * 0.4)
        mq.n.scale = (1 - 0.8 * away,) * 3
        sway(p, t)

    return ((0.0, -0.1, 1.15), 7.0, 24, -8), update


def _map_base():
    island(6.4, 4.4, top="#dcefc4", side="#8fb877")
    Water(-3.18, -1.55, -2.18, 2.18, 0.04, color="#3d9be0", warm=None, nx=16, ny=36, amp=0.03)
    for k, (x, y, r) in enumerate(((1.9, 1.3, 0.75), (2.45, 0.7, 0.55), (1.2, 1.65, 0.45))):
        cyl((x, y, r * 0.45), r, r * 0.9, mat("#79b565", 0.9), r2=0.04, seg=7)
    tube([(-1.3, -1.8, 0.03), (-0.6, -0.9, 0.03), (0.1, -0.4, 0.03), (0.35, 0.5, 0.03), (-0.25, 1.4, 0.03)], 0.07, mat("#f6efdb", 0.9))
    tube([(0.1, -0.4, 0.035), (1.2, -0.75, 0.035), (2.5, -0.55, 0.035)], 0.07, mat("#f6efdb", 0.9))


def scene_autoridad():
    """Mapa: la lupa encuentra el distrito en rojo."""
    _map_base()
    pins = [pin((-0.55, 0.85, 0), 0.55, "#18a84a"), pin((1.0, 0.45, 0), 0.75, "#ffb81f"),
            pin((1.7, -1.15, 0), 0.45, "#18a84a"), pin((-0.95, -0.95, 0), 0.7, "#ffb81f"),
            pin((0.45, -0.65, 0), 1.35, "#ff3b30", 1.15)]
    alert = Pulse((0.45, -0.65, 0.06), 0.95)
    house((-0.05, 0.95, 0), 0.4)
    house((1.45, -0.15, 0), 0.38, "#bfe0ff", "#1c5cab")
    health_post((2.3, -1.45, 0), 0.4)
    lens = empty()
    torus((0, 0, 0), 0.62, 0.075, mat("#1c3f72", 0.3, metal=0.4), lens, rot=(math.pi / 2, 0, 0))
    cyl((0, 0, 0), 0.6, 0.02, mat("#cfeaff", 0.03, alpha=0.22, emit=0.2), lens, rot=(math.pi / 2, 0, 0), bevel=0)
    tube([(0.44, 0, -0.44), (0.95, 0, -0.95)], 0.1, mat("#1c3f72", 0.4), lens)
    stops = [Vector((-0.55, -1.45, 1.0)), Vector((1.1, -1.2, 1.1)), Vector((0.45, -1.5, 1.55))]

    def update(t):
        if t < 0.25:
            pos = stops[0].lerp(stops[1], smooth01((t - 0.06) / 0.19))
        elif t < 0.5:
            pos = stops[1].lerp(stops[2], smooth01((t - 0.3) / 0.18))
        elif t < 0.82:
            pos = stops[2]
        else:
            pos = stops[2].lerp(stops[0], smooth01((t - 0.82) / 0.18))
        lens.location = pos + Vector((0, 0, 0.04 * math.sin(TAU * t * 4)))
        found = smooth01((t - 0.45) / 0.1) * (1 - smooth01((t - 0.84) / 0.1))
        alert.update(t, 4, 0.35 + 0.65 * found)
        for k, (n, head, m) in enumerate(pins):
            bob = 0.05 * math.sin(TAU * (t * 2 + k * 0.2))
            head.location.z = n_h[k] + bob
        head = pins[-1][1]
        head.scale = (1 + 0.4 * found,) * 3
        emit_strength(pins[-1][2], 0.3 + 1.6 * found * (0.6 + 0.4 * math.sin(TAU * t * 8)))

    n_h = [p[1].location.z for p in pins]
    return ((0.0, -0.1, 0.75), 7.1, 33, 0), update


def scene_plan():
    """La brigada recorre los distritos y los pasa de rojo a verde."""
    _map_base()
    route = [Vector((-1.15, -1.6, 0)), Vector((-0.5, -0.82, 0)), Vector((0.12, -0.42, 0)), Vector((1.2, -0.76, 0)), Vector((2.5, -0.56, 0))]
    spots = [((-0.95, -0.55, 0), 0.14), ((0.35, 0.2, 0), 0.42), ((1.35, -0.15, 0), 0.66)]
    pins = []
    for k, (loc, at) in enumerate(spots):
        n, head, _ = pin(loc, 0.95, "#ff3b30")
        m = mat("#ff3b30", 0.35, emit=0.2, name=f"estado{k}")
        head.data.materials[0] = m
        for ch in n.children:
            if abs(ch.location.z - 0.02) < 1e-4:  # la base del pin cambia de color con la cabeza
                ch.data.materials[0] = m
        ck = check((loc[0], loc[1] - 0.1, 1.75), 0.4)
        ring = Pulse((loc[0], loc[1], 0.05), 0.6, n=2)
        pins.append((m, ck, ring, at, head))
    truck = empty()
    white, blue = mat("#ffffff", 0.45), mat("#1c5cab", 0.4)
    box((-0.12, 0, 0.42), (0.68, 0.46, 0.46), white, truck, bevel=0.08)
    box((0.37, 0, 0.34), (0.32, 0.44, 0.32), blue, truck, bevel=0.09)
    box((0.47, 0, 0.43), (0.14, 0.38, 0.12), mat("#9fd4ff", 0.08, emit=0.4), truck)
    box((-0.12, -0.24, 0.44), (0.26, 0.02, 0.08), mat("#e5362f", 0.3, emit=0.5), truck, bevel=0.008)
    box((-0.12, -0.245, 0.44), (0.08, 0.02, 0.26), mat("#e5362f", 0.3, emit=0.5), truck, bevel=0.008)
    siren = mat("#ff9f1a", 0.2, emit=2, name="sirena")
    sphere((0.1, 0, 0.7), 0.08, siren, truck)
    for x in (-0.3, 0.34):
        for y in (-0.24, 0.24):
            cyl((x, y, 0.16), 0.14, 0.1, mat("#232a36", 0.8), truck, rot=(math.pi / 2, 0, 0))
    truck.scale = (1.15,) * 3
    lengths = [(route[i + 1] - route[i]).length for i in range(len(route) - 1)]
    total = sum(lengths)

    def along(k):
        d = k * total
        for i, ln in enumerate(lengths):
            if d <= ln or i == len(lengths) - 1:
                a, b = route[i], route[i + 1]
                return a.lerp(b, min(1, d / ln)), math.atan2(b.y - a.y, b.x - a.x)
            d -= ln

    health_post((-0.75, 1.3, 0), 0.45)
    house((0.9, 0.95, 0), 0.38)
    house((2.1, -1.5, 0), 0.38, "#bfe0ff", "#1c5cab")

    def update(t):
        k = smooth01(t / 0.9) if t < 0.9 else 1.0
        pos, heading = along(k)
        h2 = along(min(1, k + 0.04))[1]
        truck.location = pos + Vector((0, 0, 0.03 + 0.02 * abs(math.sin(TAU * t * 14))))
        truck.rotation_euler.z = (heading + h2) / 2
        fade = smooth01(t / 0.04) * (1 - smooth01((t - 0.93) / 0.06))
        truck.scale = (1.15 * fade,) * 3
        emit_strength(siren, 0.4 + 5 * (0.5 + 0.5 * math.sin(TAU * t * 16)))
        for m, ck, ring, at, head in pins:
            done = smooth01((t - at) / 0.07) * (1 - smooth01((t - 0.94) / 0.05))
            red, green = hexc("#ff3b30"), hexc("#16b455")
            col = tuple(red[i] + (green[i] - red[i]) * done for i in range(4))
            b = m.node_tree.nodes["Principled BSDF"]
            b.inputs["Base Color"].default_value = col
            b.inputs["Emission Color"].default_value = col
            ring.update(t, 5, 1 - done)
            ck.scale = (0.45 * done * (1 + 0.5 * math.sin(math.pi * done)),) * 3
            head.scale = (1 + 0.35 * math.sin(math.pi * done),) * 3

    return ((0.0, -0.1, 0.75), 7.1, 33, 0), update


def scene_impacto():
    """Agua, pruebas, camas y cultivos: lo que hay que asegurar."""
    island(6.6, 4.0, top="#e9d9ae")
    items = []

    def pedestal(x, y, color):
        cyl((x, y, 0.07), 0.68, 0.14, mat(color, 0.7), bevel=0.05)
        n = empty((x, y, 0.2))
        items.append(n)
        return n

    water = pedestal(-2.1, 0.45, "#8cc8f5")
    cyl((0, 0, 0.55), 0.4, 0.85, mat("#2f8fd8", 0.15, alpha=0.82), water, bevel=0.15)
    cyl((0, 0, 1.08), 0.14, 0.22, mat("#1c5cab"), water)
    for z in (0.35, 0.72):
        torus((0, 0, z), 0.4, 0.025, mat("#d9ecff"), water)
    kit = pedestal(-0.95, -0.85, "#ffc9c2")
    box((0, 0, 0.42), (0.95, 0.5, 0.65), mat("#ffffff", 0.5), kit, bevel=0.1)
    box((0, -0.26, 0.42), (0.38, 0.03, 0.12), mat("#e5362f", 0.3, emit=0.4), kit, bevel=0.01)
    box((0, -0.265, 0.42), (0.12, 0.03, 0.38), mat("#e5362f", 0.3, emit=0.4), kit, bevel=0.01)
    tube([(-0.2, 0, 0.76), (-0.18, 0, 0.94), (0.18, 0, 0.94), (0.2, 0, 0.76)], 0.05, mat("#33415c"), kit)
    bed = pedestal(0.65, 0.65, "#c9d7ff")
    box((0, 0, 0.32), (1.15, 0.6, 0.14), mat("#4a6fa8"), bed)
    box((0.03, 0, 0.47), (1.08, 0.56, 0.2), mat("#ffffff", 0.8), bed, bevel=0.09)
    box((-0.36, 0, 0.64), (0.3, 0.42, 0.14), mat("#9fd4ff", 0.8), bed, bevel=0.07)
    box((-0.6, 0, 0.55), (0.1, 0.62, 0.6), mat("#4a6fa8"), bed)
    for x in (-0.5, 0.5):
        for y in (-0.22, 0.22):
            cyl((x, y, 0.15), 0.04, 0.3, mat("#33415c"), bed)
    rice = pedestal(1.2, -1.05, "#d8c28e")
    for dx, dz, s in ((-0.28, 0.0, 1.0), (0.3, 0.0, 0.9), (0.0, 0.42, 0.85)):
        sphere((dx, 0, 0.28 + dz), 0.32 * s, mat("#f2e3bd", 0.95), rice, scale=(1, 0.85, 1.05))
        torus((dx, 0, 0.28 + dz + 0.28 * s), 0.1 * s, 0.035, mat("#b98a3f"), rice)
    fruit = pedestal(2.45, 0.35, "#c8e8a8")
    for k in range(4):
        pts = []
        for i in range(9):
            a = -0.2 + 1.7 * i / 8
            pts.append((-0.35 + 0.55 * math.cos(a) + k * 0.05, -0.05 + k * 0.12, 0.75 - 0.52 * math.sin(a) - k * 0.03))
        tube(pts, 0.085, mat("#ffd21f", 0.5), fruit)
    sphere((-0.28, -0.35, 0.34), 0.27, mat("#ff9a2f", 0.45), fruit, scale=(1, 0.9, 1.18), rot=(0, 0.35, 0))
    sphere((-0.24, -0.37, 0.67), 0.09, mat("#2fa35a"), fruit, scale=(1.6, 0.5, 0.35))
    cloud = Cloud((-0.5, 1.2, 2.55), 0.65, "#dfe8f8")
    rain = Rain((-0.5, 1.0), 0.75, 0.45, 2.2, 0.15, n=22)
    p = palm((-2.7, -1.2, 0), 0.75)

    def update(t):
        for k, n in enumerate(items):
            v = pulse(t, 0.1 + 0.2 * k, 0.17)
            n.location.z = 0.2 + 0.35 * v
            n.rotation_euler.z = 0.28 * math.sin(TAU * (t + k * 0.13))
            n.scale = (1 + 0.14 * v,) * 3
        cloud.update(t)
        rain.update(t)
        sway(p, t)

    return ((0.0, -0.05, 0.95), 7.2, 28, 0), update


def scene_nino2027():
    """El mar se calienta y la probabilidad sube temporada tras temporada."""
    island(6.6, 4.2, top="#e9d9ae")
    water = Water(-3.18, -0.4, -2.05, 2.05, 0.1, nx=28, ny=36, amp=0.09)
    buoy = empty((-1.85, -0.6, 0.15))
    torus((0, 0, 0.05), 0.34, 0.13, mat("#ffb81f", 0.45), buoy)
    thermo = Thermo((0, 0, -0.05), 1.7, buoy)
    sun = empty((-2.1, 1.3, 2.45))
    sphere((0, 0, 0), 0.48, mat("#ffb81f", 0.4, emit=1.3), sun)
    rays = empty((0, 0, 0), sun)
    for k in range(10):
        a = TAU * k / 10
        tube([(0.64 * math.cos(a), 0, 0.64 * math.sin(a)), (0.86 * math.cos(a), 0, 0.86 * math.sin(a))], 0.045, mat("#ffb81f", 0.4, emit=1.0), rays)
    bars = []
    for k, (h, col) in enumerate(((0.7, "#7fb6ee"), (1.15, "#ffb81f"), (1.75, "#ff7a2f"), (2.2, "#f0452f"), (1.35, "#ff9a3d"))):
        o = box((0.35 + k * 0.6, -0.35, h / 2), (0.42, 0.42, h), mat(col, 0.45, emit=0.12), bevel=0.07)
        bars.append((o, h))
    for k in range(3):
        n = empty((0.65 + k * 0.95, 1.25, 0))
        box((0, 0, 0.45), (0.72, 0.16, 0.78), mat("#ffffff", 0.6), n)
        box((0, -0.02, 0.8), (0.76, 0.2, 0.2), mat("#1c5cab" if k != 1 else "#e5362f", 0.4), n)
        for i in range(3):
            for j in range(2):
                box((-0.2 + i * 0.2, -0.09, 0.26 + j * 0.22), (0.11, 0.03, 0.12), mat("#c4d3e8"), n, bevel=0.01)
    waves = Flow((-1.5, -0.2, 1.4), (0.35, -0.5, 1.3), 0.8, color="#ff8a4c", r=0.075)
    p = palm((2.9, -1.45, 0), 0.8)

    def update(t):
        water.update(t)
        buoy.location.z = 0.14 + 0.06 * math.sin(TAU * t * 2)
        up = smooth01(t / 0.55) * (1 - smooth01((t - 0.86) / 0.14))
        thermo.set(0.3 + 0.68 * up)
        for k, (o, h) in enumerate(bars):
            g = smooth01((t - 0.08 - k * 0.09) / 0.2) * (1 - smooth01((t - 0.88) / 0.11))
            s = 0.08 + 0.92 * g
            o.scale.z = s
            o.location.z = h * s / 2
        sun.scale = (1 + 0.1 * math.sin(TAU * t * 2),) * 3
        rays.rotation_euler.y = TAU * t / 5
        waves.update(t, 2)
        sway(p, t)

    return ((0.0, -0.05, 1.15), 7.2, 25, 0), update


def scene_modelo():
    """Datos (lluvia, mar, casos) → modelo → semáforo de riesgo."""
    island(7.0, 4.0, top="#dbe6f7", side="#8ea6c9")
    cloud = Cloud((-2.35, 0.7, 2.15), 0.55)
    rain = Rain((-2.35, 0.6), 0.55, 0.3, 1.9, 1.1, n=14)
    water = Water(-3.0, -1.7, -1.6, -0.35, 0.12, nx=14, ny=12, amp=0.05)
    sheet = empty((-1.75, 0.45, 0.05))
    box((0, 0, 0.55), (0.85, 0.12, 1.05), mat("#ffffff", 0.6), sheet)
    for k, (h, c) in enumerate(((0.28, "#2f8fd8"), (0.5, "#2f8fd8"), (0.72, "#eb6834"))):
        box((-0.23 + k * 0.23, -0.08, 0.18 + h / 2), (0.14, 0.05, h), mat(c, 0.4, emit=0.2), sheet, bevel=0.015)
    chip = empty((0.35, 0, 0.9))
    box((0, 0, 0), (1.35, 0.75, 1.35), mat("#1c3f72", 0.35, metal=0.3), chip, bevel=0.2)
    core_m = mat("#46d7ff", 0.2, emit=1.5, name="nucleo")
    box((0, -0.38, 0), (0.68, 0.06, 0.68), core_m, chip, bevel=0.09)
    gear = empty((0, -0.45, 0), chip)
    torus((0, 0, 0), 0.19, 0.05, mat("#ffffff", 0.3, emit=0.5), gear, rot=(math.pi / 2, 0, 0))
    for k in range(8):
        a = TAU * k / 8
        tube([(0.21 * math.cos(a), 0, 0.21 * math.sin(a)), (0.31 * math.cos(a), 0, 0.31 * math.sin(a))], 0.04, mat("#ffffff", 0.3, emit=0.5), gear)
    for k in range(4):
        for side in (-1, 1):
            cyl((side * 0.76, 0, -0.45 + k * 0.3), 0.045, 0.2, mat("#ffb81f", 0.3, metal=0.5), chip, rot=(0, math.pi / 2, 0))
    box((2.4, 0.2, 1.25), (0.7, 0.42, 1.75), mat("#252f45", 0.5), bevel=0.2)
    lights = []
    for z, col, name in ((1.8, "#ff3b30", "mr"), (1.25, "#ffb81f", "ma"), (0.7, "#18c25a", "mv")):
        m = mat(col, 0.25, emit=0.1, name=name)
        sphere((2.4, -0.01, z), 0.21, m, scale=(1, 0.45, 1))
        lights.append(m)
    flows = [Flow((-1.9, 0.3, 1.9), (-0.45, -0.2, 1.4), 0.45, color="#2f8fd8", r=0.07),
             Flow((-2.25, -0.95, 0.4), (-0.4, -0.35, 0.65), 0.6, color="#ff8a4c", r=0.07),
             Flow((-1.5, 0.2, 0.9), (-0.4, -0.2, 0.95), 0.25, color="#8a6fe8", r=0.06),
             Flow((1.1, -0.2, 1.05), (2.0, -0.15, 1.25), 0.35, color="#12b89a", r=0.075)]
    health_post((1.45, -1.25, 0), 0.45)
    house((2.75, -1.15, 0), 0.45)

    def update(t):
        cloud.update(t)
        rain.update(t)
        water.update(t)
        for f in flows:
            f.update(t, 2)
        chip.location.z = 0.95 + 0.08 * math.sin(TAU * t * 2)
        chip.rotation_euler.z = 0.13 * math.sin(TAU * t)
        gear.rotation_euler.y = TAU * t * 1.0
        emit_strength(core_m, 0.8 + 1.4 * (0.5 + 0.5 * math.sin(TAU * t * 4)))
        # el semáforo recorre verde → ámbar → rojo
        active = 2 if t < 0.28 else 1 if t < 0.55 else 0
        for k, m in enumerate(lights):
            emit_strength(m, 2.6 if k == active else 0.04)

    return ((0.0, -0.1, 1.1), 7.6, 24, -6), update



# ---------------------------------------------------------------- escenas de las secciones del panel


def sun(loc, s=1.0):
    n = empty(loc)
    n.scale = (s, s, s)
    sphere((0, 0, 0), 0.45, mat("#ffb81f", 0.4, emit=1.3), n)
    rays = empty((0, 0, 0), n)
    for k in range(10):
        a = TAU * k / 10
        tube([(0.62 * math.cos(a), 0, 0.62 * math.sin(a)), (0.84 * math.cos(a), 0, 0.84 * math.sin(a))], 0.045, mat("#ffb81f", 0.4, emit=1.0), rays)
    return n, rays


def magnifier(s=1.0):
    lens = empty()
    lens.scale = (s, s, s)
    torus((0, 0, 0), 0.62, 0.075, mat("#1c3f72", 0.3, metal=0.4), lens, rot=(math.pi / 2, 0, 0))
    cyl((0, 0, 0), 0.6, 0.02, mat("#cfeaff", 0.03, alpha=0.22, emit=0.2), lens, rot=(math.pi / 2, 0, 0), bevel=0)
    tube([(0.44, 0, -0.44), (0.95, 0, -0.95)], 0.1, mat("#1c3f72", 0.4), lens)
    return lens


def make_riesgo(level):
    """Semáforo con la luz del nivel y un entorno que cambia: más zancudos y lluvia cuanto más alto el riesgo."""
    def build():
        island(5.0, 3.1, center=(0.1, 0))
        cyl((-1.55, 0.2, 0.5), 0.08, 1.0, mat("#33415c"))
        box((-1.55, 0.2, 1.72), (0.74, 0.44, 1.55), mat("#252f45", 0.5), bevel=0.18)
        lights = []
        for z, col, nm in ((2.25, "#ff3b30", "r"), (1.72, "#ffb81f", "a"), (1.19, "#18c25a", "v")):
            m = mat(col, 0.25, emit=0.1, name=f"semaforo{level}{nm}")
            sphere((-1.55, -0.03, z), 0.2, m, scale=(1, 0.45, 1))
            lights.append(m)
        k = {"alto": 0, "medio": 1, "bajo": 2}[level]
        lamp_z = (2.25, 1.72, 1.19)[k]
        ring = Pulse((-1.55, -0.06, lamp_z), 0.42, color=("#ff3b30", "#ffb81f", "#18c25a")[k], rot=(math.pi / 2, 0, 0), thick=0.022)
        house((0.35, 0.95, 0), 0.9)
        bucket((0.95, -0.55, 0), 1.0)
        tire((1.85, 0.05, 0), 0.8)
        bugs = [Mosquito(1.0 - 0.12 * i) for i in range({"alto": 4, "medio": 2, "bajo": 0}[level])]
        cloud = rain = star = None
        if level == "alto":
            cloud, rain = Cloud((0.6, 0.7, 3.0), 0.85, "#aebbd2"), Rain((0.6, 0.55), 1.0, 0.6, 2.55, 0.1, n=46)
        elif level == "medio":
            cloud, rain = Cloud((0.6, 0.7, 3.0), 0.8, "#e7eefb"), Rain((0.6, 0.55), 0.8, 0.5, 2.55, 0.1, n=46)
        else:
            star = sun((1.2, 0.5, 3.0), 1.0)
        p = palm((-2.15, -1.0, 0), 0.8)

        def update(t):
            for i, m in enumerate(lights):
                emit_strength(m, (2.3 + 1.0 * math.sin(TAU * t * 6)) if i == k else 0.04)
            ring.update(t, 3, 0.9)
            a = TAU * t
            for i, b in enumerate(bugs):
                b.update(t + i * 0.23, (0.95 + 0.55 * math.cos(a * 2 + i * 2.1), -0.55 + 0.4 * math.sin(a * 2 + i * 2.1), 1.1 + 0.25 * i + 0.12 * math.sin(a * 4 + i)), math.pi - 0.4 + math.sin(a * 2 + i) * 0.5)
            if cloud:
                cloud.update(t)
                rain.update(t, 1.0 if level == "alto" else 0.4)
            if star:
                star[1].rotation_euler.y = TAU * t / 3
                star[0].scale = (1 + 0.08 * math.sin(TAU * t * 2),) * 3
            sway(p, t)

        return ((0.1, -0.05, 1.5), 7.0, 24, -6), update
    return build


def scene_casos():
    """Camas que se van ocupando: cuántos casos podrían aparecer."""
    island(5.4, 3.0, top="#dfe9f7", side="#8ea6c9")
    health_post((0, 1.05, 0), 0.8)
    beds = []
    for i in range(5):
        n = empty((-1.95 + i * 0.98, -0.45, 0))
        n.scale = (0.72, 0.72, 0.72)
        box((0, 0, 0.32), (1.15, 0.6, 0.14), mat("#4a6fa8"), n)
        box((0.03, 0, 0.47), (1.08, 0.56, 0.2), mat("#ffffff", 0.8), n, bevel=0.09)
        box((-0.36, 0, 0.64), (0.3, 0.42, 0.14), mat("#9fd4ff", 0.8), n, bevel=0.07)
        box((-0.6, 0, 0.55), (0.1, 0.62, 0.6), mat("#4a6fa8"), n)
        for x in (-0.5, 0.5):
            for y in (-0.22, 0.22):
                cyl((x, y, 0.15), 0.04, 0.3, mat("#33415c"), n)
        pt = empty((0, 0, 0), n)
        sphere((-0.34, 0, 0.8), 0.17, mat("#d99a6c", 0.7), pt)
        box((0.15, 0, 0.66), (0.78, 0.5, 0.17), mat(["#e5362f", "#ff8a4c", "#ffb81f", "#e5362f", "#ff8a4c"][i], 0.7), pt, bevel=0.07)
        beds.append(pt)
    alert = Pulse((0, 1.05, 1.7), 0.5, rot=(math.pi / 2, 0, 0), thick=0.025)
    bell_n = bell((0, 1.05, 1.75), 0.55)

    def update(t):
        for i, pt in enumerate(beds):
            g = smooth01((t - 0.06 - i * 0.14) / 0.1) * (1 - smooth01((t - 0.9) / 0.08))
            s = max(g * (1 + 0.25 * math.sin(math.pi * min(1, max(0, (t - 0.06 - i * 0.14) / 0.1)))), 0.001)
            pt.scale = (s, s, s)
        alert.update(t, 3, 0.3 + 0.7 * smooth01((t - 0.5) / 0.3))
        bell_n.rotation_euler.y = 0.3 * math.sin(TAU * t * 10) * smooth01((t - 0.5) / 0.3)

    return ((0, 0.0, 0.85), 6.0, 27, 0), update


def scene_accion():
    """Fumigación y recojo de inservibles: se eliminan los criaderos."""
    island(5.2, 3.2, top="#cfe6b8")
    house((1.45, 0.95, 0), 1.1)
    bucket((0.55, -0.6, 0), 1.0)
    tire((1.9, -0.45, 0), 0.9)
    pn, arm = person((-1.8, -0.55, 0), 1.2, "#12a34a")
    pn.rotation_euler.z = math.pi / 2
    cyl((-0.28, 0.15, 0.85), 0.15, 0.55, mat("#ff9a1f", 0.4), pn)
    tube([(-0.2, 0.1, 1.0), (0.1, -0.35, 0.95), (0.25, -0.55, 0.85)], 0.03, mat("#33415c"), pn)
    mist = []
    mat_mist = mat("#c9f5df", 0.2, emit=0.6, alpha=0.55, name="niebla")
    for k in range(14):
        mist.append((sphere((0, 0, 0), 0.12, mat("#c9f5df", 0.2, emit=0.6, alpha=0.5, name=f"niebla{k}"), seg=12), k / 14))
    bug = Mosquito(1.0)
    ok = check((0.55, -0.7, 1.7), 0.8)
    p = palm((-2.45, 1.1, 0), 0.8)
    src, dst = Vector((-1.15, -0.62, 1.0)), Vector((0.6, -0.6, 0.55))

    def update(t):
        arm.rotation_euler.y = -0.2 + 0.1 * math.sin(TAU * t * 8)
        for o, ph in mist:
            k = (ph + t * 2) % 1.0
            pos = src.lerp(dst, k)
            pos.z += 0.12 * math.sin(math.pi * k) + 0.05 * math.sin(TAU * (k * 3 + ph))
            o.location = pos
            s = (0.35 + 1.9 * k) * min(1.0, k * 6)
            o.scale = (s, s, s)
            glow_alpha(o.data.materials[0], 0.6 * (1 - k) ** 1.2)
        gone = smooth01((t - 0.4) / 0.14) * (1 - smooth01((t - 0.9) / 0.08))
        a = TAU * t
        bug.update(t, (0.6 + 0.5 * math.cos(a * 2) + 0.6 * gone, -0.6 + 0.35 * math.sin(a * 2), 1.2 + 0.15 * math.sin(a * 4) + 1.2 * gone), math.pi - 0.4 + math.sin(a * 2) * 0.5)
        bug.n.scale = (max(1 - 0.95 * gone, 0.001),) * 3
        v = gone * smooth01((t - 0.6) / 0.1)
        ok.scale = (max(0.8 * v * (1 + 0.2 * math.sin(math.pi * v)), 0.001),) * 3
        sway(p, t)

    return ((0, -0.05, 1.05), 6.6, 24, -10), update


def scene_simulador():
    """Dos perillas (lluvia y temperatura) mueven la nube, el termómetro, el agua del balde y los zancudos."""
    island(5.8, 3.6, top="#dcefc4", side="#8fb877")
    house((-0.4, 1.0, 0), 1.0)
    bucket((0.55, -0.35, 0), 1.2)
    water = LAST_WATER[0]
    thermo = Thermo((2.1, 0.2, 0), 1.7)
    cloud = Cloud((-0.4, 0.9, 3.2), 0.9, "#c2cde0")
    rain = Rain((-0.4, 0.6), 1.0, 0.6, 2.7, 0.15, n=50)
    bugs = [Mosquito(1.0), Mosquito(0.85), Mosquito(0.75)]
    dials = []
    for x, col in ((-1.7, "#2f8fd8"), (-0.85, "#eb6834")):
        n = empty((x, -1.3, 0.12))
        cyl((0, 0, 0), 0.34, 0.2, mat("#33415c", 0.4), n)
        cyl((0, 0, 0.12), 0.27, 0.06, mat("#eef3fb", 0.4), n, bevel=0.01)
        ind = empty((0, 0, 0.16), n)
        box((0.0, 0.12, 0.0), (0.05, 0.26, 0.04), mat(col, 0.3, emit=0.5), ind, bevel=0.01)
        dials.append(ind)

    def update(t):
        rainy = 0.5 - 0.5 * math.cos(TAU * t)
        warm = 0.5 - 0.5 * math.cos(TAU * (t - 0.18))
        cloud.update(t)
        rain.update(t, rainy)
        thermo.set(0.15 + 0.8 * warm)
        water.location.z = 0.22 + 0.28 * rainy
        water.scale = (0.78 + 0.22 * rainy, 0.78 + 0.22 * rainy, 1)
        dials[0].rotation_euler.z = math.radians(120 - 240 * rainy)
        dials[1].rotation_euler.z = math.radians(120 - 240 * warm)
        a = TAU * t
        for i, b in enumerate(bugs):
            vis = smooth01((rainy * 0.6 + warm * 0.4 - 0.25 * i - 0.1) / 0.25)
            b.update(t + i * 0.3, (0.55 + 0.6 * math.cos(a * 2 + i * 2.1), -0.35 + 0.4 * math.sin(a * 2 + i * 2.1), 1.3 + 0.2 * i + 0.1 * math.sin(a * 4)), math.pi - 0.4 + math.sin(a * 2 + i) * 0.5)
            b.n.scale = (max(vis, 0.001),) * 3

    return ((0.1, -0.1, 1.35), 7.2, 26, -6), update


def scene_lluvias():
    """Lluvia fuerte: el río sube por la escala hasta el nivel de alerta."""
    island(6.6, 4.2, top="#dcefc4", side="#8fb877")
    brown = mat("#a9855e", 0.9)
    box((0, -0.35, 0.25), (6.2, 0.14, 0.5), brown, bevel=0.04)
    box((0, -1.55, 0.25), (6.2, 0.14, 0.5), brown, bevel=0.04)
    river = box((0, -0.95, -0.4), (6.1, 1.06, 1.0), mat("#2f8fd8", 0.15, name="rio"), bevel=0.02)
    house((-1.9, 1.05, 0), 0.95)
    house((0.4, 1.15, 0), 0.85, "#bfe0ff", "#1c5cab")
    for x in (-1.2, -0.95, -0.7):
        sphere((x, 0.2, 0.1), 0.17, mat("#e9dcc0", 0.95), scale=(1.5, 0.8, 0.7))
    # escala de nivel: verde, ámbar y rojo
    post = empty((2.55, -0.3, 0))
    for z0, z1, col in ((0.0, 0.3, "#18c25a"), (0.3, 0.55, "#ffb81f"), (0.55, 0.95, "#e5362f")):
        box((0, 0, (z0 + z1) / 2 + 0.03), (0.22, 0.1, z1 - z0), mat(col, 0.5, emit=0.2), post, bevel=0.02)
    mark = sphere((0.2, -0.08, 0.2), 0.1, mat("#ffffff", 0.3, emit=1.0), post)
    lamp_m = mat("#18c25a", 0.2, emit=1.0, name="lampara_rio")
    cyl((2.55, 0.15, 1.3), 0.12, 0.28, lamp_m)
    cyl((2.55, 0.15, 0.65), 0.04, 1.3, mat("#33415c"))
    alert = Pulse((2.55, 0.15, 1.3), 0.5, color="#ff3b30", n=2, rot=(math.pi / 2, 0, 0), thick=0.02)
    cloud = Cloud((-0.2, 0.3, 3.3), 1.15, "#8f9db8")
    rain = Rain((-0.2, -0.5), 2.2, 1.2, 2.9, 0.5, n=60)
    p = palm((-3.0, -1.7, 0), 0.8)
    low, mid, high = hexc("#18c25a"), hexc("#ffb81f"), hexc("#e5362f")

    def update(t):
        lvl = 0.2 + 0.58 * smooth01((t - 0.08) / 0.5) * (1 - smooth01((t - 0.82) / 0.16))
        river.scale.z = lvl + 0.4
        river.location.z = -0.4 + (lvl + 0.4) / 2
        mark.location.z = lvl + 0.03
        cloud.update(t)
        rain.update(t, 1.0)
        c = low if lvl < 0.3 else mid if lvl < 0.55 else high
        b = lamp_m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = c
        b.inputs["Emission Color"].default_value = c
        emit_strength(lamp_m, 1.0 + 1.5 * (0.5 + 0.5 * math.sin(TAU * t * 8)) * (1 if lvl >= 0.55 else 0.2))
        alert.update(t, 4, 1.0 if lvl >= 0.55 else 0.0)
        sway(p, t)

    return ((0.0, -0.1, 1.05), 7.2, 26, 0), update


def scene_establecimientos():
    """Postas con barras de casos: la lupa señala dónde se concentra la atención."""
    island(6.4, 4.0, top="#dcefc4", side="#8fb877")
    tube([(-2.7, -1.3, 0.03), (-1.2, -0.2, 0.03), (0.4, 0.2, 0.03), (2.6, -0.6, 0.03)], 0.07, mat("#f6efdb", 0.9))
    spots = [(-2.3, 0.7, 0.55), (-1.1, -1.0, 0.95), (0.1, 0.9, 0.4), (1.2, -0.9, 1.75), (2.3, 0.6, 0.75), (-0.2, -1.35, 0.5)]
    bars = []
    for i, (x, y, h) in enumerate(spots):
        health_post((x, y, 0), 0.4)
        hot = i == 3
        o = box((x + 0.55, y - 0.1, h / 2), (0.26, 0.26, h), mat("#e5362f" if hot else "#2a78d6", 0.4, emit=0.15, name=f"barra{i}{hot}"), bevel=0.05)
        bars.append((o, h))
    hot_x, hot_y = spots[3][0] + 0.55, spots[3][1] - 0.1
    alert = Pulse((spots[3][0], spots[3][1], 0.06), 0.8)
    lens = magnifier(0.95)
    tour = [Vector((-1.6, 0.2, 1.1)), Vector((-0.2, -0.3, 1.1)), Vector((hot_x - 0.2, hot_y + 0.1, 2.0))]

    def update(t):
        for i, (o, h) in enumerate(bars):
            g = smooth01((t - 0.05 - i * 0.07) / 0.2) * (1 - smooth01((t - 0.92) / 0.07))
            s = max(g, 0.001)
            o.scale.z = s
            o.location.z = h * s / 2
        if t < 0.3:
            pos = tour[0].lerp(tour[1], smooth01(t / 0.3))
        elif t < 0.55:
            pos = tour[1].lerp(tour[2], smooth01((t - 0.3) / 0.25))
        elif t < 0.85:
            pos = tour[2]
        else:
            pos = tour[2].lerp(tour[0], smooth01((t - 0.85) / 0.15))
        lens.location = pos + Vector((0, 0, 0.05 * math.sin(TAU * t * 4)))
        found = smooth01((t - 0.5) / 0.1) * (1 - smooth01((t - 0.86) / 0.1))
        alert.update(t, 4, 0.2 + 0.8 * found)

    return ((0.0, -0.1, 0.9), 7.0, 32, 0), update


def scene_analisis():
    """Serie semanal que crece, umbral de brote y barras de pronóstico que se abren."""
    island(6.6, 2.9, top="#dbe6f7", side="#8ea6c9", center=(0, 0.45))
    box((0, 1.15, 1.6), (5.6, 0.14, 2.9), mat("#ffffff", 0.6), bevel=0.08)
    box((0, 1.06, 0.38), (5.2, 0.05, 0.05), mat("#c4d3e8"), bevel=0.01)
    box((-2.62, 1.06, 1.4), (0.05, 0.05, 2.1), mat("#c4d3e8"), bevel=0.01)
    base = 0.4
    thr = box((0, 0.98, base + 0.9), (5.0, 0.04, 0.045), mat("#e5362f", 0.4, emit=0.5), bevel=0.01)
    n_obs, n_fc = 12, 4
    bars = []
    for i in range(n_obs + n_fc):
        x = -2.3 + i * 0.31
        h = 0.12 + 1.75 * math.exp(-((i - 8.5) ** 2) / 9.0) + 0.05 * math.sin(i * 2.1)
        fc = i >= n_obs
        hot = h > 0.9 and not fc
        m = mat("#7fb6ee" if fc else ("#eb6834" if hot else "#2a78d6"), 0.4, emit=0.1, alpha=0.7 if fc else 1.0, name=f"serie{i}")
        o = box((x, 0.9, base + h / 2), (0.22, 0.22, h), m, bevel=0.04)
        cap = None
        if fc:
            cap = tube([(x, 0.78, base + h * 0.6), (x, 0.78, base + h * 1.4)], 0.025, mat("#1c3f72"))
        bars.append((o, h, fc, cap))
    lens = magnifier(0.9)
    alert = Pulse((-2.3 + (n_obs + 1.5) * 0.31, 0.7, base + 0.2), 0.55, color="#2a78d6", n=2, rot=(math.pi / 2, 0, 0), thick=0.02)

    def update(t):
        for i, (o, h, fc, cap) in enumerate(bars):
            start = 0.04 + i * 0.04 if not fc else 0.55 + (i - n_obs) * 0.05
            g = smooth01((t - start) / 0.14) * (1 - smooth01((t - 0.92) / 0.07))
            s = max(g, 0.001)
            o.scale.z = s
            o.location.z = base + h * s / 2
            if cap:
                cap.scale = (1, 1, 1) if g > 0.9 else (0.0001, 0.0001, 0.0001)
        x0 = -2.3 + (min(t, 0.62) / 0.62) * (n_obs - 1) * 0.31
        if t > 0.62:
            x0 = -2.3 + (n_obs - 1) * 0.31 + smooth01((t - 0.62) / 0.15) * 1.4
        if t > 0.88:
            x0 = -2.3 + (n_obs + 0.5) * 0.31 - smooth01((t - 0.88) / 0.12) * 4.0
        lens.location = (x0, 0.45, 2.45 + 0.05 * math.sin(TAU * t * 4))
        alert.update(t, 3, smooth01((t - 0.7) / 0.1) * (1 - smooth01((t - 0.9) / 0.08)))

    return ((0.0, 0.3, 1.45), 6.8, 18, 0), update


# ---------------------------------------------------------------- escenas de la página del ciudadano


class Puffs:
    """Partículas que suben, caen o se dispersan y se desvanecen (vapor, burbujas, nieve, gotas)."""

    def __init__(self, tag, n, color, r, emit=0.5, seed=1):
        rnd = random.Random(seed)
        self.items = []
        for i in range(n):
            m = mat(color, 0.3, emit=emit, alpha=0.6, name=f"puff{tag}{i}")
            self.items.append((sphere((0, 0, 0), r, m, seg=12), m, i / n, rnd.uniform(-1, 1), rnd.uniform(-1, 1)))

    def update(self, t, origin, rise, spread=0.4, cycles=2, grow=1.8, alpha=0.6):
        for o, m, ph, rx, ry in self.items:
            k = (t * cycles + ph) % 1.0
            o.location = (origin[0] + rx * spread * k, origin[1] + ry * spread * k, origin[2] + rise * k)
            s = (0.4 + grow * k) * min(1.0, k * 8)
            o.scale = (max(s, 0.001),) * 3
            glow_alpha(m, alpha * (1 - k) ** 1.3)


def scene_eda():
    """Agua hervida, agua segura y manos limpias."""
    island(5.4, 3.0, center=(0.1, 0))
    box((-1.7, 0.3, 0.3), (1.25, 0.95, 0.6), mat("#6b7280", 0.5), bevel=0.08)
    cyl((-1.7, 0.3, 0.88), 0.42, 0.55, mat("#c9d1dc", 0.3, metal=0.4), bevel=0.04)
    cyl((-1.7, 0.3, 1.16), 0.36, 0.02, mat("#59c3ff", 0.05, emit=0.4), bevel=0)
    for dx in (-0.48, 0.48):
        box((-1.7 + dx, 0.3, 0.95), (0.16, 0.1, 0.08), mat("#33415c"), bevel=0.02)
    flames = []
    for k in range(5):
        a = TAU * k / 5
        fm = mat("#ff8a1f", 0.3, emit=3.0, name=f"llama{k}")
        flames.append((cyl((-1.7 + 0.3 * math.cos(a), 0.3 + 0.3 * math.sin(a), 0.66), 0.08, 0.2, fm, r2=0.01, seg=12, bevel=0), k))
    steam = Puffs("vapor", 8, "#ffffff", 0.14, emit=0.4, seed=2)
    bubbles = Puffs("burbuja", 5, "#d7f2ff", 0.06, emit=0.5, seed=5)
    cyl((0.35, -0.35, 0.55), 0.27, 0.95, mat("#bfe6ff", 0.05, alpha=0.4, name="jarra"), bevel=0.04)
    jug = cyl((0.35, -0.35, 0.38), 0.24, 0.55, mat("#59c3ff", 0.05, emit=0.3, alpha=0.8, name="aguajarra"), bevel=0.02)
    torus((0.35, -0.35, 1.02), 0.27, 0.03, mat("#d9ecff", 0.2))
    basin = cyl((1.75, 0.05, 0.28), 0.55, 0.55, mat("#e3eefc", 0.3), r2=0.68, bevel=0.03)
    cyl((1.75, 0.05, 0.56), 0.6, 0.02, mat("#59c3ff", 0.05, emit=0.3), bevel=0)
    box((1.2, -0.55, 0.06), (0.32, 0.2, 0.12), mat("#ff9ec5", 0.5), bevel=0.05)
    soap = Puffs("jabon", 9, "#ffffff", 0.1, emit=0.5, seed=7)
    ok = check((0.35, -0.4, 1.75), 0.8)

    def update(t):
        for o, k in flames:
            s = 0.8 + 0.5 * math.sin(TAU * (t * 6 + k * 0.37))
            o.scale = (1, 1, max(s, 0.2))
        steam.update(t, (-1.7, 0.3, 1.2), 1.2, 0.5, cycles=2, grow=1.6, alpha=0.55)
        bubbles.update(t, (-1.7, 0.3, 1.18), 0.35, 0.5, cycles=4, grow=0.4, alpha=0.8)
        soap.update(t, (1.75, 0.05, 0.62), 1.0, 0.7, cycles=2, grow=1.2, alpha=0.7)
        fill = smooth01((t - 0.3) / 0.25) * (1 - smooth01((t - 0.9) / 0.08))
        jug.scale.z = 0.2 + 0.8 * fill
        jug.location.z = 0.2 + 0.18 * fill
        v = smooth01((t - 0.55) / 0.1) * (1 - smooth01((t - 0.9) / 0.08))
        ok.scale = (max(0.8 * v * (1 + 0.25 * math.sin(math.pi * v)), 0.001),) * 3

    return ((0.1, 0.0, 0.95), 6.6, 26, -4), update


def scene_lepto():
    """Charcos y roedores: evita pisar agua estancada y usa botas."""
    island(5.2, 3.0, top="#cfe6b8")
    cyl((0.2, 0.1, 0.02), 1.05, 0.04, mat("#7aa9c4", 0.1, alpha=0.95, name="charco"), bevel=0)
    ripple = Ripple((0.2, 0.1, 0.05), 0.5)
    rat = empty()
    gray = mat("#8d8f98", 0.7)
    sphere((0, 0, 0.2), 0.2, gray, rat, scale=(1.7, 0.85, 0.85))
    sphere((-0.34, 0, 0.23), 0.14, gray, rat, scale=(1.2, 0.9, 0.9))
    sphere((-0.47, 0, 0.22), 0.045, mat("#ff9ec5", 0.4), rat)
    for y in (-0.1, 0.1):
        sphere((-0.3, y, 0.36), 0.07, mat("#f0b4c6", 0.6), rat, scale=(0.6, 0.35, 1.0))
        sphere((-0.4, y * 0.6, 0.27), 0.025, mat("#101218", 0.3), rat)
    tube([(0.3, 0, 0.18), (0.5, 0.1, 0.12), (0.7, -0.05, 0.1)], 0.025, mat("#ff9ec5", 0.5), rat)
    for x in (-0.15, 0.2):
        for y in (-0.12, 0.12):
            sphere((x, y, 0.04), 0.05, gray, rat)
    boots = []
    for x in (1.95, 2.25):
        n = empty((x, -0.8, 0))
        red = mat("#e5362f", 0.45)
        cyl((0, 0, 0.35), 0.14, 0.7, red, n)
        box((-0.08, 0, 0.08), (0.34, 0.2, 0.16), red, n, bevel=0.06)
        boots.append(n)
    sign_m = mat("#ff3b30", 0.3, emit=1.5, name="prohibido")
    ring = torus((0.2, 0.1, 1.55), 0.5, 0.06, sign_m, rot=(math.pi / 2, 0, 0))
    bar = box((0.2, 0.09, 1.55), (0.95, 0.1, 0.11), sign_m, rot=(0, 0.8, 0), bevel=0.02)
    ok = check((2.1, -0.8, 1.5), 0.8)
    p = palm((-2.0, 0.9, 0), 0.8)

    def update(t):
        a = TAU * t
        rat.location = (0.2 + 1.35 * math.cos(a), 0.1 + 0.85 * math.sin(a) * 1.1, 0.0)
        rat.rotation_euler.z = a + math.pi
        rat.scale = (1.1,) * 3
        ripple.update(t, 3)
        pulse_k = 0.5 + 0.5 * math.sin(TAU * t * 4)
        emit_strength(sign_m, 0.8 + 1.8 * pulse_k)
        ring.scale = bar.scale = (1 + 0.04 * pulse_k,) * 3
        v = smooth01((t - 0.5) / 0.1) * (1 - smooth01((t - 0.9) / 0.08))
        ok.scale = (max(0.8 * v * (1 + 0.25 * math.sin(math.pi * v)), 0.001),) * 3
        for i, b in enumerate(boots):
            b.location.z = 0.12 * max(0, math.sin(TAU * (t * 2 + i * 0.5))) * v
        sway(p, t)

    return ((0.1, 0.0, 0.95), 6.2, 26, -4), update


def scene_dengue_casa():
    """Tapa los baldes, voltea los inservibles: el zancudo se va."""
    island(5.2, 3.2, top="#cfe6b8")
    house((1.7, 1.0, 0), 1.1)
    bucket((0.3, -0.35, 0), 1.25)
    lid = empty((0.3, -0.35, 1.7))
    cyl((0, 0, 0), 0.5, 0.09, mat("#ff8a4c", 0.4), lid)
    sphere((0, 0, 0.1), 0.1, mat("#ff8a4c", 0.4), lid)
    tire_n = tire((1.85, -0.7, 0), 1.0)
    pn, arm = person((-1.1, -0.45, 0), 1.2, "#1c5cab")
    bug = Mosquito(1.0)
    ok = check((0.3, -0.5, 1.9), 0.85)
    p = palm((-2.3, 1.0, 0), 0.85)

    def update(t):
        down = smooth01((t - 0.15) / 0.2) * (1 - smooth01((t - 0.85) / 0.12))
        lid.location.z = 1.9 - 1.1 * down
        lid.rotation_euler.y = -0.35 * (1 - down)
        arm.rotation_euler.y = -0.3 * (1 - down) + 0.1 * down
        flip = smooth01((t - 0.4) / 0.2) * (1 - smooth01((t - 0.85) / 0.12))
        tire_n.rotation_euler.x = math.pi * flip
        tire_n.location.z = 0.26 * math.sin(math.pi * min(1, max(0, (t - 0.4) / 0.2)))
        a = TAU * t
        bug.update(t, (0.4 + 0.4 * math.cos(a * 2) + 2.2 * down, -0.3 + 0.3 * math.sin(a * 2), 1.5 + 0.15 * math.sin(a * 4) + 1.4 * down), math.pi - 0.4 + math.sin(a * 2) * 0.5)
        bug.n.scale = (max(1 - 0.95 * down, 0.001),) * 3
        v = smooth01((t - 0.5) / 0.1) * (1 - smooth01((t - 0.88) / 0.08))
        ok.scale = (max(0.85 * v * (1 + 0.25 * math.sin(math.pi * v)), 0.001),) * 3
        sway(p, t)

    return ((0.1, -0.05, 1.05), 6.4, 24, -8), update


def scene_ira():
    """Frío y tos: abrigarse, ventilar y usar mascarilla."""
    island(5.0, 3.0, top="#e3ecf7", side="#9db3d1")
    cloud = Cloud((-0.6, 0.7, 2.85), 0.8, "#b9c7de")
    snow = Puffs("nieve", 22, "#ffffff", 0.07, emit=0.6, seed=9)
    pn, arm = person((0, -0.2, 0), 1.35, "#7a5cd6")
    torus((0, 0, 0.98), 0.17, 0.065, mat("#eb6834", 0.7), pn)
    box((0, -0.17, 1.07), (0.3, 0.08, 0.16), mat("#ffffff", 0.5), pn, bevel=0.035)
    for x in (-0.16, 0.16):
        tube([(x, -0.16, 1.07), (x * 1.15, -0.05, 1.12), (x * 1.0, 0.02, 1.15)], 0.012, mat("#ffffff", 0.5), pn)
    thermo = Thermo((1.9, 0.2, 0), 1.6)
    wind = []
    for k in range(3):
        wm = mat("#ffffff", 0.3, emit=0.8, alpha=0.6, name=f"viento{k}")
        o = tube([(0, 0, 0), (0.35, 0.0, 0.1), (0.7, 0.0, -0.05), (1.05, 0, 0.08)], 0.03, wm)
        wind.append((o, wm, k / 3, 0.5 + 0.45 * k))
    breath = Puffs("aliento", 4, "#ffffff", 0.09, emit=0.5, seed=4)
    ok = check((-1.5, -0.2, 1.4), 0.7)

    def update(t):
        cloud.update(t)
        snow.update(t, (-0.6, 0.6, 2.55), -2.4, 1.7, cycles=2, grow=0.5, alpha=0.9)
        thermo.set(0.22 + 0.05 * math.sin(TAU * t * 2))
        for o, wm, ph, z in wind:
            k = (t * 2 + ph) % 1.0
            o.location = (-2.4 + 1.2 * k, -1.0, z)
            glow_alpha(wm, 0.7 * math.sin(math.pi * k))
        breath.update(t, (0.0, -0.45, 1.55), 0.25, 0.2, cycles=2, grow=1.2, alpha=0.6)
        arm.rotation_euler.y = -0.1 + 0.08 * math.sin(TAU * t * 2)
        v = smooth01((t - 0.5) / 0.1) * (1 - smooth01((t - 0.9) / 0.08))
        ok.scale = (max(0.7 * v * (1 + 0.25 * math.sin(math.pi * v)), 0.001),) * 3

    return ((0.1, 0.0, 1.3), 6.8, 22, 0), update


def scene_calor():
    """Sol fuerte: sombra, sombrero y agua."""
    island(5.2, 3.0, top="#f2dfae", side="#d3a566")
    star = sun((-1.3, 0.7, 3.0), 1.2)
    heat = []
    for k in range(5):
        m = mat("#ff8a4c", 0.3, emit=1.0, alpha=0.7, name=f"ondacalor{k}")
        heat.append((tube([(0.09 * math.sin(i * 1.1), 0, i * 0.09) for i in range(8)], 0.032, m), m, -2.3 + 0.55 * k, 0.9 - 0.4 * (k % 2), k / 5))
    pn, arm = person((0.2, -0.3, 0), 1.35, "#12a34a")
    cyl((0, 0, 1.33), 0.4, 0.035, mat("#e6b95a", 0.7), pn)
    cyl((0, 0, 1.43), 0.2, 0.2, mat("#e6b95a", 0.7), pn)
    bottle = empty((0.5, -0.25, 0.85), pn)
    cyl((0, 0, 0), 0.07, 0.26, mat("#59c3ff", 0.1, alpha=0.8, name="botella"), bottle)
    cyl((0, 0, 0.16), 0.035, 0.06, mat("#1c5cab"), bottle)
    thermo = Thermo((2.0, 0.3, 0), 1.7)
    drops = Puffs("sudor", 5, "#59c3ff", 0.05, emit=0.6, seed=3)
    p = palm((1.2, 1.0, 0), 1.0)
    ok = check((-0.9, -0.3, 1.5), 0.7)

    def update(t):
        star[1].rotation_euler.y = TAU * t / 3
        star[0].scale = (1.05 + 0.1 * math.sin(TAU * t * 2),) * 3
        for o, m, x, y, ph in heat:
            k = (t * 3 + ph) % 1.0
            o.location = (x, y, 0.2 + k * 1.3)
            glow_alpha(m, 0.85 * math.sin(math.pi * k))
        thermo.set(0.9 + 0.05 * math.sin(TAU * t * 4))
        drink = pulse(t, 0.6, 0.18)
        bottle.rotation_euler.y = -1.0 * drink
        arm.rotation_euler.y = -0.1 - 0.5 * drink
        drops.update(t, (0.15, -0.5, 1.3), -0.8, 0.2, cycles=3, grow=0.0, alpha=0.9)
        v = smooth01((t - 0.55) / 0.1) * (1 - smooth01((t - 0.9) / 0.08))
        ok.scale = (max(0.7 * v * (1 + 0.25 * math.sin(math.pi * v)), 0.001),) * 3
        sway(p, t)

    return ((0.0, 0.0, 1.45), 7.0, 24, -4), update


def scene_alertas():
    """El aviso viaja de la nube al celular: suena la campana."""
    island(5.0, 2.9, top="#dfe9f7", side="#8ea6c9")
    dark = mat("#1f2a44", 0.4)
    box((0.3, 0.1, 1.05), (1.0, 0.14, 1.85), dark, bevel=0.17)
    screen_m = mat("#2a78d6", 0.3, emit=0.7, name="pantalla")
    box((0.3, -0.07, 1.05), (0.86, 0.03, 1.62), screen_m, bevel=0.06)
    bl = bell((0.3, -0.2, 1.4), 0.5)
    ring = Pulse((0.3, -0.25, 1.4), 0.55, rot=(math.pi / 2, 0, 0), thick=0.025)
    cards = []
    for k, z in enumerate((0.8, 0.52)):
        n = empty((0.3, -0.12, z))
        box((0, 0, 0), (0.7, 0.04, 0.2), mat("#ffffff", 0.5), n, bevel=0.03)
        box((-0.28, -0.03, 0), (0.06, 0.03, 0.14), mat("#e5362f", 0.4, emit=0.5), n, bevel=0.01)
        cards.append(n)
    cloud = Cloud((-1.7, 0.6, 2.3), 0.6, "#c9d4e8")
    rain = Rain((-1.7, 0.5), 0.5, 0.3, 1.95, 0.9, n=16)
    house((-1.6, -0.3, 0), 0.75)
    flow = Flow((-1.5, 0.2, 2.0), (-0.3, -0.25, 1.5), 0.5, n=7)
    bl_base = bl.location.copy()

    def update(t):
        cloud.update(t)
        rain.update(t, 1.0)
        flow.update(t, 2)
        loud = pulse(t, 0.65, 0.3)
        ring.update(t, 4, 0.3 + 0.7 * loud)
        bl.rotation_euler.y = (0.1 + 0.3 * loud) * math.sin(TAU * t * 12)
        bl.location = bl_base + Vector((0, 0, 0.04 * math.sin(TAU * t * 2)))
        for k, c in enumerate(cards):
            g = smooth01((t - 0.55 - k * 0.12) / 0.1) * (1 - smooth01((t - 0.92) / 0.06))
            c.scale = (max(g, 0.001),) * 3
        emit_strength(screen_m, 0.5 + 0.4 * loud)

    return ((-0.1, 0.0, 1.1), 5.9, 18, 0), update


def scene_comunidad():
    """Un vecino avisa desde su celular y el puesto de salud recibe el reporte."""
    island(5.6, 3.2, top="#cfe6b8")
    house((-2.0, 0.9, 0), 1.0)
    bucket((-1.25, -0.4, 0), 1.1)
    bugs = [Mosquito(0.8), Mosquito(0.65)]
    pn, arm = person((-0.2, -0.7, 0), 1.25, "#eb6834")
    phone = empty((0.45, -0.3, 0.95), pn)
    box((0, 0, 0), (0.2, 0.05, 0.34), mat("#1f2a44", 0.4), phone, bevel=0.03)
    box((0, -0.03, 0), (0.16, 0.02, 0.28), mat("#2a78d6", 0.3, emit=0.8, name="pantalla2"), phone, bevel=0.02)
    post = health_post((2.1, 0.6, 0), 0.95)
    bl = bell((2.1, 0.4, 2.3), 0.5)
    ring = Pulse((2.1, 0.4, 2.25), 0.55, rot=(math.pi / 2, 0, 0), thick=0.025)
    ok = check((2.1, 0.0, 1.85), 0.7)
    flow = Flow((0.2, -0.9, 1.35), (2.0, 0.2, 1.8), 0.8, n=8)
    p = palm((-2.6, -1.0, 0), 0.8)

    def update(t):
        a = TAU * t
        for i, b in enumerate(bugs):
            b.update(t + i * 0.4, (-1.25 + 0.5 * math.cos(a * 2 + i * 2.3), -0.4 + 0.35 * math.sin(a * 2 + i * 2.3), 1.2 + 0.2 * i + 0.1 * math.sin(a * 4)), math.pi - 0.4 + math.sin(a * 2 + i) * 0.5)
        send = pulse(t, 0.4, 0.25)
        arm.rotation_euler.y = -0.35 * send
        phone.rotation_euler.x = -0.3 * send
        flow.update(t, 2)
        got = smooth01((t - 0.62) / 0.1) * (1 - smooth01((t - 0.92) / 0.06))
        ok.scale = (max(0.7 * got * (1 + 0.25 * math.sin(math.pi * got)), 0.001),) * 3
        ring.update(t, 4, 0.2 + 0.8 * got)
        bl.rotation_euler.y = 0.3 * math.sin(TAU * t * 12) * got
        sway(p, t)

    return ((0.1, 0.0, 1.05), 6.6, 24, -6), update


def scene_asistente():
    """Un asistente que responde preguntas de prevención."""
    island(4.8, 3.0, top="#e8e3fa", side="#a79bd8")
    white, dark = mat("#eef3fb", 0.35), mat("#1f2a44", 0.4)
    robot = empty((-1.1, 0, 0))
    box((0, 0, 0.55), (0.85, 0.6, 0.85), white, robot, bevel=0.2)
    head = empty((0, 0, 1.3), robot)
    box((0, 0, 0), (1.0, 0.75, 0.68), white, head, bevel=0.24)
    box((0, -0.385, 0.0), (0.76, 0.04, 0.4), dark, head, bevel=0.06)
    eye_m = mat("#46d7ff", 0.2, emit=2.5, name="ojos")
    eyes = [sphere((x, -0.42, 0.04), 0.09, eye_m, head) for x in (-0.18, 0.18)]
    tube([(0, 0, 0.34), (0, 0, 0.5)], 0.03, white, head)
    ant_m = mat("#ffb81f", 0.2, emit=1.5, name="antena")
    sphere((0, 0, 0.56), 0.07, ant_m, head)
    for x in (-0.5, 0.5):
        box((x, 0, 0.55), (0.14, 0.18, 0.55), white, robot, bevel=0.06)
    bubbles = []
    spec = ((0.55, 0.0, 0.62, "#2a78d6", 0.95), (1.25, 0.05, 1.35, "#ffffff", 1.15), (0.6, 0.0, 2.05, "#2a78d6", 0.8))
    for k, (x, y, z, col, w) in enumerate(spec):
        n = empty((x + 0.9, -0.1, z))
        box((0, 0, 0), (w, 0.08, 0.5), mat(col, 0.4), n, bevel=0.14)
        for j, ln in enumerate((0.7, 0.45)):
            box((-(w * 0.5 - 0.15 - ln * w * 0.35), -0.06, 0.08 - 0.16 * j), (ln * w * 0.7, 0.03, 0.06), mat("#ffffff" if col != "#ffffff" else "#a8b8d8", 0.4), n, bevel=0.015)
        bubbles.append(n)
    sparkle = sphere((0.1, -0.3, 2.3), 0.07, mat("#ffb81f", 0.2, emit=2.0), scale=(1, 1, 1))

    def update(t):
        robot.location.z = 0.04 * math.sin(TAU * t * 2)
        head.rotation_euler.z = 0.12 * math.sin(TAU * t * 2)
        blink = 1.0 if (t * 6) % 1.0 > 0.12 else 0.15
        for e in eyes:
            e.scale = (1, 1, blink)
        emit_strength(ant_m, 0.5 + 2.0 * (0.5 + 0.5 * math.sin(TAU * t * 6)))
        for k, n in enumerate(bubbles):
            g = smooth01((t - 0.08 - k * 0.22) / 0.1) * (1 - smooth01((t - 0.92) / 0.06))
            s = max(g * (1 + 0.15 * math.sin(math.pi * min(1, max(0, (t - 0.08 - k * 0.22) / 0.1)))), 0.001)
            n.scale = (s, s, s)
        sparkle.scale = (max(0.3 + 0.7 * pulse(t, 0.5, 0.2), 0.001),) * 3

    return ((0.3, 0.0, 1.15), 5.9, 14, 0), update


# ---------------------------------------------------------------- escenas de la página de alimentos y suministros


def make_truck(s=1.3):
    truck = empty()
    white, blue = mat("#ffffff", 0.45), mat("#1c5cab", 0.4)
    box((-0.12, 0, 0.42), (0.68, 0.46, 0.46), white, truck, bevel=0.08)
    box((0.37, 0, 0.34), (0.32, 0.44, 0.32), blue, truck, bevel=0.09)
    box((0.47, 0, 0.43), (0.14, 0.38, 0.12), mat("#9fd4ff", 0.08, emit=0.4), truck)
    box((-0.12, -0.24, 0.44), (0.26, 0.02, 0.08), mat("#e5362f", 0.3, emit=0.5), truck, bevel=0.008)
    box((-0.12, -0.245, 0.44), (0.08, 0.02, 0.26), mat("#e5362f", 0.3, emit=0.5), truck, bevel=0.008)
    siren = mat("#ff9f1a", 0.2, emit=2, name="sirena")
    sphere((0.1, 0, 0.7), 0.08, siren, truck)
    for x in (-0.3, 0.34):
        for y in (-0.24, 0.24):
            cyl((x, y, 0.16), 0.14, 0.1, mat("#232a36", 0.8), truck, rot=(math.pi / 2, 0, 0))
    truck.scale = (s, s, s)
    return truck, siren


def warning_sign(loc, s=1.0):
    n = empty(loc)
    n.scale = (s, s, s)
    red = mat("#ff3b30", 0.3, emit=1.4, name="aviso")
    prism((0, 0, 0), [(-0.42, 0), (0.42, 0), (0, 0.75)], 0.08, red, n, bevel=0.03)
    box((0, -0.06, 0.34), (0.07, 0.03, 0.26), mat("#ffffff", 0.4), n, bevel=0.01)
    sphere((0, -0.06, 0.12), 0.04, mat("#ffffff", 0.4), n)
    return n, red


def down_arrow(loc, s=1.0):
    n = empty(loc)
    n.scale = (s, s, s)
    red = mat("#e5362f", 0.35, emit=1.0, name="flecha")
    box((0, 0, 0.35), (0.22, 0.12, 0.7), red, n, bevel=0.04)
    cyl((0, 0, -0.1), 0.01, 0.3, red, n, r2=0.3, seg=24, bevel=0)
    return n


def question_mark(loc, s=1.0):
    n = empty(loc)
    n.scale = (s, s, s)
    m = mat("#6b5bd6", 0.35, emit=0.6, name="interrogacion")
    pts = [(-0.22, 0, 0.62), (-0.2, 0, 0.78), (-0.08, 0, 0.9), (0.1, 0, 0.92), (0.22, 0, 0.8), (0.22, 0, 0.66), (0.1, 0, 0.52), (0, 0, 0.38), (0, 0, 0.28)]
    tube(pts, 0.07, m, n)
    sphere((0, 0, 0.08), 0.08, m, n)
    return n


def scene_agua_red():
    """Agua por red y personas que dependen de bidones."""
    island(6.0, 3.0, center=(0, 0))
    tank = empty((-2.1, 0.5, 0))
    for x in (-0.3, 0.3):
        for y in (-0.3, 0.3):
            cyl((x, y, 0.85), 0.04, 1.7, mat("#8892a6"), tank)
    cyl((0, 0, 1.95), 0.55, 0.75, mat("#c9d8ee", 0.3), tank, bevel=0.05)
    cyl((0, 0, 2.2), 0.57, 0.1, mat("#2f7fd0", 0.4), tank)
    tube([(-2.1, 0.5, 0.0), (-2.1, 0.5, 0.2), (-0.35, 0.5, 0.2)], 0.07, mat("#7da2d6", 0.4))
    flow = Flow((-1.9, 0.5, 0.3), (-0.4, 0.5, 0.3), 0.0, n=8, color="#59c3ff", r=0.07)
    house((0.1, 0.9, 0), 0.9, "#ffd9a0", "#d9573b")
    house((2.0, 0.9, 0), 0.9, "#bfe0ff", "#1c5cab")
    nored, red = warning_sign((2.0, 0.1, 1.75), 0.7)
    cyl((0.95, -0.05, 0.02), 0.45, 0.04, mat("#8d7b59", 0.2, alpha=0.9, name="charcosucio"), bevel=0)
    pn, arm = person((1.4, -0.7, 0), 1.1, "#7a5cd6")
    jug = empty((0.45, -0.1, 0.5), pn)
    cyl((0, 0, 0), 0.13, 0.4, mat("#2f8fd8", 0.2, alpha=0.9, name="bidon"), jug, bevel=0.03)
    cyl((0, 0, 0.24), 0.05, 0.08, mat("#1c5cab"), jug)
    ripple = Ripple((0.95, -0.05, 0.06), 0.4, color="#c9b48a")

    def update(t):
        flow.update(t, 3)
        pulse_k = 0.5 + 0.5 * math.sin(TAU * t * 4)
        nored.scale = (0.7 + 0.08 * pulse_k,) * 3
        emit_strength(red, 0.8 + 1.4 * pulse_k)
        k = 0.5 - 0.5 * math.cos(TAU * t * 2)
        pn.location = (2.3 - 1.4 * k, -0.7, 0.04 * abs(math.sin(TAU * t * 8)))
        pn.rotation_euler.z = 0.3 * math.sin(TAU * t * 8)
        arm.rotation_euler.y = -0.2 + 0.15 * math.sin(TAU * t * 8)
        ripple.update(t, 3)

    return ((0.0, 0.0, 1.3), 7.6, 24, -6), update


def scene_suministros():
    """Un camión lleva pruebas rápidas y camas al puesto de salud."""
    island(6.6, 3.2, top="#dfe9f7", side="#8ea6c9")
    box((0, -1.1, 0.02), (6.4, 0.9, 0.04), mat("#4a5568", 0.9), bevel=0.01)
    for x in range(-3, 4):
        box((x * 0.9, -1.1, 0.05), (0.4, 0.07, 0.02), mat("#f6efdb", 0.8), bevel=0.005)
    health_post((1.6, 0.8, 0), 1.0)
    truck, siren = make_truck(1.35)
    truck.location = (-4.0, -1.1, 0.0)
    items = []
    spec = ((0.4, -0.45, "kit", "#ffffff"), (1.1, -0.45, "bed", "#ffffff"), (1.9, -0.45, "kit", "#ffffff"), (2.5, -0.45, "bed", "#ffffff"))
    for i, (x, y, kind, col) in enumerate(spec):
        n = empty((x, y, 0))
        if kind == "kit":
            box((0, 0, 0.22), (0.55, 0.36, 0.42), mat("#ffffff", 0.5), n, bevel=0.07)
            box((0, -0.19, 0.22), (0.2, 0.03, 0.07), mat("#e5362f", 0.3, emit=0.4), n, bevel=0.01)
            box((0, -0.195, 0.22), (0.07, 0.03, 0.2), mat("#e5362f", 0.3, emit=0.4), n, bevel=0.01)
        else:
            box((0, 0, 0.2), (0.7, 0.4, 0.1), mat("#4a6fa8"), n)
            box((0.02, 0, 0.3), (0.66, 0.38, 0.14), mat("#ffffff", 0.8), n, bevel=0.06)
            box((-0.22, 0, 0.42), (0.18, 0.28, 0.1), mat("#9fd4ff", 0.8), n, bevel=0.05)
        items.append(n)
    test_strips = []
    for i in range(3):
        n = empty((-0.3 + i * 0.22, -0.2, 0))
        box((0, 0, 0.25), (0.14, 0.04, 0.5), mat(["#ffffff", "#ffe0e0", "#e0f0ff"][i], 0.5), n, bevel=0.015)
        box((0, -0.025, 0.3), (0.1, 0.02, 0.05), mat("#e5362f", 0.3, emit=0.6), n, bevel=0.005)
        test_strips.append(n)
    ok = check((1.6, 0.0, 2.3), 0.8)

    def update(t):
        if t < 0.3:
            x = -4.0 + 3.3 * smooth01(t / 0.3)
        elif t < 0.62:
            x = -0.7
        else:
            x = -0.7 + 4.6 * smooth01((t - 0.62) / 0.33)
        truck.location.x = x
        emit_strength(siren, 0.4 + 5 * (0.5 + 0.5 * math.sin(TAU * t * 16)))
        for i, n in enumerate(items + test_strips):
            g = smooth01((t - 0.36 - i * 0.04) / 0.08) * (1 - smooth01((t - 0.92) / 0.06))
            s = max(g * (1 + 0.25 * math.sin(math.pi * min(1, max(0, (t - 0.36 - i * 0.04) / 0.08)))), 0.001)
            n.scale = (s, s, s)
        v = smooth01((t - 0.55) / 0.1) * (1 - smooth01((t - 0.92) / 0.06))
        ok.scale = (max(0.8 * v * (1 + 0.25 * math.sin(math.pi * v)), 0.001),) * 3

    return ((0.3, -0.1, 0.95), 6.6, 26, 0), update


def scene_ajuste():
    """El modelo se corrige con el acumulado oficial: la barra baja crece hasta alcanzar la oficial."""
    island(5.2, 3.0, top="#dbe6f7", side="#8ea6c9")
    off = box((-1.2, 0, 1.0), (0.8, 0.8, 2.0), mat("#eb6834", 0.4, emit=0.15), bevel=0.1)
    mod = box((1.2, 0, 0.3), (0.8, 0.8, 0.6), mat("#2a78d6", 0.4, emit=0.15), bevel=0.1)
    box((0, 0, 2.02), (3.4, 0.04, 0.04), mat("#e5362f", 0.4, emit=0.6, alpha=0.7, name="meta"), bevel=0.005)
    health_post((-1.2, 0.0, 2.1), 0.55)
    chip = box((1.2, 0.0, 2.2), (0.55, 0.55, 0.3), mat("#1c3f72", 0.4, metal=0.3), bevel=0.08)
    flow = Flow((-0.7, -0.1, 1.9), (0.8, -0.1, 1.7), 0.5, n=7, color="#ffb81f", r=0.07)
    x_n = empty((0, -0.5, 1.0))
    for rot in (0.78, -0.78):
        box((0, 0, 0), (0.7, 0.1, 0.12), mat("#ffb81f", 0.3, emit=1.2, name="equis"), x_n, bevel=0.02, rot=(0, rot, 0))
    ok = check((1.2, -0.3, 2.9), 0.7)

    def update(t):
        g = smooth01((t - 0.25) / 0.35) * (1 - smooth01((t - 0.88) / 0.1))
        h = 0.6 + 1.4 * g
        mod.scale.z = h / 0.6
        mod.location.z = h / 2
        chip.location.z = h + 0.2
        flow.update(t, 2)
        x_n.location.z = 1.0 + 0.1 * math.sin(TAU * t * 2)
        x_n.scale = (max(0.3 + 0.9 * pulse(t, 0.45, 0.2), 0.001),) * 3
        v = smooth01((t - 0.6) / 0.1) * (1 - smooth01((t - 0.9) / 0.07))
        ok.scale = (max(0.7 * v * (1 + 0.25 * math.sin(math.pi * v)), 0.001),) * 3

    return ((0.0, 0.0, 1.5), 7.6, 20, 0), update


def scene_arroz():
    """Arrozal con el reservorio casi vacío."""
    island(6.0, 3.2, top="#b7d98d", side="#8f7a52")
    box((-0.6, -0.1, 0.04), (4.0, 2.2, 0.08), mat("#59c3ff", 0.08, emit=0.25, alpha=0.8, name="arrozal"), bevel=0.02)
    rows = []
    for j in range(4):
        row = empty((0, -0.85 + j * 0.55, 0.08))
        for i in range(17):
            x = -2.4 + i * 0.24
            cyl((x, 0, 0.25), 0.04, 0.5, mat("#3fae4a", 0.7), row, r2=0.006, seg=6, bevel=0)
        rows.append(row)
    cyl((2.25, 0.9, 0.7), 0.75, 1.4, mat("#c9d8ee", 0.05, alpha=0.35, name="deposito"), bevel=0.04)
    level = 0.24
    water = cyl((2.25, 0.9, 0.1 + 1.3 * level / 2), 0.7, 1.3, mat("#2f8fd8", 0.15, name="aguadeposito"), bevel=0)
    water.scale.z = level
    ring = Pulse((2.25, 0.9, 0.12 + 1.3 * level), 0.85, color="#ff3b30", n=2, thick=0.03)
    for k in range(5):
        box((2.25 + 0.78, 0.9, 0.1 + 1.3 * k / 4), (0.1, 0.06, 0.03), mat("#33415c"), bevel=0.005)
    tube([(1.6, 0.9, 0.3), (1.0, 0.9, 0.2), (0.6, 0.5, 0.15)], 0.07, mat("#7da2d6", 0.4))
    flow = Flow((1.55, 0.9, 0.35), (0.7, 0.55, 0.3), 0.0, n=4, color="#59c3ff", r=0.06)
    cloud = Cloud((-1.9, 0.8, 2.7), 0.7, "#c9d4e8")
    rain = Rain((-1.9, 0.6), 0.6, 0.4, 2.35, 1.0, n=16)

    def update(t):
        grow = 0.35 + 0.65 * smooth01((t - 0.05) / 0.5) * (1 - smooth01((t - 0.88) / 0.1))
        for j, r in enumerate(rows):
            r.scale.z = max(grow, 0.05)
            r.rotation_euler.x = 0.08 * math.sin(TAU * (t * 2 + j * 0.2))
        ring.update(t, 2, 0.6 + 0.4 * math.sin(TAU * t * 2))
        flow.update(t, 1)
        cloud.update(t)
        rain.update(t, 0.5)

    return ((0.0, 0.0, 1.2), 7.4, 26, -4), update


def scene_mango():
    """Mangos que caen del árbol: menos producción."""
    island(5.4, 3.0, top="#cfe6b8")
    tree = empty((-0.4, 0.1, 0))
    tube([(0, 0, 0), (0.05, 0, 0.8), (0.0, 0, 1.4)], 0.18, mat("#8a5a35", 0.9), tree)
    crown = mat("#2f9a4a", 0.8)
    for x, y, z, r in ((0, 0, 1.9, 0.95), (-0.65, 0.1, 1.6, 0.65), (0.65, -0.1, 1.65, 0.65), (0.1, 0.45, 1.75, 0.6)):
        sphere((x, y, z), r, crown, tree)
    fruits = []
    for i in range(9):
        a = TAU * i / 9
        x, y, z = 0.95 * math.cos(a), -0.75 + 0.15 * math.sin(a * 2), 1.15 + 0.55 * (1 + math.sin(a * 1.7)) * 0.8
        n = empty((x, y, z), tree)
        sphere((0, 0, 0), 0.15, mat(["#ff9a2f", "#ffb347", "#ff8a1f"][i % 3], 0.45), n, scale=(0.9, 0.8, 1.1))
        sphere((0.04, 0, 0.17), 0.06, mat("#2f9a4a"), n, scale=(1.5, 0.6, 0.4))
        fruits.append((n, Vector((x, y, z))))
    box((1.7, -0.6, 0.15), (0.9, 0.6, 0.3), mat("#c9a060", 0.9), bevel=0.05)
    arrow = down_arrow((-2.0, -0.2, 1.5), 1.0)
    p = palm((2.2, 1.0, 0), 0.8)

    def update(t):
        for i, (n, base) in enumerate(fruits):
            st = 0.12 + i * 0.075
            k = min(1.0, max(0.0, (t - st) / 0.1))
            n.location = (base.x, base.y, base.z - (base.z - 0.2) * k * k)
            s = 1 - smooth01((t - st - 0.1) / 0.06)
            if t > 0.93:
                n.location = (base.x, base.y, base.z)
                s = smooth01((t - 0.93) / 0.06)
            n.scale = (max(s, 0.001),) * 3
        arrow.location.z = 1.5 - 0.25 * (0.5 + 0.5 * math.sin(TAU * t * 3))
        arrow.scale = (1.0 * (0.4 + 0.6 * smooth01((t - 0.2) / 0.2) * (1 - smooth01((t - 0.9) / 0.08))) + 0.001,) * 3
        sway(p, t)

    return ((0.1, 0.0, 1.35), 6.4, 22, -4), update


def scene_banano():
    """Banano: el racimo se achica."""
    island(5.2, 3.0, top="#cfe6b8")
    plant = empty((-0.3, 0.1, 0))
    cyl((0, 0, 0.8), 0.17, 1.6, mat("#a9cf7a", 0.8), plant, r2=0.12, bevel=0.03)
    crown = empty((0, 0, 1.6), plant)
    leaf = mat("#2fa35a", 0.7)
    for k in range(6):
        a = TAU * k / 6 + 0.2
        sphere((0.75 * math.cos(a), 0.75 * math.sin(a), 0.1), 0.8, leaf, crown, scale=(1, 0.22, 0.05), rot=(0, 0.45, a))
    bunch = empty((0.0, -0.3, 1.45), plant)
    bunch.scale = (1.5, 1.5, 1.5)
    tube([(0, 0.25, 0.15), (0, -0.05, 0.1), (0, -0.15, -0.1)], 0.05, mat("#4a7c3a", 0.8), bunch)
    for hand in range(4):
        for f in range(5):
            x = (f - 2) * 0.1
            sphere((x, -0.18 - hand * 0.03, -0.15 - hand * 0.17), 0.075, mat("#ffd21f", 0.5), bunch, scale=(0.8, 0.8, 2.2), rot=(0.25, 0, 0))
    arrow = down_arrow((2.0, -0.2, 1.4), 1.0)
    box((1.5, -0.8, 0.14), (0.8, 0.55, 0.28), mat("#c9a060", 0.9), bevel=0.05)
    p = palm((-2.2, 1.0, 0), 0.8)

    def update(t):
        s = 1.5 * (1.0 - 0.4 * smooth01((t - 0.25) / 0.4) * (1 - smooth01((t - 0.88) / 0.1)))
        bunch.scale = (s, s, s)
        crown.rotation_euler.z = 0.08 * math.sin(TAU * t * 2)
        arrow.location.z = 1.4 - 0.25 * (0.5 + 0.5 * math.sin(TAU * t * 3))
        arrow.scale = (max(0.4 + 0.6 * smooth01((t - 0.2) / 0.2) * (1 - smooth01((t - 0.9) / 0.08)), 0.001),) * 3
        sway(p, t)

    return ((0.1, 0.0, 1.5), 6.9, 22, -4), update


def scene_frutales():
    """Limones, paltas y arándanos: la lluvia amenaza la cosecha."""
    island(5.4, 3.0, top="#e9d9ae")
    crates = []
    wood = mat("#c9a060", 0.9)
    for i, x in enumerate((-1.7, 0.0, 1.7)):
        n = empty((x, -0.2, 0))
        box((0, 0, 0.05), (1.2, 0.9, 0.1), wood, n, bevel=0.02)
        for sx in (-0.6, 0.6):
            box((sx, 0, 0.3), (0.08, 0.9, 0.5), wood, n, bevel=0.02)
        for sy in (-0.45, 0.45):
            box((0, sy, 0.3), (1.2, 0.08, 0.5), wood, n, bevel=0.02)
        fruits = []
        for k in range(8):
            fx, fy = -0.38 + 0.25 * (k % 4), -0.2 + 0.4 * (k // 4)
            if i == 0:
                f = sphere((fx, fy, 0.55), 0.14, mat("#ffe14a", 0.5), n, scale=(1.15, 0.9, 0.9))
            elif i == 1:
                f = sphere((fx, fy, 0.55), 0.14, mat("#2f5d3a", 0.6), n, scale=(0.85, 0.85, 1.2))
            else:
                f = sphere((fx, fy, 0.55), 0.1, mat("#3b4fb8", 0.5), n)
            fruits.append(f)
        crates.append((n, fruits))
    cloud = Cloud((0.0, 0.7, 3.0), 0.9, "#9fb0cc")
    rain = Rain((0.0, 0.4), 2.0, 0.9, 2.65, 0.6, n=50)
    warn, red = warning_sign((0.0, 0.9, 1.6), 0.8)

    def update(t):
        cloud.update(t)
        rain.update(t, 1.0)
        pulse_k = 0.5 + 0.5 * math.sin(TAU * t * 4)
        warn.scale = (0.8 + 0.1 * pulse_k,) * 3
        emit_strength(red, 0.8 + 1.4 * pulse_k)
        for i, (n, fruits) in enumerate(crates):
            for k, f in enumerate(fruits):
                f.location.z = 0.55 + 0.04 * math.sin(TAU * (t * 2 + k * 0.13 + i * 0.3))

    return ((0.0, 0.0, 1.5), 7.2, 24, 0), update


def scene_transporte():
    """Un huaico bloquea la carretera y el camión espera."""
    island(6.6, 3.4, top="#cfe6b8")
    box((0, -0.55, 0.02), (6.4, 1.0, 0.04), mat("#4a5568", 0.9), bevel=0.01)
    for x in range(-3, 4):
        box((x * 0.9, -0.55, 0.05), (0.4, 0.07, 0.02), mat("#f6efdb", 0.8), bevel=0.005)
    hill = cyl((-0.6, 1.2, 0.7), 1.7, 1.4, mat("#79b565", 0.9), r2=0.4, seg=9, bevel=0)
    mud = mat("#8a6a45", 0.9)
    rocks = []
    for i in range(10):
        rnd = random.Random(i)
        r = rnd.uniform(0.14, 0.26)
        o = sphere((0, 0, 0), r, mud, scale=(1.3, 1.0, 0.8))
        rocks.append((o, Vector((-0.6 + rnd.uniform(-0.4, 0.4), 1.0, 1.2 + rnd.uniform(0, 0.2))), Vector((0.2 + rnd.uniform(-0.8, 0.8), -0.55 + rnd.uniform(-0.3, 0.3), r * 0.6)), i / 10))
    truck, siren = make_truck(1.25)
    warn, red = warning_sign((0.2, -1.25, 0.0), 0.9)

    def update(t):
        for o, a, b, ph in rocks:
            st = 0.15 + ph * 0.25
            k = min(1.0, max(0.0, (t - st) / 0.12))
            pos = a.lerp(b, k * k)
            o.location = pos
            vis = smooth01((t - st) / 0.02) * (1 - smooth01((t - 0.93) / 0.05))
            o.scale = (max(vis, 0.001),) * 3
        if t < 0.38:
            x = -3.6 + 2.0 * smooth01(t / 0.38)
        elif t < 0.72:
            x = -1.6
        else:
            x = -1.6 - 2.1 * smooth01((t - 0.72) / 0.25)
        truck.location = (x, -0.75, 0)
        emit_strength(siren, 0.4 + 5 * (0.5 + 0.5 * math.sin(TAU * t * 16)))
        pulse_k = 0.5 + 0.5 * math.sin(TAU * t * 4)
        warn.scale = (max((0.9 + 0.1 * pulse_k) * smooth01((t - 0.3) / 0.1) * (1 - smooth01((t - 0.9) / 0.06)), 0.001),) * 3
        emit_strength(red, 0.8 + 1.4 * pulse_k)

    return ((0.0, 0.0, 0.9), 7.0, 26, 0), update


def scene_poblacion():
    """El agua sube en el pueblo y la gente va al refugio en la parte alta."""
    island(6.6, 3.4, top="#dcefc4", side="#8fb877")
    hill = cyl((2.5, 0.7, 0.55), 1.0, 1.1, mat("#79b565", 0.9), r2=0.7, seg=9, bevel=0)
    shelter = house((2.5, 0.7, 1.1), 0.7, "#c9f0d2", "#12a34a")
    check((2.5, 0.2, 2.3), 0.6)
    houses = [house((-2.5 + i * 1.05, 0.6, 0), 0.8, "#ffd9a0", "#d9573b") for i in range(4)]
    flood = box((-0.9, -0.2, -0.3), (5.2, 2.6, 1.0), mat("#2f8fd8", 0.1, emit=0.15, alpha=0.6, name="inundacion"), bevel=0.02)
    cloud = Cloud((-1.2, 0.8, 3.1), 1.0, "#8f9db8")
    rain = Rain((-1.2, 0.3), 2.0, 1.0, 2.8, 0.5, n=44)
    flows = [Flow((-2.2 + i * 1.05, -0.5, 0.7), (2.0, 0.0, 1.2), 0.9, n=3, color="#ffb81f", r=0.07) for i in range(1)]
    ripple = Ripple((-0.9, -0.5, 0.2), 0.8)

    def update(t):
        lvl = 0.1 + 0.55 * smooth01((t - 0.1) / 0.45) * (1 - smooth01((t - 0.82) / 0.16))
        flood.scale.z = lvl + 0.3
        flood.location.z = -0.3 + (lvl + 0.3) / 2 - 0.0
        flood.location.z = -0.3 + (lvl + 0.3) / 2
        cloud.update(t)
        rain.update(t, 1.0)
        for f in flows:
            f.update(t, 2)
        ripple.update(t, 3)

    return ((0.0, 0.0, 1.35), 7.8, 24, 0), update


def scene_agroexp():
    """Exportaciones: los contenedores salen en barco y el valor baja."""
    island(5.0, 3.0, top="#e9d9ae", center=(-1.0, 0))
    Water(0.9, 4.4, -1.5, 1.5, 0.1, color="#2f8fd8", warm=None, nx=14, ny=14, amp=0.05)
    cols = ["#e5362f", "#2a78d6", "#ffb81f", "#12a34a", "#eb6834", "#7a5cd6"]
    for i in range(6):
        box((-2.4 + (i % 3) * 0.78, 0.2 - (i // 3) * 0.62, 0.3 + (i // 3) * 0.0), (0.7, 0.5, 0.6), mat(cols[i], 0.6), bevel=0.05)
    ship = empty((2.6, 0.0, 0.16))
    prism((0, 0, 0.0), [(-1.3, 0.35), (1.3, 0.35), (1.0, 0.0), (-1.0, 0.0)], 0.9, mat("#33415c", 0.5), ship, bevel=0.04)
    box((-0.95, 0, 0.7), (0.5, 0.6, 0.6), mat("#ffffff", 0.5), ship, bevel=0.05)
    boxes = []
    for i in range(6):
        n = empty((-0.2 + (i % 3) * 0.55, -0.0 + (i // 3 - 0.5) * 0.45, 0.65))
        n.parent = ship
        box((0, 0, 0), (0.5, 0.4, 0.4), mat(cols[(i + 2) % 6], 0.6), n, bevel=0.04)
        boxes.append(n)
    coins = []
    for i in range(6):
        c = cyl((-0.6, -1.35, 0.07 + 0.09 * i), 0.3, 0.07, mat("#ffc83d", 0.3, metal=0.6, emit=0.2), bevel=0.015)
        coins.append(c)
    arrow = down_arrow((0.2, -1.25, 1.1), 0.7)

    def update(t):
        ship.location = (2.6 + 0.12 * math.sin(TAU * t * 2), 0.0, 0.16 + 0.04 * math.sin(TAU * t * 4))
        for i, n in enumerate(boxes):
            g = smooth01((t - 0.05 - i * 0.07) / 0.1) * (1 - smooth01((t - 0.92) / 0.06))
            n.scale = (max(g, 0.001),) * 3
        for i, c in enumerate(coins):
            st = 0.45 + (5 - i) * 0.07
            s = (1 - smooth01((t - st) / 0.06)) if t < 0.93 else smooth01((t - 0.93) / 0.06)
            c.scale = (max(s, 0.001),) * 3
        arrow.scale = (max(0.7 * smooth01((t - 0.45) / 0.1) * (1 - smooth01((t - 0.9) / 0.06)), 0.001),) * 3
        arrow.location.z = 1.1 - 0.2 * (0.5 + 0.5 * math.sin(TAU * t * 3))

    return ((0.9, 0.0, 1.0), 8.0, 26, 0), update


def scene_desconocido():
    """Lo que no sabemos: no hay datos de cultivos por distrito."""
    island(5.4, 3.2, top="#e4e0d2", side="#b3a98f")
    plots = []
    for j in range(2):
        for i in range(3):
            x, y = -1.6 + i * 1.6, 0.55 - j * 1.1
            n = box((x, y, 0.05), (1.3, 0.85, 0.1), mat(["#cfd4c0", "#d8d2bd", "#c8cdb8"][(i + j) % 3], 0.9), bevel=0.04)
            plots.append((x, y))
    qs = [question_mark((x, y, 0.1), 1.1) for x, y in plots]
    lens = magnifier(0.9)

    def update(t):
        for i, q in enumerate(qs):
            v = pulse(t, (i + 0.5) / 6, 0.2)
            q.location.z = 0.1 + 0.25 * v + 0.05 * math.sin(TAU * (t * 2 + i * 0.2))
            q.rotation_euler.z = 0.4 * math.sin(TAU * (t + i * 0.1))
            q.scale = (1.1 + 0.25 * v,) * 3
        k = (t * 1.0) % 1.0
        x = -2.0 + 4.0 * k if k < 1 else 0
        lens.location = (x, -0.1 + 0.6 * math.sin(TAU * t * 2), 1.2)

    return ((0.0, 0.0, 0.9), 6.4, 28, 0), update


# ---------------------------------------------------------------- escenas de «Qué viene en 2027» y «Cómo prepararnos»


def popping(t, start, dur=0.1, end=0.93, fade=0.05):
    """Escala 0 → 1 con un pequeño rebote al aparecer; se oculta al final del bucle para que el ciclo cierre."""
    k = min(1.0, max(0.0, (t - start) / dur))
    g = smooth01(k) * (1 - smooth01((t - end) / fade))
    return max(g * (1 + 0.25 * math.sin(math.pi * k)), 0.001)


def make_calendar(color, name, loc=(-1.9, 0.8, 0.0), cell=(2, 1)):
    n = empty(loc)
    box((0, 0, 1.25), (1.7, 0.14, 1.6), mat("#ffffff", 0.6), n, bevel=0.08)
    box((0, -0.09, 1.85), (1.7, 0.06, 0.4), mat(color, 0.4, emit=0.2, name=f"cab{name}"), n, bevel=0.03)
    for x in (-0.5, 0.5):
        torus((x, -0.1, 2.08), 0.07, 0.02, mat("#33415c"), n, rot=(math.pi / 2, 0, 0))
    for j in range(3):
        for i in range(4):
            box((-0.55 + i * 0.37, -0.09, 1.38 - j * 0.33), (0.28, 0.03, 0.22), mat("#e6edf7", 0.6), n, bevel=0.01)
    hm = mat(color, 0.3, emit=0.8, name=f"hoy{name}")
    hi = box((-0.55 + cell[0] * 0.37, -0.11, 1.38 - cell[1] * 0.33), (0.3, 0.03, 0.24), hm, n, bevel=0.01)
    return n, hm, hi


def hide_flow(f):
    for o, ph in f.dots:
        o.scale = (0.001,) * 3


def ditch(loc, length, tag):
    box(loc, (length, 0.7, 0.05), mat("#6b5a45", 0.9, name=f"cauce{tag}"), bevel=0.02)
    cyl_w = box((loc[0], loc[1], loc[2] + 0.04), (length - 0.1, 0.55, 0.03), mat("#8d7b59", 0.1, alpha=0.9, name=f"aguacauce{tag}"), bevel=0.01)
    return cyl_w


def trash_items(tag, x0, x1, y, n=6):
    items = []
    for i in range(n):
        x = x0 + (x1 - x0) * i / max(n - 1, 1)
        if i % 2:
            o = sphere((x, y + 0.08 * (i % 3 - 1), 0.17), 0.14, mat("#4b5563", 0.8, name=f"bolsa{tag}"), scale=(1.1, 0.9, 0.9))
        else:
            o = box((x, y + 0.05, 0.14), (0.24, 0.2, 0.16), mat("#a9855e", 0.9, name=f"caja{tag}"), bevel=0.03, rot=(0, 0, 0.4 * i))
        items.append(o)
    return items


def scene_cal_ahora():
    """Ahora: limpiar quebradas y revisar el stock."""
    island(6.0, 3.2, top="#e9d9ae", center=(0.0, 0))
    cal, hm, hi = make_calendar("#12a34a", "ahora", cell=(1, 1))
    ditch((1.0, -0.1, 0.02), 3.0, "a")
    trash = trash_items("a", -0.1, 2.1, -0.1)
    pn, arm = person((0.2, -0.95, 0), 1.15, "#12a34a")
    broom = empty((0.5, -0.2, 0.25), pn)
    cyl((0, 0, 0.3), 0.025, 0.9, mat("#a9855e"), broom, rot=(0.5, 0, 0))
    box((0, -0.2, 0.0), (0.3, 0.1, 0.08), mat("#e6b95a"), broom, bevel=0.02)
    crates = []
    for i, x in enumerate((2.0, 2.65)):
        n = empty((x, 0.9, 0))
        box((0, 0, 0.22), (0.55, 0.4, 0.42), mat("#ffffff", 0.5), n, bevel=0.07)
        box((0, -0.21, 0.22), (0.2, 0.03, 0.07), mat("#e5362f", 0.3, emit=0.4), n, bevel=0.01)
        box((0, -0.215, 0.22), (0.07, 0.03, 0.2), mat("#e5362f", 0.3, emit=0.4), n, bevel=0.01)
        crates.append(n)
    ok = check((1.2, 0.3, 1.9), 0.8)
    clear = Flow((-0.3, -0.1, 0.12), (2.3, -0.1, 0.12), 0.0, n=6, color="#59c3ff", r=0.06)

    def update(t):
        sweep = smooth01((t - 0.12) / 0.5)
        pn.location.x = 0.2 + 1.8 * sweep
        arm.rotation_euler.y = -0.2 + 0.2 * math.sin(TAU * t * 10)
        broom.rotation_euler.x = 0.25 * math.sin(TAU * t * 10)
        for i, o in enumerate(trash):
            st = 0.12 + 0.5 * i / 6
            o.scale = (max(1 - smooth01((t - st - 0.04) / 0.05), 0.001) if t < 0.93 else smooth01((t - 0.93) / 0.06) + 0.001,) * 3
        for i, c in enumerate(crates):
            c.scale = (popping(t, 0.55 + i * 0.07),) * 3
        if 0.6 < t < 0.93:
            clear.update(t, 2)
        else:
            hide_flow(clear)
        ok.scale = (popping(t, 0.72) * 0.8,) * 3
        emit_strength(hm, 0.3 + 1.0 * (0.5 + 0.5 * math.sin(TAU * t * 4)))

    return ((0.1, 0.0, 1.2), 7.4, 24, -4), update


def scene_cal_verano():
    """Verano: lluvia fuerte, protección de la casa y alerta."""
    island(6.0, 3.2, top="#dcefc4", side="#8fb877")
    cal, hm, hi = make_calendar("#e5362f", "verano", cell=(3, 0))
    house((1.3, 0.7, 0), 1.0)
    for x in (0.7, 1.0, 1.3, 1.6):
        sphere((x, -0.25, 0.1), 0.16, mat("#e9dcc0", 0.95), scale=(1.5, 0.8, 0.7))
    cloud = Cloud((0.9, 0.5, 3.1), 1.0, "#8f9db8")
    rain = Rain((0.9, 0.0), 1.9, 1.0, 2.8, 0.4, n=60)
    lamp = mat("#ff3b30", 0.2, emit=1.0, name="lamparaverano")
    cyl((2.55, -0.2, 0.7), 0.04, 1.4, mat("#33415c"))
    cyl((2.55, -0.2, 1.5), 0.13, 0.3, lamp)
    alert = Pulse((2.55, -0.2, 1.5), 0.55, color="#ff3b30", n=2, rot=(math.pi / 2, 0, 0), thick=0.02)
    bl = bell((2.55, -0.2, 2.15), 0.5)
    Water(-0.4, 3.0, -1.4, -0.7, 0.02, color="#2f8fd8", warm=None, nx=12, ny=4, amp=0.03)
    p = palm((-0.6, 1.1, 0), 0.8)

    def update(t):
        cloud.update(t)
        rain.update(t, 1.0)
        k = 0.5 + 0.5 * math.sin(TAU * t * 6)
        emit_strength(lamp, 0.6 + 3.0 * k)
        alert.update(t, 4, 1.0)
        bl.rotation_euler.y = 0.3 * math.sin(TAU * t * 12)
        emit_strength(hm, 0.3 + 1.2 * k)
        sway(p, t)

    return ((0.3, 0.0, 1.55), 7.4, 24, -4), update


def scene_cal_otono():
    """Otoño: vigilar; el pronóstico se dispersa."""
    island(6.0, 3.2, top="#e9d9ae", center=(0.0, 0))
    cal, hm, hi = make_calendar("#2a78d6", "otono", cell=(0, 2))
    star = sun((1.6, 0.6, 2.9), 1.0)
    cloud = Cloud((0.7, 0.6, 3.0), 0.8, "#dfe8f8")
    Water(0.0, 3.0, -1.4, -0.5, 0.02, color="#2f8fd8", warm=None, nx=12, ny=4, amp=0.04)
    thermo = Thermo((2.3, 0.2, 0), 1.5)
    lens = magnifier(0.9)
    band = []
    for i in range(5):
        b = box((0.0 + i * 0.5, -0.95, 0.1), (0.3, 0.3, 0.2), mat("#7fb6ee", 0.4, alpha=0.5, name=f"disp{i}"), bevel=0.04)
        band.append(b)

    def update(t):
        cloud.update(t)
        star[1].rotation_euler.y = TAU * t / 3
        thermo.set(0.8 - 0.35 * smooth01((t - 0.1) / 0.6) * (1 - smooth01((t - 0.85) / 0.12)))
        for i, b in enumerate(band):
            wob = 0.15 + 0.15 * math.sin(TAU * (t * 2 + i * 0.2)) + 0.12 * i * smooth01((t - 0.2) / 0.5)
            b.scale.z = 1 + 4 * wob
            b.location.z = 0.1 * (1 + 4 * wob)
        lens.location = (0.4 + 1.6 * (0.5 - 0.5 * math.cos(TAU * t)), -0.5, 1.3 + 0.05 * math.sin(TAU * t * 4))
        emit_strength(hm, 0.3 + 1.0 * (0.5 + 0.5 * math.sin(TAU * t * 4)))

    return ((0.3, 0.0, 1.5), 7.4, 24, -4), update


def scene_mar_serie():
    """Puntos del mar frente a Perú: lo observado sube, el pronóstico baja con una banda de incertidumbre."""
    island(6.6, 2.9, top="#dbe6f7", side="#8ea6c9", center=(0, 0.45))
    box((0, 1.15, 1.6), (5.6, 0.14, 2.9), mat("#ffffff", 0.6), bevel=0.08)
    box((0, 1.06, 0.4), (5.2, 0.05, 0.05), mat("#c4d3e8"), bevel=0.01)
    box((-2.62, 1.06, 1.6), (0.05, 0.05, 2.4), mat("#c4d3e8"), bevel=0.01)
    base = 0.55
    thr = 1.3
    box((0, 0.98, base + thr * 0.9), (5.0, 0.04, 0.045), mat("#e5362f", 0.4, emit=0.5), bevel=0.01)
    pts = []
    for i in range(20):
        x = -2.3 + i * 0.25
        fc = i > 10
        v = 0.25 + 1.5 * (i / 10) ** 1.4 if not fc else 1.75 - 0.095 * (i - 10)
        z = base + v * 0.9
        m = mat("#2a78d6" if fc else "#eb6834", 0.4, emit=0.3, name=f"punto{i}")
        o = sphere((x, 0.9, z), 0.09, m)
        band = None
        if fc:
            h = 0.12 + 0.07 * (i - 10)
            band = box((x, 0.92, z), (0.22, 0.05, h * 1.8), mat("#7fb6ee", 0.4, alpha=0.4, name=f"banda{i}"), bevel=0.01)
        pts.append((o, band, z, h if fc else 0))
    thermo = Thermo((-3.0, 0.2, 0), 1.5)

    def update(t):
        for i, (o, band, z, h) in enumerate(pts):
            start = 0.04 + i * 0.03 if i <= 10 else 0.5 + (i - 11) * 0.04
            s = popping(t, start, 0.06, 0.93)
            o.scale = (s,) * 3
            if band:
                band.scale = (1, 1, s)
        thermo.set(0.25 + 0.7 * smooth01((t - 0.05) / 0.35) - 0.35 * smooth01((t - 0.55) / 0.35) - 0.0)

    return ((0.0, 0.3, 1.45), 7.0, 18, 0), update


def scene_noaa_enfen():
    """NOAA vigila el Pacífico; el ENFEN declara qué pasa en la costa peruana."""
    island(5.6, 3.0, top="#dfe9f7", side="#8ea6c9")
    globe = empty((-1.6, 0.1, 1.15))
    sphere((0, 0, 0), 0.78, mat("#2f8fd8", 0.35), globe)
    for x, y, z, r, c in ((0.15, 0.7, 0.2, 0.28, "#3fae4a"), (-0.4, 0.55, -0.35, 0.22, "#3fae4a"), (0.5, -0.2, 0.55, 0.18, "#3fae4a")):
        sphere((x * 0.95, y * 0.95, z * 0.95), r, mat(c, 0.7, name=f"tierra{x}"), globe, scale=(1, 0.35, 1))
    warm = mat("#ff4a2f", 0.3, emit=1.0, name="parche")
    sphere((0.0, -0.74, 0.0), 0.3, warm, globe, scale=(1.4, 0.28, 0.8))
    orb = empty((-1.6, 0.1, 1.15))
    sat = empty((1.25, 0, 0.4), orb)
    box((0, 0, 0), (0.28, 0.2, 0.2), mat("#d9e2f2", 0.4, metal=0.4), sat, bevel=0.03)
    for s in (-1, 1):
        box((s * 0.3, 0, 0), (0.3, 0.02, 0.18), mat("#2a78d6", 0.3, metal=0.3), sat, bevel=0.005)
    # ENFEN
    ed = empty((1.5, 0.5, 0))
    box((0, 0, 0.55), (1.5, 1.0, 1.1), mat("#eef3fb", 0.6), ed, bevel=0.05)
    box((0, 0, 1.2), (1.65, 1.12, 0.16), mat("#1c5cab", 0.5), ed)
    box((0, -0.505, 0.3), (0.34, 0.05, 0.55), mat("#4a7fb8", 0.2), ed)
    for x in (-0.5, 0.5):
        box((x, -0.505, 0.65), (0.24, 0.05, 0.3), mat("#9fd4ff", 0.1, emit=0.35), ed)
    cyl((0.55, 0.0, 1.9), 0.03, 1.4, mat("#33415c"), ed)
    flag = box((0.82, 0.0, 2.4), (0.55, 0.03, 0.34), mat("#e5362f", 0.4, emit=0.4), ed, bevel=0.01)
    bl = bell((-0.3, -0.2, 1.75), 0.45)
    ring = Pulse((1.2, 0.3, 1.75), 0.5, rot=(math.pi / 2, 0, 0), thick=0.02)
    flow = Flow((-0.9, 0.0, 1.5), (0.8, 0.0, 1.6), 0.5, n=7, color="#ffb81f", r=0.07)
    bl.location = Vector((1.2, 0.3, 1.75))

    def update(t):
        globe.rotation_euler.z = TAU * t
        orb.rotation_euler.z = TAU * t * 2
        emit_strength(warm, 0.6 + 1.2 * (0.5 + 0.5 * math.sin(TAU * t * 4)))
        flow.update(t, 2)
        loud = pulse(t, 0.7, 0.25)
        ring.update(t, 4, 0.25 + 0.75 * loud)
        bl.rotation_euler.y = (0.1 + 0.3 * loud) * math.sin(TAU * t * 12)
        flag.rotation_euler.z = 0.12 * math.sin(TAU * t * 6)

    return ((0.0, 0.0, 1.55), 7.0, 22, 0), update


def scene_escala():
    """Escala del ENFEN: débil, moderado, fuerte y extraordinario."""
    island(6.0, 3.0, top="#dfe9f7", side="#8ea6c9")
    steps = []
    for i, (h, c) in enumerate(((0.5, "#ffe14a"), (1.0, "#ffb347"), (1.5, "#ff7a2f"), (2.1, "#e5362f"))):
        x = -2.0 + i * 1.3
        box((x, 0.1, h / 2), (1.1, 1.0, h), mat(c, 0.45, emit=0.1), bevel=0.08)
        steps.append((x, h))
    ball_m = mat("#ffffff", 0.3, emit=1.0, name="bola")
    ball = sphere((0, 0, 0), 0.22, ball_m)
    ring = Pulse((steps[3][0], 0.1, steps[3][1] + 0.05), 0.7, color="#ff3b30", n=2, thick=0.03)
    thermo = Thermo((2.6, -0.7, 0), 1.3)

    def update(t):
        k = t / 0.8
        if k >= 1.0:
            ball.location = (steps[3][0], 0.1, steps[3][1] + 0.3)
            vis = 1 - smooth01((t - 0.9) / 0.08)
        else:
            i = min(2, int(k * 3))
            u = k * 3 - i
            (x0, h0), (x1, h1) = steps[i], steps[i + 1]
            ball.location = (x0 + (x1 - x0) * u, 0.1, h0 + (h1 - h0) * u + 0.3 + 0.55 * math.sin(math.pi * u))
            vis = 1.0
        if t < 0.05:
            vis = smooth01(t / 0.05)
        ball.scale = (max(vis, 0.001),) * 3
        ring.update(t, 3, smooth01((t - 0.8) / 0.08) * (1 - smooth01((t - 0.93) / 0.05)))
        thermo.set(0.2 + 0.78 * smooth01(t / 0.8) * (1 - smooth01((t - 0.92) / 0.06)))

    return ((0.0, 0.0, 1.1), 6.6, 22, 0), update


def scene_techo():
    """Revisar techo, canaletas y desagües."""
    island(5.4, 3.2, top="#cfe6b8")
    house((0.0, 0.7, 0), 1.7)
    tube([(-1.15, -0.2, 1.5), (1.15, -0.2, 1.5)], 0.06, mat("#8892a6", 0.4))
    tube([(1.15, -0.2, 1.5), (1.15, -0.2, 0.1)], 0.06, mat("#8892a6", 0.4))
    debris = [sphere((-0.9 + 0.35 * i, -0.2, 1.57), 0.1, mat("#5b6b3a", 0.9, name=f"hojas{i}"), scale=(1.2, 0.9, 0.7)) for i in range(6)]
    cloud = Cloud((-1.2, 0.8, 3.0), 0.6, "#c9d4e8")
    rain = Rain((-1.2, 0.5), 0.5, 0.3, 2.6, 1.8, n=14)
    flow = Flow((-1.0, -0.2, 1.62), (1.15, -0.2, 1.62), 0.0, n=6, color="#59c3ff", r=0.06)
    flow2 = Flow((1.15, -0.2, 1.4), (1.15, -0.2, 0.2), 0.0, n=4, color="#59c3ff", r=0.06)
    pn, arm = person((-1.85, -0.8, 0), 1.3, "#eb6834")
    broom = empty((0.5, -0.25, 1.0), pn)
    cyl((0, 0, 0.3), 0.025, 1.3, mat("#a9855e"), broom, rot=(0.0, 0.4, 0))
    ok = check((0.0, -0.4, 2.7), 0.8)

    def update(t):
        cloud.update(t)
        rain.update(t, 0.6)
        sweep = smooth01((t - 0.1) / 0.45)
        pn.location.x = -1.85 + 2.9 * sweep
        arm.rotation_euler.y = -0.35 + 0.15 * math.sin(TAU * t * 8)
        for i, o in enumerate(debris):
            st = 0.1 + 0.45 * i / 6
            s = (1 - smooth01((t - st - 0.04) / 0.05)) if t < 0.93 else smooth01((t - 0.93) / 0.06)
            o.scale = (max(s, 0.001),) * 3
        if 0.6 < t < 0.93:
            flow.update(t, 2)
            flow2.update(t, 2)
        else:
            hide_flow(flow)
            hide_flow(flow2)
        ok.scale = (popping(t, 0.68) * 0.8,) * 3

    return ((0.0, 0.0, 1.35), 6.6, 22, -4), update


def scene_mochila():
    """Mochila de emergencia: agua, linterna, documentos y botiquín."""
    island(5.4, 3.2, top="#e9d9ae")
    bag = empty((0, 0.1, 0))
    orange = mat("#eb6834", 0.6)
    box((0, 0, 0.7), (1.0, 0.6, 1.3), orange, bag, bevel=0.2)
    box((0, 0.0, 1.32), (1.0, 0.62, 0.22), mat("#c9521f", 0.6), bag, bevel=0.1)
    box((0, -0.34, 0.5), (0.7, 0.14, 0.5), mat("#f08a52", 0.6), bag, bevel=0.06)
    torus((0, 0, 1.5), 0.2, 0.04, mat("#33415c"), bag, rot=(math.pi / 2, 0, 0))
    for x in (-0.28, 0.28):
        tube([(x, 0.3, 1.1), (x, 0.4, 0.7), (x, 0.32, 0.2)], 0.04, mat("#33415c"), bag)
    items = []
    n = empty((-1.6, -0.5, 0))
    cyl((0, 0, 0.2), 0.12, 0.5, mat("#ffd21f", 0.4), n, rot=(0, 1.2, 0))
    cyl((0.28, 0, 0.35), 0.2, 0.18, mat("#33415c"), n, r2=0.1, rot=(0, 1.2, 0))
    items.append(n)
    n = empty((1.6, -0.5, 0))
    cyl((0, 0, 0.32), 0.14, 0.64, mat("#59c3ff", 0.1, alpha=0.8, name="botellamochila"), n)
    cyl((0, 0, 0.7), 0.06, 0.08, mat("#1c5cab"), n)
    items.append(n)
    n = empty((-1.2, -1.15, 0))
    box((0, 0, 0.05), (0.7, 0.5, 0.1), mat("#bfe6ff", 0.1, alpha=0.5, name="bolsadocs"), n, bevel=0.03)
    box((0, 0, 0.1), (0.55, 0.38, 0.03), mat("#ffffff", 0.5), n)
    items.append(n)
    n = empty((1.25, -1.15, 0))
    box((0, 0, 0.22), (0.6, 0.4, 0.42), mat("#ffffff", 0.5), n, bevel=0.07)
    box((0, -0.21, 0.22), (0.22, 0.03, 0.07), mat("#e5362f", 0.3, emit=0.4), n, bevel=0.01)
    box((0, -0.215, 0.22), (0.07, 0.03, 0.22), mat("#e5362f", 0.3, emit=0.4), n, bevel=0.01)
    items.append(n)
    ok = check((0, -0.6, 2.2), 0.9)

    def update(t):
        bag.location.z = 0.04 * math.sin(TAU * t * 2)
        for i, it in enumerate(items):
            it.scale = (popping(t, 0.1 + i * 0.16, 0.1),) * 3
            it.location.z = 0.12 * math.sin(math.pi * min(1, max(0, (t - 0.1 - i * 0.16) / 0.15)))
        ok.scale = (popping(t, 0.78) * 0.9,) * 3

    return ((0.0, -0.1, 1.0), 6.2, 24, 0), update


def scene_salud():
    """Fiebre o señales de alarma: ir al centro de salud, sin automedicarse."""
    island(5.6, 3.0, top="#dfe9f7", side="#8ea6c9")
    health_post((1.8, 0.7, 0), 1.0)
    pn, arm = person((-1.8, -0.2, 0), 1.3, "#7a5cd6")
    therm = empty((0.0, -0.3, 1.6), pn)
    cyl((0, 0, 0), 0.04, 0.5, mat("#ffffff", 0.2, alpha=0.8, name="termometro"), therm, rot=(0, 0.9, 0))
    cyl((-0.1, 0, -0.1), 0.045, 0.2, mat("#e5362f", 0.3, emit=0.8), therm, rot=(0, 0.9, 0))
    warn = Pulse((0.0, -0.25, 1.7), 0.5, color="#ff3b30", n=2, thick=0.025, rot=(math.pi / 2, 0, 0))
    flow = Flow((-0.9, -0.1, 1.4), (1.3, 0.2, 1.7), 0.6, n=8, color="#ffffff", r=0.07)
    ok = check((1.8, 0.0, 2.2), 0.8)
    bl = bell((1.8, 0.0, 2.9), 0.45)

    def update(t):
        walk = smooth01((t - 0.35) / 0.35) * (1 - smooth01((t - 0.9) / 0.08))
        pn.location.x = -1.8 + 2.6 * walk
        pn.location.y = -0.2 - 0.4 * walk
        pn.rotation_euler.z = -0.4 * math.sin(math.pi * walk)
        arm.rotation_euler.y = -0.3 * (1 - walk)
        therm.scale = (max(popping(t, 0.08, 0.1, 0.4, 0.05), 0.001) if t < 0.5 else 0.001,) * 3
        warn.update(t, 3, 1.0 if t < 0.35 else 0.0)
        for o, m, ph in warn.items:
            o.location = (pn.location.x, pn.location.y - 0.05, 1.75)
        if 0.3 < t < 0.8:
            flow.update(t, 2)
        else:
            hide_flow(flow)
        ok.scale = (popping(t, 0.72) * 0.8,) * 3
        bl.rotation_euler.y = 0.3 * math.sin(TAU * t * 12) * pulse(t, 0.8, 0.12)

    return ((0.0, 0.0, 1.5), 6.9, 22, 0), update


def scene_limpieza():
    """Un barrio limpia su quebrada: sale la basura y el agua corre."""
    island(6.2, 3.2, top="#dcefc4", side="#8fb877")
    ditch((0.0, -0.2, 0.02), 5.0, "b")
    trash = trash_items("b", -2.0, 2.0, -0.2, n=8)
    a, arm_a = person((-1.8, -1.0, 0), 1.2, "#1c5cab")
    b, arm_b = person((0.2, -1.05, 0), 1.2, "#eb6834")
    for pn in (a, b):
        br = empty((0.5, -0.25, 0.25), pn)
        cyl((0, 0, 0.3), 0.025, 0.9, mat("#a9855e"), br, rot=(0.5, 0, 0))
        box((0, -0.2, 0.0), (0.3, 0.1, 0.08), mat("#e6b95a"), br, bevel=0.02)
    flow = Flow((-2.2, -0.2, 0.1), (2.2, -0.2, 0.1), 0.0, n=8, color="#59c3ff", r=0.06)
    ok = check((0.0, 0.6, 1.9), 0.9)
    h = house((-1.2, 1.2, 0), 0.8)
    house((1.4, 1.2, 0), 0.8, "#bfe0ff", "#1c5cab")

    def update(t):
        sweep = smooth01((t - 0.08) / 0.55)
        a.location.x = -1.8 + 1.6 * sweep
        b.location.x = 0.2 + 1.6 * sweep
        for arm in (arm_a, arm_b):
            arm.rotation_euler.y = -0.2 + 0.2 * math.sin(TAU * t * 10)
        for i, o in enumerate(trash):
            st = 0.08 + 0.55 * i / 8
            s = (1 - smooth01((t - st - 0.05) / 0.06)) if t < 0.93 else smooth01((t - 0.93) / 0.06)
            o.scale = (max(s, 0.001),) * 3
        if 0.55 < t < 0.93:
            flow.update(t, 2)
        else:
            hide_flow(flow)
        ok.scale = (popping(t, 0.7) * 0.9,) * 3

    return ((0.0, 0.0, 1.05), 7.0, 24, -4), update


def scene_preparacion():
    """Una familia se prepara: tapa el agua, arma su mochila y se informa."""
    island(6.4, 3.6, top="#dcefc4", side="#8fb877", center=(0, 0))
    house((-1.7, 1.0, 0), 1.2)
    bucket((-0.2, -0.5, 0), 1.2)
    lid = empty((-0.2, -0.5, 1.8))
    cyl((0, 0, 0), 0.5, 0.09, mat("#ff8a4c", 0.4), lid)
    sphere((0, 0, 0.1), 0.1, mat("#ff8a4c", 0.4), lid)
    bag = empty((1.5, -0.4, 0))
    box((0, 0, 0.5), (0.7, 0.45, 0.95), mat("#eb6834", 0.6), bag, bevel=0.16)
    box((0, 0, 0.98), (0.7, 0.47, 0.16), mat("#c9521f", 0.6), bag, bevel=0.07)
    box((0, -0.26, 0.35), (0.5, 0.1, 0.38), mat("#f08a52", 0.6), bag, bevel=0.05)
    adult, arm = person((-0.9, -1.0, 0), 1.2, "#1c5cab")
    kid, karm = person((0.2, -1.2, 0), 0.8, "#12a34a")
    phone = empty((0.5, -0.3, 0.9), adult)
    box((0, 0, 0), (0.2, 0.05, 0.34), mat("#1f2a44", 0.4), phone, bevel=0.03)
    box((0, -0.03, 0), (0.16, 0.02, 0.28), mat("#2a78d6", 0.3, emit=0.8, name="pantallaprep"), phone, bevel=0.02)
    bl = bell((1.4, 0.6, 2.4), 0.55)
    ring = Pulse((1.4, 0.6, 2.35), 0.55, rot=(math.pi / 2, 0, 0), thick=0.025)
    cloud = Cloud((2.0, 1.2, 3.2), 0.7, "#aebbd2")
    checks = [check((-0.2, -0.7, 2.2), 0.7), check((1.5, -0.5, 1.7), 0.7), check((-0.5, -0.5, 2.5), 0.001)]
    p = palm((2.7, 0.4, 0), 0.8)

    def update(t):
        cloud.update(t)
        down = smooth01((t - 0.12) / 0.2) * (1 - smooth01((t - 0.9) / 0.08))
        lid.location.z = 1.95 - 1.15 * down
        lid.rotation_euler.y = -0.35 * (1 - down)
        bag.scale = (popping(t, 0.4, 0.12),) * 3
        arm.rotation_euler.y = -0.3 * (1 - down)
        karm.rotation_euler.y = 0.2 * math.sin(TAU * t * 3)
        checks[0].scale = (popping(t, 0.34) * 0.7,) * 3
        checks[1].scale = (popping(t, 0.56) * 0.7,) * 3
        loud = pulse(t, 0.8, 0.15)
        ring.update(t, 4, 0.2 + 0.8 * loud)
        bl.rotation_euler.y = (0.1 + 0.3 * loud) * math.sin(TAU * t * 12)
        sway(p, t)

    return ((0.2, 0.0, 1.15), 7.4, 24, -6), update


SCENES = {
    # nombre: (constructor, ancho, alto, cuadros a 24 fps)
    "hero": (scene_hero, 1280, 800, 192),
    "ciudadano": (scene_ciudadano, 800, 600, 120),
    "autoridad": (scene_autoridad, 800, 600, 120),
    "plan": (scene_plan, 800, 600, 120),
    "impacto": (scene_impacto, 800, 600, 120),
    "nino2027": (scene_nino2027, 800, 600, 120),
    "modelo": (scene_modelo, 800, 600, 96),
    # secciones del panel de autoridad
    "riesgo_alto": (make_riesgo("alto"), 600, 400, 96),
    "riesgo_medio": (make_riesgo("medio"), 600, 400, 96),
    "riesgo_bajo": (make_riesgo("bajo"), 600, 400, 96),
    "casos": (scene_casos, 600, 400, 96),
    "accion": (scene_accion, 600, 400, 96),
    "simulador": (scene_simulador, 800, 600, 120),
    "lluvias": (scene_lluvias, 800, 600, 120),
    "establecimientos": (scene_establecimientos, 800, 600, 120),
    "analisis": (scene_analisis, 800, 600, 120),
    # página del ciudadano
    "eda": (scene_eda, 600, 400, 96),
    "lepto": (scene_lepto, 600, 400, 96),
    "dengue_casa": (scene_dengue_casa, 600, 400, 96),
    "ira": (scene_ira, 600, 400, 96),
    "calor": (scene_calor, 600, 400, 96),
    "alertas": (scene_alertas, 600, 400, 96),
    "comunidad": (scene_comunidad, 600, 400, 96),
    "asistente": (scene_asistente, 600, 400, 96),
    # página de alimentos y suministros
    "agua_red": (scene_agua_red, 600, 400, 96),
    "suministros": (scene_suministros, 600, 400, 120),
    "ajuste": (scene_ajuste, 600, 400, 96),
    "cult_arroz": (scene_arroz, 600, 400, 96),
    "cult_mango": (scene_mango, 600, 400, 96),
    "cult_banano": (scene_banano, 600, 400, 96),
    "cult_frutales": (scene_frutales, 600, 400, 96),
    "cult_transporte": (scene_transporte, 600, 400, 120),
    "cult_poblacion": (scene_poblacion, 600, 400, 96),
    "cult_agroexp": (scene_agroexp, 600, 400, 96),
    "desconocido": (scene_desconocido, 600, 400, 96),
    # «Qué viene en 2027» y «Cómo prepararnos»
    "cal_ahora": (scene_cal_ahora, 600, 400, 96),
    "cal_verano": (scene_cal_verano, 600, 400, 96),
    "cal_otono": (scene_cal_otono, 600, 400, 96),
    "mar_serie": (scene_mar_serie, 600, 400, 96),
    "noaa_enfen": (scene_noaa_enfen, 600, 400, 96),
    "escala": (scene_escala, 600, 400, 96),
    "techo": (scene_techo, 600, 400, 96),
    "mochila": (scene_mochila, 600, 400, 96),
    "salud": (scene_salud, 600, 400, 96),
    "limpieza": (scene_limpieza, 600, 400, 96),
    "preparacion": (scene_preparacion, 800, 600, 120),
}


# ---------------------------------------------------------------- render


def setup(width, height, camera, scale):
    sc = bpy.context.scene
    try:
        sc.render.engine = "BLENDER_EEVEE"
    except TypeError:
        sc.render.engine = "BLENDER_EEVEE_NEXT"
    sc.render.resolution_x, sc.render.resolution_y = width, height
    sc.render.resolution_percentage = scale
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.view_settings.view_transform = "Standard"
    ee = sc.eevee
    for attr, val in (("taa_render_samples", 32), ("use_raytracing", True), ("use_shadows", True), ("shadow_ray_count", 2), ("shadow_step_count", 8)):
        if hasattr(ee, attr):
            setattr(ee, attr, val)
    world = bpy.data.worlds.new("cielo")
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = hexc("#cfe2ff")
    bg.inputs["Strength"].default_value = 0.62
    for name, energy, color, rot, angle in (("sol", 2.6, "#fff0d8", (math.radians(42), math.radians(-28), 0), 12),
                                            ("relleno", 0.7, "#bcd6ff", (math.radians(55), math.radians(48), 0), 40)):
        li = bpy.data.lights.new(name, "SUN")
        li.energy = energy
        li.color = hexc(color)[:3]
        li.angle = math.radians(angle)
        if name == "relleno":
            li.use_shadow = False
        o = link(bpy.data.objects.new(name, li))
        o.rotation_euler = rot
    target, ortho, elev, azim = camera
    cam = bpy.data.cameras.new("camara")
    cam.type = "ORTHO"
    cam.ortho_scale = ortho
    o = link(bpy.data.objects.new("camara", cam))
    e, a = math.radians(elev), math.radians(azim)
    d = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
    o.location = Vector(target) + d * 30
    o.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    sc.camera = o


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    name, out = argv[0], argv[1]
    opts = dict(zip(argv[2::2], argv[3::2]))
    builder, w, h, total = SCENES[name]
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    camera, update = builder()
    setup(w, h, camera, int(opts.get("--escala", 100)))
    frames = [int(x) for x in opts["--frames"].split(",")] if "--frames" in opts else range(total)
    for f in frames:
        update(f / total)
        bpy.context.scene.render.filepath = f"{out}/{name}_{f:04d}.png"
        bpy.ops.render.render(write_still=True)
    print(f"LISTO {name}: {len(list(frames))} cuadros")


main()
