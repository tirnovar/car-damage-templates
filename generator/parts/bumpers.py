"""Bumpers, grille and number plates."""
import math

from parts.body_shell import (JH, LIGHT_J, LOW_F, NJ, NL, VENT_J, _decal, _lifted, closed_mesh, lerp, linspace, merge, mirrored,
                              surf_lamp, surf_patch, surf_slab)

PLATE_W, PLATE_H = 0.52, 0.11


def classify(c, d):
    f, i = c["face"], d.i
    if f == "cap":
        if c["l"] == NL - 1 and c["j"] >= JH:
            return None                      # fender / quarter panel wraps over the lights
        if c["end"] == "front":
            if c["l"] >= d.hl_hi and c["j"] >= LIGHT_J:      # above a low headlight: the hood, and the fender at the corner
                return None if c["j"] >= JH else "hood" if d.hood_l is not None else "front_bumper"
            grille = c["j"] < d.grille_j and d.grille_l[0] <= c["l"] < d.grille_l[1]
            if d.hood_l is not None and not grille and c["j"] < LIGHT_J and c["l"] >= d.hood_l:
                return "hood"                # the hood comes down between the headlights
            return "front_grille" if grille else "front_bumper"
        return "rear_bumper" if c["l"] < d.rb_l else None
    if f == "side":
        if c["i"] < i["fa0"] and c["l"] < d.hl_side:
            return "front_bumper"
        if c["i"] >= i["ra1"] and c["l"] < d.rb_l:
            return "rear_bumper"
    elif f == "floor":
        return "front_bumper" if c["i"] < i["fa0"] else "rear_bumper" if c["i"] >= i["ra1"] else None
    elif f in ("fan", "liner"):
        if c["which"] == "f" and c["part"] == "lead" and c["l"] < d.hl_side:
            return "front_bumper"
        if c["which"] == "r" and c["part"] == "trail" and c["l"] < d.rb_l:
            return "rear_bumper"
    return None


def pockets(c, d, name):
    """Openings sunk into the front bumper skin and its raised lower lip."""
    f, l, j = c["face"], c.get("l"), c.get("j", 0)
    hole = dict(recess=(0.03, 0.006, "black"), skin=False, tint="black")
    if name == "front_bumper":
        if l == 0 and (f in ("cap", "side") or (f == "fan" and c["part"] == "lead")):
            return dict(recess=(-0.016, 0.004, "black"))
        if f == "cap" and d.intake_rows[0] <= l < d.intake_rows[1] and (j < d.intake_j or (d.corner_pockets and VENT_J[0] <= j < VENT_J[1])):
            return hole                      # centre intake (and corner pockets on the face, if it stops short of them)
        v = d.vent
        if v and f == "side" and d.i[v[0]] <= c["i"] < d.i[v[1]] and v[2] <= l < v[3]:
            return hole                      # vent wrapped round the corner
        if f == "cap" and any(r == l and a <= j < b for r, a, b in d.body_cells):
            return dict(tint="body")         # painted bar or rim on an otherwise unpainted bumper
        if f == "side" and any(r == l and c["i"] < d.i[st] for r, st in d.p.get("shape", {}).get("bumper_body_side", ())):
            return dict(tint="body")         # the painted bar carries on round the corner: [row, back to this station]
    return None


def _plate(d, front, z0):
    """Flat plate standing proud of the bowed face: white face, black edge, blue band at the reader's left."""
    out = -1.0 if front else 1.0
    # upright plate in front of the most prominent point of the face behind it
    xs = [d.cap_xyz(front, y, z)[0] for y in linspace(0.0, PLATE_W / 2, 5) for z in linspace(z0, z0 + PLATE_H, 7)]
    x0 = (min(xs) if front else max(xs)) + out * 0.004
    verts = []
    for off in (0.008, -0.02):
        for y, z in ((PLATE_W / 2, z0), (-PLATE_W / 2, z0), (-PLATE_W / 2, z0 + PLATE_H), (PLATE_W / 2, z0 + PLATE_H)):
            verts.append((x0 + out * off, y, z))
    faces = [[0, 1, 2, 3], [4, 5, 6, 7]] + [[k, (k + 1) % 4, 4 + (k + 1) % 4, 4 + k] for k in range(4)]
    plate = closed_mesh(verts, faces, ["white"] + ["black"] * 5, convex=True)
    ya = out * PLATE_W / 2                   # reader's left: car's right at the front, car's left at the rear
    yb = ya - out * 0.045
    band = [(x0 + out * 0.0095, y, z) for y, z in ((ya, z0), (yb, z0), (yb, z0 + PLATE_H), (ya, z0 + PLATE_H))]
    f = [0, 1, 2, 3]
    (ax, ay, az), (bx, by, bz), (cx, cy, cz) = band[0], band[1], band[2]
    if ((by - ay) * (cz - az) - (bz - az) * (cy - ay)) * out < 0:    # the band must face away from the car
        f = f[::-1]
    return merge(plate, {"verts": [list(v) for v in band], "faces": [f], "skin": [False], "tint": ["blue"]})


