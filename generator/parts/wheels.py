"""Wheels: tyre and five-spoke rim as one lathe profile per wheel, brake and hub hardware added on top."""
import math

from parts.body_shell import closed_mesh, merge, mirrored

SEGMENTS = 50         # five double spokes of ten segments each
PER = 10
IN = (2, 5, 6, 7, 8, 9)   # vertices of each period that are pushed in: the slot of the double spoke and the window
RIM_BANDS = 7         # profile bands that belong to the rim; the rest is tyre
WINDOW = 0.05         # depth of the openings between the spokes
FINE = 1


def _lathe(profile, xc, zc, y_out):
    """Revolve (radius, depth inward from the outer face, window depth, window tint) around the axle."""
    verts, rings = [], []
    for e, (r, depth, recess, _) in enumerate(profile):
        seg = SEGMENTS
        if r == 0:
            rings.append([len(verts)] * seg)
            verts.append((xc, y_out - depth, zc))
        else:
            rings.append(list(range(len(verts), len(verts) + seg)))
            # four of every six vertices are pushed in: the windows between the spokes
            verts += [(xc + r * math.cos(2 * math.pi * k / seg), y_out - depth - recess * (k * SEGMENTS // seg % PER in IN),
                       zc + r * math.sin(2 * math.pi * k / seg)) for k in range(seg)]
    faces, tint = [], []
    for band, (a, b) in enumerate(zip(rings, rings[1:])):
        m = len(b) // len(a)                 # 1, or FINE where the rim meets the tyre
        for k in range(len(a)):
            n = (k + 1) % len(a)
            f = [a[k], a[n]] + [b[(m * k + j) % len(b)] for j in range(m, -1, -1)]
            faces.append([v for j, v in enumerate(f) if v not in f[:j]])
            window = profile[band][2] and profile[band + 1][2] and k % PER in IN and n % PER in IN
            tint.append(profile[band][3] if window else "rim" if band < RIM_BANDS else None)   # None: tyre black
    return closed_mesh(verts, faces, tint)


def _prism(xc, zc, y0, y1, pts, tint):
    """Block between the lateral planes y0 (hidden base) and y1, over the (radius, angle) outline pts."""
    ring = [(xc + r * math.cos(a), zc + r * math.sin(a)) for r, a in pts]
    n = len(ring)
    verts = [(x, y, z) for y in (y0, y1) for x, z in ring]
    faces = [list(range(n)), list(range(n, 2 * n))] + [[k, (k + 1) % n, n + (k + 1) % n, n + k] for k in range(n)]
    return closed_mesh(verts, faces, tint, skin=False, convex=True)


def _hardware(xc, zc, y_hub, r_hub):
    """Centre cap."""
    return _prism(xc, zc, y_hub - 0.004, y_hub + 0.006, [(0.5 * r_hub, 2 * math.pi * k / 16) for k in range(16)], "disc")


def build(d):
    R, tw = d.R, 0.33 * d.p["wheel_diameter"]
    rim = 0.74 * R
    r_hub, r_in, r_disc, r_out = 0.06, 0.085, 0.80 * (rim - 0.02), rim - 0.02
    # the window floor is the brake disc out to r_disc, then the dark inside of the rim barrel
    profile = [(0, 0.030, 0, None), (r_hub, 0.030, 0, None), (r_in, 0.034, WINDOW, "steel"), (r_disc, 0.026, WINDOW, "black"),
               (r_out, 0.022, WINDOW + 0.012, None), (rim - 0.014, 0.016, 0, None), (rim - 0.004, 0.004, 0, None),   # rim collar
               (rim, 0.010, 0, None), (rim + 0.012, 0.012, 0, None), (0.5 * (rim + R), 0.002, 0, None),              # bead, sidewall bulge
               (R - 0.022, 0.008, 0, None), (R - 0.005, 0.022, 0, None), (R, 0.042, 0, None),                        # shoulder, tread
               (R, tw - 0.042, 0, None), (R - 0.022, tw - 0.008, 0, None), (0, tw - 0.008, 0, None)]   # plain inner side: never seen
    out = {}
    for name, xc in (("wheel_front", d.xf), ("wheel_rear", d.xr)):
        y_out = d.w(xc, R) - 0.025
        left = merge(_lathe(profile, xc, R, y_out),
                     _hardware(xc, R, y_out - 0.030, r_hub))
        out[name + "_left"], out[name + "_right"] = left, mirrored(left)
    return out
