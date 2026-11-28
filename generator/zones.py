"""Canonical zone list and pin-grid logic. Single source of truth for zone IDs.

Pure stdlib (no bpy) so tests and other tools can import it.

All coordinates in this module are glTF / three.js space, exactly as the exported
glb loads: +Y up, +Z toward the front of the car, +X toward the car's left, meters,
origin on the ground under the middle of the car.
"""
import math
from collections import namedtuple

BODY_TYPES = ("hatchback", "sedan", "estate", "suv_compact", "suv_full", "pickup", "van", "van_large", "convertible")

ROWS = ("upper", "middle", "lower")
# Column labels per grid kind. "top" zones (roof, bed floor) lie flat: their columns run
# front to rear and their rows run from the car's left (upper) to its right (lower).
COLUMNS = {
    "side": ("front", "center", "rear"),
    "front": ("left", "center", "right"),
    "rear": ("left", "center", "right"),
    "top": ("front", "center", "rear"),
}
_FACING = {"front": (0.0, 0.0, 1.0), "rear": (0.0, 0.0, -1.0), "top": (0.0, 1.0, 0.0)}

Zone = namedtuple("Zone", "category grid facing")


def _build():
    z = {}

    def add(name, category, grid):
        facing = _FACING.get(grid) or ((1.0, 0.0, 0.0) if name.endswith("_left") else (-1.0, 0.0, 0.0))
        z[name] = Zone(category, grid, facing)

    def pair(base, category, order=("left", "right")):
        for side in order:
            add("%s_%s" % (base, side), category, "side")

    # Front
    add("front_bumper", "paint", "front")
    add("front_grille", "trim", "front")
    add("hood", "paint", "front")
    add("headlight_left", "light", "front")
    add("headlight_right", "light", "front")
    add("windshield", "glass", "front")
    add("front_plate", "trim", "front")
    # Left side, then right side
    for side in ("left", "right"):
        for base, category in (
            ("fender_front", "paint"), ("door_front", "paint"), ("door_rear", "paint"),
            ("quarter_panel", "paint"), ("sill", "paint"), ("mirror", "paint"),
            ("window_front", "glass"), ("window_rear", "glass"),
            ("wheel_front", "rubber"), ("wheel_rear", "rubber"),
        ):
            add("%s_%s" % (base, side), category, "side")
    # Rear
    add("rear_bumper", "paint", "rear")
    add("trunk_lid", "paint", "rear")
    add("tailgate", "paint", "rear")
    add("rear_window", "glass", "rear")
    add("taillight_left", "light", "rear")
    add("taillight_right", "light", "rear")
    add("rear_plate", "trim", "rear")
    # Top
    add("roof", "paint", "top")
    for p in "abcd":
        pair("%s_pillar" % p, "paint")
    # Body specific
    add("bed_floor", "paint", "top")
    pair("bed_side", "paint")
    pair("sliding_door", "paint", ("right", "left"))
    return z


ZONES = _build()

_ALL = set(BODY_TYPES)
# Zone bases that exist only on some body types; everything else is on all of them.
_VANS = {"van", "van_large"}               # panel vans: sheet metal behind the cab, a sliding door on each side
_ONLY = {
    "trunk_lid": {"sedan", "convertible"},
    "tailgate": _ALL - {"sedan", "convertible"},
    "d_pillar": {"estate", "suv_compact", "suv_full"} | _VANS,
    "bed_floor": {"pickup"},
    "bed_side": {"pickup"},
    "sliding_door": _VANS,
    "door_rear": _ALL - _VANS - {"convertible"},
    "window_rear": _ALL - _VANS - {"convertible"},
    "b_pillar": _ALL - {"convertible"},     # a soft top has no pillars behind the windshield: all of it is `roof`
    "c_pillar": _ALL - {"convertible"},
}


def base(zone_id):
    for suffix in ("_left", "_right"):
        if zone_id.endswith(suffix):
            return zone_id[: -len(suffix)]
    return zone_id


def zones_for(body_type):
    """Zone IDs a template of this body type must contain, in canonical order."""
    if body_type not in BODY_TYPES:
        raise ValueError("unknown body type: %s" % body_type)
    return [z for z in ZONES if body_type in _ONLY.get(base(z), _ALL)]


def resolve(name, side):
    """Zone ID for a part name; side > 0 is the car's left."""
    return name if name in ZONES else "%s_%s" % (name, "left" if side > 0 else "right")


def pin_id(zone_id, row, column):
    return "%s.%s.%s" % (zone_id, row, column)


def pin_ids(zone_id):
    return [pin_id(zone_id, r, c) for r in ROWS for c in COLUMNS[ZONES[zone_id].grid]]


# --- geometry -------------------------------------------------------------------------

