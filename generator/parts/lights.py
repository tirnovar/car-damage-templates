"""Headlights and taillights: the outer cells of the end caps, wrapped around the corners."""
from parts.body_shell import JH, LIGHT_J, NL, RECESS, lerp, linspace, merge, mirrored, surf_lamp, surf_slab


def classify(c, d):
    f, top = c["face"], c.get("l") == NL - 1          # the top row stays body colour unless the light is "tall"
    if f == "cap":
        if c["end"] == "front":
            if c["j"] < LIGHT_J:
                return None
            if top:
                return "headlight" if d.hl_top else None
            return "headlight" if d.hl_l <= c["l"] < d.hl_hi and c["l"] != d.hl_skip else None
        if c["j"] < d.tail_j:
            return None
        if top:
            return "taillight" if d.tl_top else None
        return "taillight" if d.tl_l <= c["l"] < d.tl_hi and not (c["l"] == d.tl_skip and c["j"] < JH) else None
    if f == "wall" and c["m"] < d.tl_wall:   # tall vans: the lamp runs on up the rear corner, above the belt line
        if (c["seg"] == "rear" and c["n"] == JH - 1) or (c["seg"] == "side" and c["n"] >= d.i[d.tl_end]):
            return "taillight"
    if f == "side":
        if c["i"] < d.i[d.hl_end] and (d.hl_top if top else d.hl_side <= c["l"] < d.hl_hi):
            return "headlight"
        if c["i"] >= d.i[d.tl_end] and (d.tl_top if top else d.tl_l <= c["l"] < d.tl_hi):
            return "taillight"
    return None


def _headlight(d):
    """Inside the housing, behind the clear cover: a daytime running strip, two modules and an amber indicator.
    Most of a wrap-round headlight lies on the corner, so the parts sit there unless the front face has room."""
    def cap(y, z):
        return d.cap_xyz(True, y, z)

    def side(x, v):                          # v up from the lower edge
        return d.side_xyz(x, d.hl_z(x) + v)

    top_l = min(d.hl_hi, NL - 1)             # level of the light's upper edge

    def edge(x):
        return d.lz(top_l, x, d.hl_taper(x))

    def under(x, v):                         # v from the upper edge, negative is below it
        return d.side_xyz(x, edge(x) + v)

    def tall(x):                             # height of the light on the body side, without the top row
        return edge(x) - d.hl_z(x)

    deep = RECESS["headlight"][0]
    lo, hi = -deep, 0.018 - deep
    xe = d.xs[d.i[d.hl_end]]
    z7 = d.cap_z(True, top_l)
    yi, yo = d.cap_y(True, LIGHT_J, z7 - 0.01), d.w(0.0, z7 - 0.01)
    a, b = 0.010, 0.023
    style = d.p.get("shape", {}).get("headlight_modules")     # led: slim flat units; reflector: big bright ones in a tall lamp
    led = style in ("led", "reflector")
    up = -0.01 if led else hi                # a light blade reaching up to the cover: a face that leans back hides a strip on the floor
    fn, vs = (under, [-b, -a]) if d.drl_top else (side, [a, b])
    parts = [surf_slab(d, fn, linspace(0.006, 0.42 * xe, 7), vs, lo, up, "white"),
             surf_slab(d, side, linspace(0.46 * xe, 0.60 * xe, 3), [a, b], lo, up, "amber")]
    if yo - yi > 0.09:                       # the strip carries on across the front face
        parts.append(surf_slab(d, cap, linspace(yi + 0.02, yo - 0.01, 5), [z7 - b, z7 - a], lo, up, "white") if d.drl_top else
                     surf_slab(d, lambda y, v: cap(y, d.hl_floor(abs(y), yi, yo) + v), linspace(yi + 0.02, yo - 0.01, 5), [a, b], lo, up, "white"))
    r = 0.0
    if style == "reflector":
        zs = d.hl_floor(yi + 0.07, yi, yo)
        hh, vm = 0.2 * (z7 - zs), zs + 0.42 * (z7 - zs)
        hs = min(hh, tall(0.05) / 2 - 0.014)
        for fn, u0, u1, v, h in ((cap, d.cap_y(True, LIGHT_J, vm) + 0.035, d.w(0.0, vm) - 0.02, vm, hh), (side, 0.012, 0.5 * xe, tall(0.05) / 2, hs)):
            parts += [surf_slab(d, fn, linspace(u0, u1, 4), [v - h, v + h], lo, 0.016 - deep, "housing"),
                      surf_slab(d, fn, linspace(u0 + 0.01, u1 - 0.01, 4), [v - h + 0.01, v + h - 0.01], lo, 0.024 - deep, "steel")]
    elif led:
        # two flat rectangular units, one on the face and one round the corner, instead of round projectors
        zs = d.hl_floor(yi + 0.07, yi, yo)
        hh = min(0.02, (z7 - zs) / 2 - 0.014)
        for fn, u0, u1, vm in ((cap, yi + 0.035, yo - 0.02, (zs + z7) / 2 + 0.006), (side, 0.012, 0.085, tall(0.05) / 2 + 0.006)):
            parts += [surf_slab(d, fn, linspace(u0, u1, 4), [vm - hh, vm + hh], lo, 0.016 - deep, "housing"),
                      surf_slab(d, fn, linspace(u0 + 0.008, u1 - 0.008, 4), [vm - hh + 0.006, vm + hh - 0.006], lo, 0.022 - deep, "lens_dark")]
    elif yo - yi > 0.17:                     # modules on the front face
        zs = d.hl_floor(yi + 0.07, yi, yo)
        zm = (zs + z7) / 2 + (-0.006 if d.drl_top else 0.008)
        r = min(0.024, (z7 - zs) / 2 - 0.014, (yo - yi - 0.075) / 4)
        spots = [(cap, yi + 0.03 + r, zm), (cap, yi + 0.05 + 3 * r, zm)]
    else:                                    # modules on the corner
        x1 = 0.16 * xe
        r = min(0.022, tall(x1) / 2 - 0.012)
        off = -0.004 if d.drl_top else 0.008
        spots = [(side, x, tall(x) / 2 + off) for x in (x1, x1 + 2 * r + 0.022)]
    if r > 0.008:
        parts += [surf_lamp(d, f, u, v, r, lo, 0.03 - deep, "housing", "lens_dark") for f, u, v in spots]
    if d.hl_skip:                            # lower unit of a split headlight: one small lamp
        z4, z5 = d.cap_z(True, d.hl_l), d.cap_z(True, d.hl_skip)
        zc = (z4 + z5) / 2
        y4, w4 = d.cap_y(True, LIGHT_J, zc), d.w(0.0, zc)
        parts.append(surf_lamp(d, cap, (y4 + w4) / 2, zc, min(0.03, (z5 - z4) / 2 - 0.016, (w4 - y4) / 2 - 0.012), lo, 0.03 - deep, "housing", "lens_dark"))
    low = d.p.get("shape", {}).get("lower_lamp")
    if low:                                  # separate low unit on the bumper corner: [z0, z1, inner y on the face, how far back it wraps]
        z0, z1, y0, x1 = low
        zm = (z0 + z1) / 2
        if y0:                               # 0: the unit sits on the corner only
            parts.append(surf_slab(d, cap, linspace(y0, d.w(0.0, zm) - 0.002, 3), [z0, z1], -0.002, 0.005, "black"))
        parts += [surf_slab(d, d.side_xyz, linspace(0.002, x1, 5), [z0, z1], -0.002, 0.005, "black"),
                  surf_slab(d, d.side_xyz, linspace(0.012, 0.6 * x1, 3), [z0 + 0.016, z1 - 0.016], 0.005, 0.008, "lens_dark")]
    return merge(*parts)