def plates(d):
    sh = d.p.get("shape", {})
    # lower edge of the front plate: traced, or just below the grille
    front_z = sh.get("front_plate_z", d.cap_z(True, d.grille_l[0]) - PLATE_H - sh.get("front_plate", 0.02))
    return {"front_plate": _plate(d, True, front_z), "rear_plate": _plate(d, False, d.plate_rz)}


def _outline(half, n=6):
    """Closed smooth curve through the points of its right half (top centre round to bottom centre), mirrored for the left:
    a Catmull-Rom spline, n points per span."""
    pts = [tuple(q) for q in half] + [(-y, z) for y, z in half[-2:0:-1]]
    out, m = [], len(pts)
    for k in range(m):
        p0, p1, p2, p3 = pts[k - 1], pts[k], pts[(k + 1) % m], pts[(k + 2) % m]
        for t in (e / n for e in range(n)):
            out.append(tuple(0.5 * (2 * p1[c] + (p2[c] - p0[c]) * t + (2 * p0[c] - 5 * p1[c] + 4 * p2[c] - p3[c]) * t * t
                                    + (3 * p1[c] - p0[c] - 3 * p2[c] + p3[c]) * t ** 3) for c in (0, 1)))
    return out


def _smooth_opening(d, half, tint):
    """An opening with a smooth outline, whatever the grid: a dark panel on the bumper's surface covers the sunk pocket,
    whose rim is the grid's polygon, and straight horizontal bars cut off by the outline run across it. The panel is a
    stack of narrow horizontal strips, one per height of the outline, so it follows the bowed, rolled face closely:
    coarse faces would sag under the bumper's skin and let the paint show through."""
    def cap(y, z):
        return d.cap_xyz(True, y, z)

    out = _outline(half)
    rows = sorted({(round(z, 4), round(abs(y), 4)) for y, z in out}, reverse=True)       # (height, half width), top down
    rows = [r for k, r in enumerate(rows) if k == 0 or rows[k - 1][0] - r[0] > 1e-4]
    m = 17
    verts = [_lifted(d, cap, a * (2 * e / (m - 1) - 1), z, 0.004) for z, a in rows for e in range(m)]
    faces = [[k * m + e, k * m + e + 1, (k + 1) * m + e + 1, (k + 1) * m + e] for k in range(len(rows) - 1) for e in range(m - 1)]
    parts = [_decal(d, verts, faces, "black")]
    zs = [z for z, _ in rows]
    bars = max(3, round((zs[0] - zs[-1]) / 0.034))
    for z in linspace(zs[-1], zs[0], bars + 1)[1:-1]:
        a = max(abs(p[0] + (q[0] - p[0]) * (z - p[1]) / (q[1] - p[1])) for p, q in zip(out, out[1:] + out[:1]) if (p[1] - z) * (q[1] - z) < 0)
        parts.append(surf_slab(d, cap, linspace(-a + 0.012, a - 0.012, 17), [z - 0.004, z + 0.004], 0.004, 0.009, tint))
    return merge(*parts)


