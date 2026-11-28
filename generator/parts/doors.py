"""Doors (cells between the door gap lines) and the door mirrors."""
from parts.body_shell import JH, PILLAR, SILL_L, closed_mesh, lerp, linspace, merge, mirrored, surf_box, surf_patch


def classify(c, d):
    f, i = c["face"], d.i
    if f in ("fan", "liner"):
        # a rear door that reaches the wheel arch takes its leading edge; a van's sliding door ends ahead of it
        if d.door_r and i["d3"] > i["ra0"] and c["which"] == "r" and (
                (c["part"] == "lead" and c["l"] >= SILL_L) or (c["part"] == "top" and c["i"] < i["d3"])):
            return d.door_r
        # a front door that starts over the wheel arch takes the arch's trailing edge
        if d.i_door < i["fa1"] and c["which"] == "f" and (
                (c["part"] == "trail" and c["l"] >= SILL_L) or (c["part"] == "top" and c["i"] >= d.i_door)):
            return "door_front"
        return None
    if (f == "side" and c["l"] >= SILL_L) or (f == "top" and c["j"] >= JH):
        if d.i_door <= c["i"] < i["B"]:
            return "door_front"
        if i["B"] <= c["i"] < i["d3"]:
            return d.door_r
    return None


# Mirror housing section in (x, z), front of the car to the left: seven points round the shell,
# then the lower and upper edge of the glass, which sits back inside the rear rim.
SECTION = ((1.0, 0.8), (0.2, 1.0), (-0.75, 0.62), (-1.35, 0.0), (-0.75, -0.62), (0.2, -1.0), (1.0, -0.8), (1.0, -0.6), (1.0, 0.6))   # teardrop, pointed forward


def _housing(x, cz, rings, hz, shell=None):
    """Loft the section through rings of (y, x offset, scale, glass setback); hz is half the height of the housing,
    shell the palette colour of its outer skin (body colour by default)."""
    n = len(SECTION)
    verts, faces, tint = [], [], []
    for y, dx, k, back in rings:
        for e, (fx, fz) in enumerate(SECTION):
            verts.append((x + dx + k * 0.042 * fx - (back if e >= n - 2 else 0.0), y, cz + k * hz * fz))
    for r in range(len(rings) - 1):
        a, b = r * n, r * n + n
        glass = rings[r][3] and rings[r + 1][3]
        for e in range(n):
            faces.append([a + e, a + (e + 1) % n, b + (e + 1) % n, b + e])
            tint.append(shell if e < n - 3 else "mirror" if e == n - 2 and glass else "black")
    for r, flip in ((0, True), (len(rings) - 1, False)):
        c = len(verts)
        verts.append((x + rings[r][1], rings[r][0], cz))
        for e in range(n):
            f = [c, r * n + e, r * n + (e + 1) % n]
            faces.append(f[::-1] if flip else f)
            tint.append(shell)
    return closed_mesh(verts, faces, tint)


def _foot(x, y0, y1, z0, z1):
    """Arm from the door skin up into the underside of the housing."""
    v = [(x - 0.045, y0, z0), (x + 0.035, y0, z0), (x + 0.035, y0, z0 + 0.05), (x - 0.045, y0, z0 + 0.05),
         (x - 0.03, y1, z1), (x + 0.025, y1, z1), (x + 0.025, y1, z1 + 0.04), (x - 0.03, y1, z1 + 0.04)]
    return closed_mesh(v, [[0, 1, 2, 3], [4, 7, 6, 5]] + [[k, 4 + k, 4 + (k + 1) % 4, (k + 1) % 4] for k in range(4)], "black")


def mirrors(d):
    x = d.p.get("shape", {}).get("mirror_x", d.xA + PILLAR + 0.04)     # on the door, at the foot of the A pillar
    belt = d.h_eff(x)
    side = d.w(x, belt)
    tall = d.p.get("shape", {}).get("mirror_tall", 1.0)      # vans carry tall mirrors
    cz = belt + 0.07 * tall
    rings = ((side + 0.012, -0.01, 0.45, 0.0), (side + 0.04, 0.0, 0.85, 0.0), (side + 0.07, 0.0, 1.0, 0.008), (side + 0.17, 0.012, 0.9, 0.008), (side + 0.205, 0.03, 0.45, 0.0))
    sh = d.p.get("shape", {})
    if sh.get("mirror_box"):                 # vans: an upright slab instead of a pod
        rings = ((side + 0.03, -0.004, 0.82, 0.0), (side + 0.05, 0.0, 0.97, 0.0), (side + 0.07, 0.0, 1.0, 0.008), (side + 0.16, 0.006, 1.0, 0.008), (side + 0.185, 0.014, 0.86, 0.0))
    left = merge(_housing(x, cz, rings, 0.05 * tall, sh.get("mirror_tint")), _foot(x, side - 0.03, side + 0.03, belt + 0.0, cz - 0.045 * tall))
    return {"mirror_left": left, "mirror_right": mirrored(left)}


def details(d):
    """Door handles: a body-colour grip over a dark recess, just under the shoulder crease."""
    out = {}
    # the rear handle stays ahead of the wheel arch, where the door skin flares out
    spots = [("door_front", d.xs[d.i["B"]] - 0.07)]
    if d.door_r == "door_rear":
        spots.append(("door_rear", min(d.xs[d.i["d3"]] - 0.07, d.xs[d.i["ra0"]] - 0.03)))
    elif d.door_r:                           # a sliding door is pulled back by its front edge
        spots.append((d.door_r, d.xs[d.i["Bp"]] + 0.235))
    for name, x1 in spots:
        x0 = x1 - 0.19
        hs = d.h_eff(x1)
        z = d.p.get("shape", {}).get("handle_z", lerp(d.zabs[4], hs - d.rs(x1), 0.70) - 0.05)
        left = merge(surf_patch(d, d.side_xyz, [x0 - 0.012, x1 + 0.012], [z - 0.024, z + 0.024], 0.003, "black"),
                     surf_box(d, d.side_xyz, x0, x1, z - 0.004, z + 0.02, 0.024, None))
        out[name + "_left"], out[name + "_right"] = left, mirrored(left)
    if d.door_r == "sliding_door":           # the door's rail: a dark groove along the panel behind it
        x0, x1 = d.xs[d.i["d3"]] + 0.03, d.xs[d.i["t3"]]
        sh = d.p.get("shape", {})
        rail = sh.get("rail_z", 0.07)        # how far under the belt line
        if "rail_wall" in sh:                # tall vans carry it on the upper panel: [height up the wall, length]
            t, ln = sh["rail_wall"]
            e = next(k for k in range(len(d.xs)) if d.xs[k] >= x0 + ln)
            left = surf_patch(d, d.wall_uv, linspace(d.i["d3"] + 0.4, float(e), 9), [t - 0.012, t + 0.012], 0.003, "gap")
        else:
            left = surf_patch(d, lambda x, v: d.side_xyz(x, d.h_eff(x) - d.rs(x) - rail + v), linspace(x0, x1, 9), [-0.014, 0.014], 0.003, "gap")
        out["quarter_panel_left"], out["quarter_panel_right"] = left, mirrored(left)
    return out
