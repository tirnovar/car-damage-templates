"""Glass: greenhouse wall cells between the pillars (the top wall row belongs to the roof)."""
import math

from parts.body_shell import JH, NM, _decal, _lifted, linspace, merge, mirrored, surf_bar, surf_box, surf_patch

FRIT = 0.003              # the dark borders sit this far above the glass


def classify(c, d):
    if c["face"] != "wall" or c["m"] == NM - 1:
        return None
    if c["seg"] != "side":
        if c["n"] == JH - 1:
            return None                      # pillar column
        if c["seg"] == "front":
            return "windshield"
        return "rear_window" if d.rear_rows[0] <= c["m"] < d.rear_rows[1] and c["n"] < d.rear_cols else None
    if d.i["Ap"] <= c["n"] < d.i["Bm"]:
        return "window_front" if c["m"] < d.side_rows else "roof"     # tall vans: sheet metal above the cab door glass
    if d.i["Bp"] <= c["n"] < d.i["d3"]:
        return "window_rear" if d.side_glass else d.door_r     # a panel van's sliding door is sheet metal up to the roof
    if d.island and d.i["Cp"] <= c["n"] < d.i["Dm"]:
        return "window_rear" if d.side_glass else "quarter_panel"   # the quarter glass is a second island of the rear door glass
    return None


def _border(d, front, base, t0, top):
    """Black edge of the windshield or rear window, which runs up the wall from t0 to top: both sides, the top and a
    band of height `base` at the bottom."""
    def fn(b, t):
        return d.glass_xyz(front, b, t)

    ys = d.cols(d.xA if front else d.xC)
    bm = ys[JH - 1] / ys[JH]                 # the pillar column starts here
    parts = [surf_patch(d, fn, [s * (bm - 0.05), s * (bm - 0.003)], linspace(t0 + base, top - 0.05, 3), FRIT, "black") for s in (1, -1)]
    parts.append(surf_patch(d, fn, linspace(-bm + 0.003, bm - 0.003, 7), [top - 0.05, top - 0.004], FRIT, "black"))
    return fn, bm, parts


def _corner(d, ue, a, b, n=8):
    """Black mask that rounds the lower rear corner of the side glass: the lower edge sweeps up to the last pillar.
    ue is the station where the glass ends, a the length of the sweep in stations, b its height up the glass."""
    pts = [(ue, 0.004)] + [(ue - a + a * math.cos(th), b + (b - 0.004) * math.sin(th)) for th in linspace(0.0, -math.pi / 2, n + 1)]
    verts = [_lifted(d, d.wall_uv, u, t, FRIT + 0.0005) for u, t in pts]
    return _decal(d, verts, [[0, k, k + 1] for k in range(1, n + 1)], "black")


def details(d):
    """Dark glass borders, the cowl panel with the wipers and the side window frames."""
    TOP = d.wall_t[NM - 1]                   # upper edge of the glass
    ws, bm, front = _border(d, True, 0.09, 0.0, TOP)
    # plastic cowl between hood and glass, wiper arms pivoting on it and the blades parked above
    # the cowl is a dark band in the glass, below the hood's trailing edge; thin wipers lie on the glass above it
    front.append(surf_patch(d, ws, linspace(-bm + 0.004, bm - 0.004, 13), [0.004, 0.09], FRIT, "black"))
    for b0, b1 in ((-0.78, -0.12), (-0.02, 0.62)):
        front.append(surf_bar(d, ws, (b0, 0.115), (b1, 0.115), 0.006, 0.002, 0.011, "black"))
        front.append(surf_bar(d, ws, (b1 - 0.04, 0.05), ((b0 + b1) / 2, 0.115), 0.005, 0.002, 0.014, "black"))
    r0, r1 = d.wall_t[d.rear_rows[0]], d.wall_t[d.rear_rows[1]]
    rw, bm, rear = _border(d, False, 0.05, r0, r1)
    rear.append(surf_patch(d, rw, linspace(-bm + 0.003, bm - 0.003, 7), [r0 + 0.004, r0 + 0.05], FRIT, "black"))
    if d.p.get("shape", {}).get("barn_doors"):   # the post between the two door windows
        rear.append(surf_patch(d, rw, [-0.04, 0.04], linspace(r0 + 0.004, r1 - 0.004, 3), FRIT, "black"))
    elif d.rear != "trunk":                  # rear wiper parked along the bottom of the glass
        rear += [surf_box(d, rw, -0.04, 0.04, r0 + 0.035, r0 + 0.08, 0.014, "black", inset=0.004),
                 surf_bar(d, rw, (0.0, r0 + 0.06), (0.52, r0 + 0.10), 0.006, 0.002, 0.012, "black")]
    out = {"windshield": merge(*front), "rear_window": merge(*rear)}
    i = d.i
    spans = [("window_front", i["Ap"], i["Bm"], i["Ap"] + 0.02)]
    if d.side_glass:
        spans.append(("window_rear", i["Bp"], i["d3"], i["d3"] - 0.17))
        if d.island:
            spans.append(("window_rear", i["Cp"], i["Dm"], None))
    for name, u0, u1, post in spans:
        us = [float(u) for u in range(u0, u1 + 1)]
        TS = d.wall_t[d.side_rows]           # upper edge of the side glass
        parts = [surf_patch(d, d.wall_uv, us, [TS - 0.055, TS - 0.004], FRIT, "black"),
                 surf_patch(d, d.wall_uv, us, [0.004, 0.045], FRIT, "black")]
        if post:
            parts.append(surf_patch(d, d.wall_uv, [post, post + 0.15], linspace(0.045, TS - 0.055, 3), FRIT, "black"))
        if d.side_glass and (name, u0) == spans[-1][:2]:      # the last side window ends in a rounded corner, swept up over about 22 cm
            a = next((k for k in range(1, u1 - u0) if d.xs[u1] - d.xs[u1 - k] >= 0.22), max(1, (u1 - u0) * 3 // 5))
            parts.append(_corner(d, u1, min(a, (u1 - u0) * 3 // 5 or 1), 0.42))
        left = merge(*([out[name + "_left"]] if name + "_left" in out else []), *parts)
        out[name + "_left"], out[name + "_right"] = left, mirrored(left)
    return out
