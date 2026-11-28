"""Self-check of the body surface, so that dents and shards are found by numbers and not by eye.

    blender -b -P generator/check_shell.py -- [type ...]

1. No cap row may be folded, and nothing at the nose or tail may stand out of the body's envelope. The envelope is the
   body surface before panels are cut and pockets sunk; pocket floors, walls and details that end up outside it show in
   the viewer as shards poking through the hood or the fender.
2. The hood is convex: no section across it or along it sinks more than DIP under its own convex hull.
3. The body side has no dent in plan: along the level lines above the wheel arch flares no place lies more than KINK
   inside the straight line between its neighbours KINK_H in front and behind.
4. Hood, front fenders and headlight covers are shaded as one surface: where two of them meet, their shading normals
   agree within BREAK degrees.
5. The body side is shaded with normals within RIPPLE degrees of its smooth surface.
Exits non-zero on a failure.
"""
import json
import math
import sys
from pathlib import Path

from mathutils import Vector
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from parts import body_shell, bumpers, doors, glass, lights  # noqa: E402

BUILDABLE = ("sedan", "hatchback", "suv_compact", "estate", "van", "van_large", "convertible")
CLASSIFIERS = (lights.classify, glass.classify, bumpers.classify, doors.classify, body_shell.classify)
POCKETERS = (bumpers.pockets, body_shell.pockets)
END = 0.45                # how much of each end is checked, metres
PROUD = 0.018             # the raised bumper lip stands 16 mm proud by design; nothing else comes close
ROW = 0.004               # least height of a cap row: a folded row turns its pocket floor inside out
DIP = 0.007               # the hood creases are 6 mm ridges by design: a section that crosses one sinks that far beside it
RIPPLE = 3                # degrees between a body side vertex's shading normal and the smooth surface's normal
BREAK = 15                # degrees between the shading normals of two zones where they meet
KINK, KINK_H = 0.001, 0.05   # a dent in the body side: this deep against neighbours this far away


def _under_hull(pts):
    """How far the polyline (u, z) sinks under its own upper convex hull at worst, and where."""
    hull = []
    for p in pts:
        while len(hull) > 1 and (hull[-1][0] - hull[-2][0]) * (p[1] - hull[-2][1]) >= (hull[-1][1] - hull[-2][1]) * (p[0] - hull[-2][0]):
            hull.pop()
        hull.append(p)
    worst, k = (0.0, None), 0
    for u, z in pts:
        while hull[k + 1][0] < u:
            k += 1
        (u0, z0), (u1, z1) = hull[k], hull[k + 1]
        if z0 + (z1 - z0) * (u - u0) / (u1 - u0) - z > worst[0]:
            worst = z0 + (z1 - z0) * (u - u0) / (u1 - u0) - z, u
    return worst


