"""Model small metric fasteners to (nominal) dimensions and render them as icons.

render(item) -> cropped RGBA image with transparent background. Proportions follow the real gauge and
length, so an M2 x 12 looks longer than an M2 x 6.
"""
import math

import numpy as np
import pyvista as pv
from manifold3d import CrossSection, Manifold
from PIL import Image

SEG = 72
PITCH = {2: 0.4, 2.5: 0.45, 3: 0.5, 4: 0.7, 5: 0.8, 6: 1.0, 8: 1.25}
PAN = {2: (4.0, 1.6), 2.5: (5.0, 2.0), 3: (5.6, 2.3)}  # head diameter, height
SOCKET = {3: (5.5, 3.0, 2.5), 4: (7.0, 4.0, 3.0), 5: (8.5, 5.0, 4.0), 6: (10.0, 6.0, 5.0)}  # head diameter, height, hex key size
NUT = {2: (4.0, 1.6), 2.5: (5.0, 2.0), 3: (5.5, 2.4), 4: (7.0, 3.2), 5: (8.0, 4.7), 6: (10.0, 5.2), 8: (13.0, 6.8)}  # across flats, height
WASHER = {2: (5.0, 0.4), 2.5: (6.0, 0.5), 3: (7.0, 0.5), 4: (9.0, 0.8), 5: (10.0, 1.0), 6: (12.0, 1.6), 8: (16.0, 1.6)}  # OD, thickness
STANDOFF_HEX = {2: 3.2, 2.5: 5.0}  # across flats
INSERT = {2: (3.2, 2.8), 2.5: (3.5, 3.15), 3: (4.2, 3.75)}  # knurl OD, pilot OD

COLORS = {
    "": "#c9ccd1", "steel": "#c9ccd1", "brass": "#e0b445",
    "black steel": "#5b5e64", "black nylon": "#4a4b4e", "white nylon": "#f1eee2",
}


def cyl(d, h, z=0.0, d2=None):
    return Manifold.cylinder(h, d / 2, (d if d2 is None else d2) / 2, SEG).translate((0, 0, z))


def hexagon(flats, h, z=0.0):
    return Manifold.cylinder(h, flats / math.sqrt(3), -1, 6).translate((0, 0, z))


def thread(d, length, z=0.0):
    """Single-start thread: an off-centre circle extruded with one twist per pitch.

    Pitch is exaggerated 1.5x so threads still read at label size.
    """
    p = PITCH[d] * 1.5
    depth = 0.6 * p
    turns = length / p
    cs = CrossSection.circle((d - depth) / 2, 48).translate((depth / 2, 0))
    return cs.extrude(length, max(1, int(turns * 24)), 360 * turns).translate((0, 0, z))


def revolve(pts):
    return CrossSection([pts]).revolve(SEG)


def screw(d, length, head):
    """Head on top (+z), shank down to z = -length."""
    shank = thread(d, length + 0.2, -length) ^ (cyl(d + 1, length + 1, -length + 0.4) + cyl(d * 0.7, 0.4, -length, d + 0.2))
    if head == "socket":
        dk, k, key = SOCKET[d]
        body = cyl(dk, k - 0.3) + cyl(dk, 0.3, k - 0.3, dk - 0.6)
        return shank + (body - hexagon(key, k, k * 0.45))
    dk, k = PAN[d]
    r, edge = dk / 2, k * 0.35
    arc = [(r * math.cos(a), edge + (k - edge) * math.sin(a)) for a in np.linspace(0, math.pi / 2, 16)]
    body = revolve([(0, 0), (r * 0.96, 0)] + arc[:-1] + [(0, k)])
    w, s = dk * 0.13, dk * 0.56
    bar = Manifold.cube((s, w, k), True)
    cross = (bar + bar.rotate((0, 0, 90))).translate((0, 0, k * 0.95))
    return shank + (body - cross - cyl(0.1, k * 0.7, k * 0.3, dk * 0.42))


def hex_body(flats, h, chamfer=True):
    b = hexagon(flats, h)
    if chamfer:
        corner = 2 * flats / math.sqrt(3)
        c = (corner - flats) / 2 * 0.55
        b = b ^ (cyl(flats * 1.0, c, 0, corner) + cyl(corner, h - 2 * c, c) + cyl(corner, c, h - c, flats))
    return b


def nut(d):
    flats, h = NUT[d]
    return hex_body(flats, h) - thread(d, h + 1, -0.5) - cyl(d * 1.15, 0.25, h - 0.25, d * 1.25)


def washer(d):
    od, t = WASHER[d]
    return cyl(od, t) - cyl(d * 1.1, t + 1, -0.5)