def _taillight(d):
    """Inside the housing: thin light guides as the signature, a small reversing lamp and an amber indicator strip."""
    def cap(y, z):
        return d.cap_xyz(False, y, z)

    def side(x, z):
        return d.side_xyz(x, z)

    deep = RECESS["taillight"][0]
    lo, hi, g = -deep, 0.012 - deep, 0.009
    z5, z7 = d.cap_z(False, d.tl_l), d.cap_z(False, min(d.tl_hi, NL - 1))
    zt, zl = z7 - 0.028, z5 + 0.028          # upper and lower guide
    if d.tl_skip:                            # C shape: one guide along the middle of each arm
        zt = (d.cap_z(False, d.tl_skip + 1) + z7) / 2 + 0.02
        zl = (z5 + d.cap_z(False, d.tl_skip)) / 2 - 0.02
    zm = (z5 + z7) / 2
    yi, yo = d.cap_y(False, d.tail_j, zm), d.w(d.L, zm)
    x_wrap = d.xs[d.i[d.tl_end]] + 0.05
    xs = linspace(d.L - 0.006, x_wrap, 7)
    parts = []
    if d.tail_sign == "bar":                 # one horizontal guide round the corner
        zt, zl = zm + 0.018, None
    for z, y0 in ((zt, yi + 0.02), (zl, yi + 0.02 if d.tail_sign == "c" else lerp(yi, yo, 0.78 if d.tl_wedge else 0.5))):
        if z:
            parts += [surf_slab(d, cap, linspace(y0, yo - 0.006, 6), [z - g, z + g], lo, hi, "red_hi"),
                      surf_slab(d, side, xs, [z - g, z + g], lo, hi, "red_hi")]
    if zl:                                   # the guides join at the outer end
        parts.append(surf_slab(d, side, [x_wrap + 0.02, x_wrap], [zl - g, zt + g], lo, hi, "red_hi"))
    zi = zt - 0.034                          # reversing lamp and indicator under the upper guide
    y0 = lerp(yi, yo, 0.4) if d.tl_wedge else yi + 0.024      # a wedge is too thin for them at its inner end
    parts += [surf_slab(d, cap, [y0, y0 + 0.036], [zi - 0.007, zi + 0.007], lo, hi, "white"),
              surf_slab(d, cap, linspace(y0 + 0.05, min(yo - 0.01, y0 + 0.22), 4), [zi - 0.007, zi + 0.007], lo, hi, "amber")]
    return merge(*parts)


def details(d):
    hl, tl = _headlight(d), _taillight(d)
    return {"headlight_left": hl, "headlight_right": mirrored(hl), "taillight_left": tl, "taillight_right": mirrored(tl)}