def smooth(d, tree):
    """Sections of the built surface, read by casting rays at it: what the eye follows in the reflections."""
    def top(x, y):
        hit = tree.ray_cast(Vector((x, y, 5.0)), Vector((0, 0, -1)))
        return hit[0].z if hit[0] and hit[1].z > 0.5 else None

    def side(x, z):
        hit = tree.ray_cast(Vector((x, 5.0, z)), Vector((0, -1, 0)))
        return hit[0].y if hit[0] and hit[1].y > 0.5 else None     # the body side itself, not the corner or the top

    bad = []
    x0, x1 = d.top_pt(0, 0)[0] + 0.005, d.top_pt(d.iA, 0)[0] - 0.10     # the hood, short of the windshield foot
    xs = [x0 + (x1 - x0) * k / 40 for k in range(41)]
    worst = 0.0, None, None
    for x in xs[2::2]:                       # across the car
        half = d.w(x, d.h_eff(x))
        sec = [(y, top(x, y)) for y in (half * k / 30 for k in range(-30, 31))]
        dip, y = _under_hull([p for p in sec if p[1] is not None])
        if dip > worst[0]:
            worst = dip, x, y
    if worst[0] > DIP:
        bad.append("hood valley across the car: %.0f mm deep at x %.2f y %.2f" % (1000 * worst[0], worst[1], worst[2]))
    worst = 0.0, None, None
    for y in (0.0, 0.15, 0.30, 0.45, 0.60, 0.72):     # along the car, the fender crests beside the hood included
        sec = [(x, top(x, y)) for x in xs if y < 0.8 * d.w(x, d.h_eff(x))]      # not the roll down to the body side
        sec = [p for p in sec if p[1] is not None]
        dip, x = _under_hull(sec) if len(sec) > 2 else (0.0, None)
        if dip > worst[0]:
            worst = dip, x, y
    if worst[0] > DIP:
        bad.append("hood dip along the car: %.0f mm deep at x %.2f y %.2f" % (1000 * worst[0], worst[1], worst[2]))
    # body side in plan, along the grid's own level lines (they follow the crease, so a rising shoulder does not read as
    # a kink) and clear of the wheel arch flares: a dent is a place that lies inside the straight line between its
    # neighbours KINK_H in front and behind
    n, h, flare = int((d.L - 0.3) / KINK_H * 2), KINK_H / 2, d.Ra + d.band + 0.05
    dents = {}                               # one per stretch of the car: the worst place
    for l in (4.5 + 0.25 * k for k in range(10)):
        ys = []
        for x in (0.15 + k * h for k in range(n + 1)):
            z = d.lz(l, x)
            ys.append(None if any(math.hypot(x - xc, z - d.R) < flare for xc in (d.xf, d.xr)) else side(x, z))
        for k in range(2, n - 1):
            if None not in (ys[k - 2], ys[k], ys[k + 2]):
                dev, x = (ys[k - 2] + ys[k + 2]) / 2 - ys[k], 0.15 + k * h
                if dev > max(KINK, dents.get(round(x / 0.4), (0.0,))[0]):
                    dents[round(x / 0.4)] = dev, x, d.lz(l, x)
    bad += ["body side dented: %.1f mm at x %.2f z %.2f" % (1000 * dev, x, z) for dev, x, z in sorted(dents.values(), key=lambda v: v[1])]
    return bad


def creases(d, cells):
    """Shading breaks between the hood, the front fenders and the headlight covers: where two of them meet, the normals
    they are shaded with must agree within BREAK degrees, or the eye reads a fold in what should be one surface."""
    shell, at = {}, {}
    for c in cells:
        if c.get("skin", True) and c["face"] != "floor":
            n = body_shell._normal([d.pos(k) for k in c["keys"]])
            for k in set(c["keys"]):
                shell.setdefault(k, []).append(body_shell._unit(n))
    for c in cells:
        zone = next(z for z in (f(c, d) for f in CLASSIFIERS) if z)
        if c["sd"] != 1 or zone not in ("hood", "fender_front", "headlight") or not c.get("skin", True):
            continue
        own = body_shell._unit(body_shell._normal([d.pos(k) for k in c["keys"]]))
        for k in set(c["keys"]):
            near = [u for u in shell[k] if sum(a * b for a, b in zip(u, own)) > d.soft]
            at.setdefault(k, []).append((zone, body_shell._unit([sum(u[a] for u in near) for a in range(3)])))
    worst = 0.0, None, None
    for k, ns in at.items():
        for za, na in ns:
            for zb, nb in ns:
                ang = math.degrees(math.acos(max(-1.0, min(1.0, sum(a * b for a, b in zip(na, nb))))))
                if za < zb and ang > worst[0]:
                    worst = ang, d.pos(k), za + " / " + zb
    return ["shading breaks by %.0f degrees between %s at x %.2f y %.2f z %.2f" % (worst[0], worst[2], *worst[1])] if worst[0] > BREAK else []