def standoff(d, body, male):
    """Female hole on top; male stud (if any) points down."""
    b = hex_body(STANDOFF_HEX[d], body)
    b -= thread(d, min(body - 1, 5) + 1, body - min(body - 1, 5))
    b -= cyl(d, 0.3, body - 0.29, d * 1.2)
    if male:
        b += thread(d, male + 0.2, -male) ^ (cyl(d + 1, male, -male + 0.35) + cyl(d * 0.7, 0.35, -male, d + 0.2))
    return b


def knurl(od, h, z, direction):
    n, depth = 18, od * 0.07
    a = np.linspace(0, 2 * math.pi, n * 8, endpoint=False)
    r = od / 2 - depth * (0.5 - 0.5 * np.cos(a * n))
    cs = CrossSection([np.c_[r * np.cos(a), r * np.sin(a)]])
    return cs.extrude(h, 24, direction * math.degrees(h / (od / 2)) * 0.9).translate((0, 0, z))


def insert(d, length):
    od, pilot = INSERT[d]
    lip, foot = length * 0.08, length * 0.16
    bands = 1 if length <= 2.5 else 2
    gap = length * 0.09
    bh = (length - lip - foot - gap * (bands - 1)) / bands
    b = cyl(pilot * 0.97, length)
    for i in range(bands):
        b += knurl(od, bh, foot + i * (bh + gap), 1 if i % 2 else -1)
    return b - thread(d, length + 1, -0.5) - cyl(d, 0.35, length - 0.34, d * 1.2)


def misc():
    """A little heap: screw, nut, washer."""
    s = screw(3, 9, "pan").rotate((0, 90, 0)).rotate((0, 0, 20)).translate((3, 4.5, 2.8))
    return [(s, "steel"), (nut(3).translate((-3.2, -2.6, 0)), "brass"), (washer(3).translate((4.6, -2.8, 0)), "black steel")]


def _mm(text):
    if "+" in text:  # open-ended, e.g. "24+ mm": draw something a bit longer
        return float(text.split("+")[0]) * 1.25
    return float(text.replace("mm", ""))


def build(item):
    """item: dict with category, subcat, style, gauge, length. Returns [(solid, material)], view."""
    cat, sub, style = item["category"], item["subcat"], item["style"]
    if cat == "misc":
        return misc(), "flat"
    d = float(item["gauge"].lstrip("M"))
    if cat == "machine screw":
        return [(screw(d, _mm(item["length"]), "pan" if sub == "pan head" else "socket"), style)], "long"
    if cat == "nut":
        return [(nut(d), style)], "flat"
    if cat == "washer":
        return [(washer(d), style or ("white nylon" if "nylon" in sub else ""))], "flat"
    if cat == "standoff":
        body, _, male = item["length"].replace("mm", "").partition("+")
        return [(standoff(d, float(body), float(male or 0)), style)], "long"
    if cat == "heat set insert":
        return [(insert(d, _mm(item["length"])), style)], "long"
    raise ValueError(f"No model for {cat} / {sub}")


def render(item, px=1400):
    parts, view = build(item)
    pl = pv.Plotter(off_screen=True, window_size=(px, px), lighting="none")
    for solid, material in parts:
        m = solid.to_mesh()
        v = np.asarray(m.vert_properties, float)[:, :3]
        f = np.asarray(m.tri_verts)
        mesh = pv.PolyData(v, np.c_[np.full(len(f), 3), f])
        if view == "long":  # lay down along x with the top/head at the right, turned toward the viewer
            mesh = mesh.rotate_y(90)
        dark = material.startswith("black")
        pl.add_mesh(mesh, color=COLORS[material], smooth_shading=True, split_sharp_edges=True, feature_angle=35,
                    ambient=0.28, diffuse=0.75, specular=0.1 if "nylon" in material else 0.45, specular_power=18)
        edges = mesh.extract_feature_edges(40, boundary_edges=False, manifold_edges=False, non_manifold_edges=False)
        if edges.n_points:
            pl.add_mesh(edges, color="#111111", line_width=5 if not dark else 4, lighting=False)
        pl.add_silhouette(mesh, color="#111111", line_width=8)
    cam = (1.0, -1.35, 0.75) if view == "long" else (0.25, -1.0, 0.8)
    pl.camera_position = [cam, (0, 0, 0), (0, 0, 1)]
    pl.enable_parallel_projection()
    pl.reset_camera()
    for pos, power in (((0.2, -1, 2.2), 0.8), ((2.5, -0.6, 0.6), 0.45), ((-2, -2, 0.2), 0.3)):
        pl.add_light(pv.Light(position=pos, focal_point=(0, 0, 0), intensity=power, light_type="scene light"))
    pl.enable_anti_aliasing("ssaa")
    img = Image.fromarray(pl.screenshot(None, transparent_background=True, return_img=True))
    pl.close()
    return img.crop(img.getchannel("A").getbbox())