def _grille(d):
    """Dark slats set back into the opening and a thin bright frame round its rim."""
    def cap(y, z):
        return d.cap_xyz(True, y, z)

    def edge(z):
        return d.cap_y(True, d.grille_j, z)

    def top(y):                              # the hood edge, when the grille runs all the way up
        return d.cap_z(True, d.grille_l[1], y)

    sh = d.p.get("shape", {})
    z0, z1 = d.cap_z(True, d.grille_l[0]), top(0.0)
    half, parts = max(edge(z) for z in linspace(z0, z1, 9)), []
    if "grille_outline" in sh:               # [[y, z], ...]: right half of a smooth outline, top centre round to bottom centre
        return _smooth_opening(d, sh["grille_outline"], sh.get("slat_tint", "housing"))
    if d.slats == "h":
        n = max(2, round((z1 - z0) / 0.022))
        parts = [surf_patch(d, lambda a, v: cap(a * (edge(v) - 0.012), v), linspace(-1, 1, 13), [z - 0.003, z + 0.003], -0.014,
                            sh.get("slat_tint", "housing"))
                 for z in linspace(z0, z1, n + 1)[1:-1]]
    elif d.slats == "bars":                  # a few broad bright bars across a dark opening
        n = sh.get("grille_bars", 2)
        parts = [surf_slab(d, lambda a, v: cap(a * (edge(v) - 0.008), v), linspace(-1, 1, 13), [z - 0.011, z + 0.011], -0.02, -0.004,
                           sh.get("slat_tint", "chrome"))
                 for z in linspace(z0, z1, 2 * n + 1)[1::2]]
    else:                                    # vertical slats, single or in pairs
        # pairs sit on an upright face and catch the light head-on, so they are thinner and darker than single slats
        offs, wd, tint = ((-0.012, 0.012), 0.002, "lens_dark") if d.slats == "vv" else ((0.0,), 0.003, "housing")
        for a in linspace(-0.94, 0.94, 11 if d.slats == "vv" else 23):
            for o in offs:
                y = a * half + o             # parallel slats, each cut off where it meets the outline
                zs = [z for z in linspace(z0 + 0.008, z1 - 0.018, 9) if edge(z) - 0.014 > abs(y)]
                if len(zs) > 1:
                    parts.append(surf_patch(d, cap, [y - wd, y + wd], zs, -0.02 if d.slats == "vv" else -0.014, tint))
    fr = min(0.011, (z1 - z0) / 6)           # frame width
    ye = edge(z1 - 0.01) - 0.003
    if not sh.get("grille_frame", True):     # plain opening: no bright frame
        return merge(*parts)
    parts.append(surf_patch(d, lambda a, t: cap(a * ye, top(abs(a) * ye) - t), linspace(-1, 1, 13), [0.003, 0.003 + fr], 0.002, "chrome"))
    parts.append(surf_patch(d, lambda a, v: cap(a * (edge(v) - 0.003), v), linspace(-1, 1, 13), [z0 + 0.003, z0 + 0.003 + fr], 0.002, "chrome"))
    for s in (1, -1):
        parts.append(surf_patch(d, lambda u, v: cap(s * (edge(v) - 0.003 - fr * u), v), [0, 1], linspace(z0 + 0.003, z1 - 0.006, 9), 0.002, "chrome"))
    return merge(*parts)


def _face_zone(d, z):
    """Zone of the middle of the front face at height z."""
    l = max([k for k in range(NL) if d.cap_z(True, k) <= z] or [0])
    if d.grille_l[0] <= l < d.grille_l[1]:
        return "front_grille"
    return "hood" if d.hood_l is not None and l >= d.hood_l else "front_bumper"


def _badge(d, z, a, b, rim=0.005, disc=0.007, skirt=0.0, n=20):
    """Neutral badge in place of the maker's emblem: a bright oval rim round a dark disc, no logo. rim and disc are their
    heights above the face; skirt closes the gap down to a grille that sits back behind the badge."""
    def cap(y, v):
        return d.cap_xyz(True, y, v)

    parts = []
    if skirt:
        ring = [_lifted(d, cap, a * math.cos(2 * math.pi * e / n), z + b * math.sin(2 * math.pi * e / n), up) for up in (rim, rim - skirt) for e in range(n)]
        parts.append(_decal(d, ring, [[e, (e + 1) % n, n + (e + 1) % n, n + e] for e in range(n)], "black"))
    for k, lift, tint in ((1.0, rim, "chrome"), (0.78, disc, "housing")):
        ring = [_lifted(d, cap, k * a * math.cos(2 * math.pi * e / n), z + k * b * math.sin(2 * math.pi * e / n), lift) for e in range(n)]
        parts.append(_decal(d, ring + [_lifted(d, cap, 0.0, z, lift)], [[e, (e + 1) % n, n] for e in range(n)], tint))
    return merge(*parts)