def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _closest(a, b, c, q):
    """Barycentric weights of the point of 2D triangle abc closest to q, and its squared distance."""
    den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
    if abs(den) > 1e-12:
        w0 = ((b[1] - c[1]) * (q[0] - c[0]) + (c[0] - b[0]) * (q[1] - c[1])) / den
        w1 = ((c[1] - a[1]) * (q[0] - c[0]) + (a[0] - c[0]) * (q[1] - c[1])) / den
        w2 = 1.0 - w0 - w1
        if min(w0, w1, w2) >= 0.0:
            return (w0, w1, w2), 0.0
    best = None
    pts = (a, b, c)
    for i, j in ((0, 1), (1, 2), (2, 0)):
        p, r = pts[i], pts[j]
        ex, ey = r[0] - p[0], r[1] - p[1]
        l2 = ex * ex + ey * ey
        t = 0.0 if l2 == 0.0 else min(1.0, max(0.0, ((q[0] - p[0]) * ex + (q[1] - p[1]) * ey) / l2))
        dx, dy = p[0] + t * ex - q[0], p[1] + t * ey - q[1]
        d2 = dx * dx + dy * dy
        if best is None or d2 < best[1]:
            w = [0.0, 0.0, 0.0]
            w[i], w[j] = 1.0 - t, t
            best = (tuple(w), d2)
    return best


def zone_metrics(zone_id, tris):
    """Centroid, normal, bbox and 3x3 pin anchors of a zone from its outer-skin triangles.

    Every anchor lies on the surface: the grid cell centre is projected onto the zone
    along its facing direction, or snapped to the nearest surface point when the zone
    does not cover that cell (wheel arch cut-outs, slanted pillars).
    """
    zone = ZONES[zone_id]
    area, cen, nsum = 0.0, [0.0] * 3, [0.0] * 3
    lo, hi = [math.inf] * 3, [-math.inf] * 3
    normals = []
    for t in tris:
        cr = _cross(_sub(t[1], t[0]), _sub(t[2], t[0]))
        ln = math.sqrt(_dot(cr, cr))
        normals.append(tuple(v / ln for v in cr) if ln else zone.facing)
        area += ln / 2
        for k in range(3):
            cen[k] += ln / 2 * (t[0][k] + t[1][k] + t[2][k]) / 3
            nsum[k] += cr[k] / 2
            lo[k] = min(lo[k], t[0][k], t[1][k], t[2][k])
            hi[k] = max(hi[k], t[0][k], t[1][k], t[2][k])
    cen = [c / area for c in cen]
    nl = math.sqrt(_dot(nsum, nsum))
    # closed parts (wheels, mirrors, plates) have no net normal: use the side they face
    normal = [v / nl for v in nsum] if nl > 0.25 * area else list(zone.facing)
    ext = [(hi[k] - lo[k]) or 1e-9 for k in range(3)]

    # (axis, flipped) for columns and rows; flipped means the first label sits at the max
    if zone.grid == "side":
        cu, cv = (2, True), (1, True)
    elif zone.grid == "top":
        cu, cv = (2, True), (0, True)
    else:
        cu = (0, True)
        # steep faces grid by height; flat ones (hood, trunk lid) run "upper" toward the cabin
        cv = (1, True) if ext[1] >= 0.6 * ext[2] else (2, zone.grid == "rear")

    def uv(p):
        out = []
        for axis, flipped in (cu, cv):
            v = (p[axis] - lo[axis]) / ext[axis]
            out.append(1.0 - v if flipped else v)
        return out

    uvs = [[uv(p) for p in t] for t in tris]
    anchors, taken = {}, []
    for r, row in enumerate(ROWS):
        for c, col in enumerate(COLUMNS[zone.grid]):
            q = ((c + 0.5) / 3, (r + 0.5) / 3)
            best = None
            for t, tuv, n in zip(tris, uvs, normals):
                w, d2 = _closest(tuv[0], tuv[1], tuv[2], q)
                p = [w[0] * t[0][k] + w[1] * t[1][k] + w[2] * t[2][k] for k in range(3)]
                # two uncovered cells may snap to the same corner: every pin keeps its own spot
                if any(_dot(_sub(p, o), _sub(p, o)) < 4e-4 for o in taken):
                    continue
                key = (round(d2, 9), -_dot(p, zone.facing))
                if best is None or key < best[0]:
                    best = (key, p, n)
            taken.append(best[1])
            anchors["%s.%s" % (row, col)] = {"position": _r(best[1]), "normal": _r(best[2])}
    return {
        "category": zone.category,
        "centroid": _r(cen),
        "normal": _r(normal),
        "bbox": {"min": _r(lo), "max": _r(hi)},
        "grid": {"rows": list(ROWS), "columns": list(COLUMNS[zone.grid])},
        "anchors": anchors,
    }


def _r(v):
    return [round(x, 4) for x in v]


if __name__ == "__main__":
    # self-check: a unit quad facing the car's left
    quad = [((0, 0, 0), (0, 0, 1), (0, 1, 1)), ((0, 0, 0), (0, 1, 1), (0, 1, 0))]
    m = zone_metrics("door_front_left", [tuple(reversed(t)) for t in quad])
    assert m["normal"] == [1.0, 0.0, 0.0], m["normal"]
    assert m["anchors"]["upper.front"]["position"] == [0.0, 0.8333, 0.8333], m["anchors"]["upper.front"]
    assert m["anchors"]["lower.rear"]["position"] == [0.0, 0.1667, 0.1667]
    assert len(zones_for("sedan")) == 40 and "trunk_lid" in zones_for("sedan") and "tailgate" not in zones_for("sedan")
    print("zones.py ok:", {b: len(zones_for(b)) for b in BODY_TYPES})