def ripples(d, cells):
    """Body side: the normal a vertex is shaded with must match the normal of the smooth side surface there within
    RIPPLE degrees, or glossy paint shows the triangles (worst over the wheel arches, where the grid fans out)."""
    shell = {}
    for c in cells:
        if c.get("skin", True) and c["face"] != "floor":
            n = body_shell._normal([d.pos(k) for k in c["keys"]])
            for k in set(c["keys"]):
                shell.setdefault(k, []).append((body_shell._unit(n), n))
    worst = 0.0, None
    for c in cells:
        if c["sd"] != 1 or c["face"] not in ("side", "fan") or not c.get("skin", True):
            continue
        zone = next(z for z in (f(c, d) for f in CLASSIFIERS) if z)
        if zone not in ("fender_front", "door_front", "door_rear", "sliding_door", "quarter_panel"):
            continue
        own = body_shell._unit(body_shell._normal([d.pos(k) for k in c["keys"]]))
        for k in set(c["keys"]):
            ref = d.side_normal(k)
            if ref is None:
                continue
            near = [n for u, n in shell[k] if sum(a * b for a, b in zip(u, own)) > d.soft]
            got = ref if d.side_normals else body_shell._unit([sum(n[a] for n in near) for a in range(3)])
            ang = math.degrees(math.acos(max(-1.0, min(1.0, sum(a * b for a, b in zip(got, ref))))))
            if ang > worst[0]:
                worst = ang, d.pos(k)
    return ["body side shaded %.1f degrees off its smooth surface at x %.2f z %.2f" % (worst[0], worst[1][0], worst[1][2])] if worst[0] > RIPPLE else []


def check(body_type):
    d = body_shell.Design(json.loads((HERE / "params" / (body_type + ".json")).read_text()), body_type)
    bad = []
    for e, end in ((0, "front"), (len(d.xs) - 1, "rear")):
        for j in range(body_shell.NJ):
            zs = [d.cap_pt(e, j, l)[2] for l in range(body_shell.NL + 1)]
            bad += ["%s cap column %d: level %d is only %.0f mm above level %d" % (end, j, l + 1, 1000 * (b - a), l)
                    for l, (a, b) in enumerate(zip(zs, zs[1:])) if b - a < ROW]
        for l in range(body_shell.NL + 1):   # columns must run outward in order, or cells lie folded over their neighbours
            ys = [d.cap_pt(e, j, l)[1] for j in range(body_shell.NJ)] + [d.side_pt(e, l)[1]]
            bad += ["%s cap level %d: column %d lies %.0f mm inside column %d" % (end, l, j + 1, 1000 * (a - b), j)
                    for j, (a, b) in enumerate(zip(ys, ys[1:])) if b - a < 0.001]
    cells = body_shell.build(d)
    body_shell._orient(d, cells)
    pts, polys = [], []
    for c in cells:
        polys.append(list(range(len(pts), len(pts) + len(c["keys"]))))
        pts += [Vector(d.pos(k)) for k in c["keys"]]
    tree = BVHTree.FromPolygons(pts, polys)
    bad += smooth(d, tree)
    bad += creases(d, cells)
    bad += ripples(d, cells)
    meshes = body_shell.assemble(d, body_shell.build(d), CLASSIFIERS, POCKETERS)
    for part in (lights, bumpers, doors, glass):    # body_shell's details stand proud by design: spoiler, rails, fin
        for zone, extra in part.details(d).items():
            meshes[zone] = body_shell.merge(meshes[zone], extra)
    for zone, m in sorted(meshes.items()):
        worst = 0.0, None
        for v in m["verts"]:
            if END < v[0] < d.L - END:
                continue
            p, n, _, dist = tree.find_nearest(Vector(v))
            if dist > worst[0] and (Vector(v) - p).dot(n) > 0:
                worst = dist, v
        if worst[0] > PROUD:
            bad.append("%s stands %.0f mm out of the body at x %.3f y %.3f z %.3f" % (zone, 1000 * worst[0], *worst[1]))
    return bad


def main():
    types = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    failed = False
    for n, t in enumerate(types or BUILDABLE, 1):
        bad = check(t)
        failed |= bool(bad)
        print("[check %d/%d] %s %s" % (n, len(types or BUILDABLE), t, "FAIL" if bad else "ok"), flush=True)
        for line in bad:
            print("    " + line, flush=True)
    sys.exit(1 if failed else 0)


main()
