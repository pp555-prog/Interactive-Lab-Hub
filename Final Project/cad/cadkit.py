"""Shared CAD helpers (millimetres), taken from Lab 5's enclosure.py.

manifold3d builds the solids, trimesh writes STL, and a small depth-buffered
renderer draws previews with matplotlib (no OpenGL needed).
"""
import math

import numpy as np
import trimesh
from manifold3d import Manifold


def box(x, y, z, sx, sy, sz):
    return Manifold.cube([sx, sy, sz]).translate([x, y, z])


def cyl_z(x, y, z, r, h, n=48):
    """Cylinder along +z starting at (x, y, z)."""
    return Manifold.cylinder(h, r, r, n).translate([x, y, z])


def cyl_y(x, y, z, r, h, n=48):
    """Cylinder along +y starting at (x, y, z)."""
    return Manifold.cylinder(h, r, r, n).rotate([-90, 0, 0]).translate([x, y, z])


def rounded_box(x, y, z, sx, sy, sz, r, n=32):
    """Box with rounded vertical edges."""
    pts = []
    for cx, cy, a0 in [(sx - r, r, -90), (sx - r, sy - r, 0), (r, sy - r, 90), (r, r, 180)]:
        for k in range(n // 4 + 1):
            a = math.radians(a0 + 90 * k / (n // 4))
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    from manifold3d import CrossSection
    return CrossSection([pts]).extrude(sz).translate([x, y, z])


def to_trimesh(m):
    mesh = m.to_mesh()
    return trimesh.Trimesh(vertices=np.asarray(mesh.vert_properties)[:, :3], faces=np.asarray(mesh.tri_verts))


def rasterize(parts, elev, azim, size=(900, 700)):
    """Tiny depth-buffered renderer (orthographic, Lambert shading). parts: [(trimesh, rgb)]."""
    e, a = math.radians(elev), math.radians(azim)
    # camera looks along -view; screen axes right/up
    view = np.array([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])
    right = np.cross([0, 0, 1], view); right /= np.linalg.norm(right)
    up = np.cross(view, right)
    allv = np.vstack([tm.vertices for tm, _ in parts])
    sx, sy = allv @ right, allv @ up
    w, h = size
    scale = 0.9 * min(w / (sx.max() - sx.min()), h / (sy.max() - sy.min()))
    ox, oy = (sx.max() + sx.min()) / 2, (sy.max() + sy.min()) / 2
    img = np.ones((h, w, 3))
    depth = np.full((h, w), -np.inf)
    light = view * 0.6 + np.array([0.3, -0.5, 0.6]); light /= np.linalg.norm(light)
    for tm, rgb in parts:
        v = tm.vertices
        px = (v @ right - ox) * scale + w / 2
        py = h / 2 - (v @ up - oy) * scale
        pz = v @ view
        normals = tm.face_normals
        for f, n in zip(tm.faces, normals):
            if n @ view <= 0:                       # back face
                continue
            x, y, z = px[f], py[f], pz[f]
            x0, x1 = max(int(x.min()), 0), min(int(x.max()) + 1, w)
            y0, y1 = max(int(y.min()), 0), min(int(y.max()) + 1, h)
            if x0 >= x1 or y0 >= y1:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
            d = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
            if abs(d) < 1e-9:
                continue
            l0 = ((y[1] - y[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - y[2])) / d
            l1 = ((y[2] - y[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - y[2])) / d
            l2 = 1 - l0 - l1
            inside = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
            zz = l0 * z[0] + l1 * z[1] + l2 * z[2]
            region = depth[y0:y1, x0:x1]
            hit = inside & (zz > region)
            region[hit] = zz[hit]
            k = 0.35 + 0.65 * max(0.0, float(n @ light))
            img[y0:y1, x0:x1][hit] = np.array(rgb) * k
    return img


def render(parts, path, views, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, len(views), figsize=(6.5 * len(views), 5.5))
    for ax, (elev, azim, label) in zip(np.atleast_1d(axs), views):
        ax.imshow(rasterize(parts, elev, azim))
        ax.set_title(label)
        ax.axis("off")
    fig.suptitle(title)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