def _front(d):
    """Slats across the lower intake; a fog lamp and a bright L-shaped line in each corner vent."""
    def cap(y, z):
        return d.cap_xyz(True, y, z)

    lo, hi = d.intake_rows
    z0, z1 = d.cap_z(True, lo), d.cap_z(True, hi)
    zm = (z0 + z1) / 2
    low = lo <= d.low_l                      # which column layout the intake rows use
    half = (d.w(0.0, zm) if d.intake_j >= NJ else d.cap_y(True, d.intake_j, zm, low)) - 0.016
    # slats: [how many, half height, colour]; thin dark ones by default
    n, th, tint = d.p.get("shape", {}).get("intake_slats", (max(2, round((z1 - z0) / 0.045)) - 1, 0.004, "housing"))
    parts = [surf_patch(d, lambda a, v: cap(a * half, v), linspace(-1, 1, 13), [z - th, z + th], -0.014, tint)
             for z in linspace(z0, z1, n + 2)[1:-1]] if hi > lo else []
    v = d.vent
    if v:
        xa, xb = d.xs[d.i[v[0]]], d.xs[d.i[v[1]]]
        xm = lerp(xa, xb, 0.45)

        def low(x, dz):                      # dz up from the vent's lower edge
            return d.side_xyz(x, d.lz(v[2], x) + dz)

        tall = d.lz(v[3], xm) - d.lz(v[2], xm)
        left = [surf_lamp(d, low, xm, 0.5 * tall, min(0.02, 0.5 * tall - 0.02), -0.03, -0.014, "black", "lens_dark", 12)]
        if xa > 0.0:                         # a vent of its own gets the bright L-shaped line
            left += [surf_slab(d, low, linspace(xa + 0.012, xb - 0.012, 5), [0.014, 0.022], -0.03, -0.014, "chrome"),
                     surf_slab(d, low, [xa + 0.012, xa + 0.02], linspace(0.014, 0.7 * tall, 3), -0.03, -0.014, "chrome")]
        left = merge(*left)
        parts += [left, mirrored(left)]
    elif d.corner_pockets and d.intake_j <= VENT_J[0]:            # fog lamps in the pockets beside the intake
        ys = [d.cap_y(True, j, zm, low) for j in VENT_J]
        r = min(0.02, (z1 - z0) / 2 - 0.022)
        parts += [surf_lamp(d, cap, s * sum(ys) / 2, zm, r, -0.03, -0.014, "black", "lens_dark", 12) for s in (1, -1)]
    return merge(*parts)


def _rear(d):
    """Sharp body-colour rib round the bumper and a slim reflector wrapped round each corner."""
    def cap(y, z):
        return d.cap_xyz(False, y, z)

    zr = (d.cap_z(False, d.rb_l - 1) + d.cap_z(False, d.rb_l)) / 2
    yo = d.w(d.L, zr)
    x0 = d.xs[d.i["ra1"]] + 0.05
    xr = [d.L - 0.006] + [x for x in reversed(d.xs) if x0 + 0.03 < x < d.L - 0.02] + [x0]   # the stations follow the corner
    parts = []
    if d.p.get("shape", {}).get("rear_rib", True):
        rib = surf_slab(d, lambda x, v: d.side_xyz(x, zr + v), xr, [-0.011, 0.011], -0.002, 0.007, None)
        parts = [surf_slab(d, cap, linspace(-yo + 0.006, yo - 0.006, 13), [zr - 0.011, zr + 0.011], -0.002, 0.007, None), rib, mirrored(rib)]
    zf = d.p.get("shape", {}).get("reflector_z", d.cap_z(False, 2) - 0.045)
    wz = d.w(d.L, zf)
    refl = surf_slab(d, lambda x, v: d.side_xyz(x, zf + v), linspace(d.L - 0.006, d.L - 0.15, 4), [0.0, 0.03], -0.002, 0.004, "red")
    parts += [refl, mirrored(refl)]
    parts += [surf_slab(d, cap, linspace(s * 0.66 * wz, s * (wz - 0.008), 4), [zf, zf + 0.03], -0.002, 0.004, "red") for s in (1, -1)]
    return merge(*parts)


def details(d):
    sh = d.p.get("shape", {})
    out = {"front_grille": _grille(d), "front_bumper": _front(d), "rear_bumper": _rear(d)}
    extra = []
    if "badge" in sh:                        # [height of its centre, half width, half height]
        z, a, b, *more = sh["badge"]          # optional: rim height, disc height, skirt depth
        extra.append((_face_zone(d, z), _badge(d, z, a, b, *more)))
    if "hood_seam_z" in sh:                  # shut line of a hood that ends part way down the face
        z = sh["hood_seam_z"]
        ye = d.cap_y(True, LIGHT_J, z) - 0.004
        extra.append((_face_zone(d, z), surf_patch(d, lambda y, v: d.cap_xyz(True, y, v), linspace(-ye, ye, 13), [z - 0.004, z + 0.004], 0.002, "gap")))
    for zone, mesh in extra:
        out[zone] = merge(out[zone], mesh) if zone in out else mesh
    return out
