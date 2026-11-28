"""Body surface model and panel cutting.

The body is one box-topology grid: stations along the length, levels up the side,
columns across the top, closed by a front and a rear cap. The side profile comes from
the params, the plan view and cross-sections round it off. The greenhouse is the block
of top cells between the A and C lines, extruded up to the roof. Panels are cut by
assigning grid cells to zones, so every panel gap follows a grid line; each panel edge
is then pulled back by GAP and folded inward so the gaps stay visible.

Car frame used by all parts: x from the front bumper (0) to the rear (L), y toward the
car's left, z up, meters. This frame is left-handed; export.py converts and re-winds.
"""
import math
from collections import Counter, defaultdict

import zones

NL = 8                    # side cell rows; vertex level NL is the shoulder edge
JH = 5                    # top column of the hood edge, also the base of the greenhouse
NJ = JH + 2               # top cell columns; vertex column NJ is the shoulder edge
NM = 4                    # greenhouse wall cell rows; vertex level NM is the roof border
SUB = 2                   # every grid cell is split SUB times across the car's length for smooth reflections
STEP, STEP_ARCH = 0.07, 0.045   # largest station spacing, in general and over the wheel arches
WALL_T = (0.0, 0.3, 0.6, 0.88)
COL_F = (0.0, 0.27, 0.52, 0.74)
PILLAR = 0.05             # visible width of the A pillar's side face; with the 3.5 cm window frame it reads as a slim pillar
SILL_L, HEADLIGHT_L, TAIL_L = 2, 4, 5   # levels: sill top, headlight bottom, rear bumper top
LIGHT_J = 3               # cap column where the lights start (the grille ends there)
GRILLE_L = (4, 7)         # the grille is a low band between the headlights
FACE_F = (0.0, 0.23, 0.45, 0.64)   # front face columns up to the headlights, as fractions of the hood half width
GAP, FLANGE, BACK = 0.004, 0.012, 0.014
PANEL_TINT = {"b_pillar": "black"}   # palette names, see build_car.py
LINER = 0.24              # wheel arch liner depth
FLARE_N = 3               # bands across the flare
FAN_N = 3                 # the fan between the grid and the flare is split this many times, so it follows the body side
ARCH_FLARE, ARCH_BAND, ARCH_LIP = 0.012, 0.028, 0.025   # the last band before the arch edge rolls out, then folds inward
LOW_L = 2                 # cap levels up to here use the bumper column layout
TOP_ROW = 0.010           # least height of the cap's top row, under the hood or deck edge
LOW_F = (0.0, 0.17, 0.34, 0.50, 0.60, 0.73, 0.86)   # bumper columns as fractions of the half width
INTAKE_J, VENT_J = 4, (5, 6)   # bumper columns of the centre opening and of the corner pockets
# Sunk zones: (depth, wall inset, wall tint). The whole panel sits in a pocket below its rim.
# A fourth entry (floor tint) keeps the panel where it is as a clear cover and builds the housing behind it.
RECESS = {"front_grille": (0.03, 0.004, "chrome"), "headlight": (0.05, 0.006, "black", "black"), "taillight": (0.026, 0.005, "black", "red_dark")}


def clamp(v, a, b):
    return a if v < a else b if v > b else v


def lerp(a, b, t):
    return a + (b - a) * t


def smooth(t):
    t = clamp(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def ell(t):
    """Quarter-ellipse falloff: 1 at t=0 (vertical tangent) down to 0 at t>=1."""
    t = clamp(t, 0.0, 1.0)
    return 1 - math.sqrt(max(0.0, 1 - (1 - t) ** 2))


class Curve:
    """Piecewise-linear control polygon with its corners blurred soft."""

    def __init__(self, pts, blur=0.2, n=300):
        keep = [pts[0]]
        for p in pts[1:]:
            if p[0] > keep[-1][0] + 1e-6:
                keep.append(p)
        self.a, self.b = keep[0][0] - blur, keep[-1][0] + blur
        self.h = (self.b - self.a) / (n - 1)
        ys = [self._lin(keep, self.a + i * self.h) for i in range(n)]
        k = max(1, round(blur / self.h / 2))
        for _ in range(2):
            ys = [sum(ys[clamp(j, 0, n - 1)] for j in range(i - k, i + k + 1)) / (2 * k + 1) for i in range(n)]
        self.ys = ys

    @staticmethod
    def _lin(pts, x):
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if x <= x1:
                break
        return y0 + (y1 - y0) * (x - x0) / (x1 - x0)

    def __call__(self, x):
        t = (clamp(x, self.a, self.b) - self.a) / self.h
        i = min(len(self.ys) - 2, int(t))
        return lerp(self.ys[i], self.ys[i + 1], t - i)


class Design:
    """Everything derived from the params: grid lines and the surface functions."""

    def __init__(self, p, body_type):
        sh = p.get("shape", {})
        self.p, self.body_type = p, body_type
        L = self.L = p["length"]
        H = self.H = p["height"]
        self.Wh = p["width"] / 2
        self.rear = p["rear_type"]
        self.R = p["wheel_diameter"] / 2
        self.Ra = self.R + 0.045
        self.xf = p["front_overhang"]
        self.xr = self.xf + p["wheelbase"]
        zb = self.zb = p["ground_clearance"] + 0.02
        self.zabs = (zb,) + tuple(zb + v for v in sh.get("levels", (0.045 if sh.get("cladding") else 0.03, 0.15, 0.27, 0.40)))
        self.up = tuple(sh.get("upper_levels", (0.36, 0.70))) + (1.0,)     # levels 5..7 between level 4 and the shoulder
        # The front and the rear face have their own level heights (levels 1..6 at the centre line, traced from photos);
        # along the body side they blend into the regular ones before the wheel arches.
        self.lev_f, self.lev_r = sh.get("front_levels"), sh.get("rear_levels")
        self.edge_r = sh.get("edge", (0.045, 0.05))        # how far level 7 sits under the hood edge and under the deck edge
        self.rb_l = sh.get("rear_bumper_level", TAIL_L)    # level of the rear bumper's upper edge
        self.rear_low = sh.get("rear_dark_rows", 2)        # rows of the dark insert low in the rear bumper
        self.intake_rows = tuple(sh.get("intake_rows", (1, 2)))
        self.vent = sh.get("corner_vent")                  # [from station, to station, from row, to row]: opening round each front corner
        self.plate_recess = bool(sh.get("plate_recess"))   # pressed-in panel for the rear plate
        self.hl_end = sh.get("headlight_end", "n5")        # station where the headlight ends on the fender
        self.hl_sweep = sh.get("headlight_sweep", 1.3)     # how late the headlight's lower edge sweeps up to its tail
        self.tl_top = bool(sh.get("taillight_tall"))       # the taillight runs up to the deck edge
        self.tl_hi = sh.get("taillight_top", NL)           # level where the taillight ends; body colour above it
        self.tl_end = sh.get("taillight_end", "t4")        # station the taillight wraps forward to on the body side
        # face and tail layout, in grid levels and columns
        self.grille_l = tuple(sh.get("grille", GRILLE_L))
        self.hex = sh.get("grille_hex", (1.0, 1.0, 5))     # grille width factor at its bottom and top, and its widest level
        self.slats = sh.get("slats", "h")
        self.intake_j = sh.get("intake_column", INTAKE_J)  # the front intake runs out to this bumper column
        self.face_f = sh.get("face_columns", FACE_F)
        self.tail_f = sh.get("tail_columns")               # the same for the rear face; default: the regular columns
        self.flat_tail = bool(sh.get("flat_tail"))
        # tall vans: where the greenhouse wall rows end, how many of them are side glass, which of them are rear glass,
        # how wide the rear window's side frame is, and how many wall rows of the rear corner the taillight takes
        self.wall_t = tuple(sh.get("wall_t", WALL_T))
        self.side_rows = sh.get("side_glass_rows", NM - 1)
        self.rear_rows = tuple(sh.get("rear_glass_rows", (0, NM - 1)))
        self.rear_frame = sh.get("rear_frame", 0.04)
        self.rear_cols = sh.get("rear_glass_columns", JH - 1)   # a soft top's rear window is narrower than the top
        self.tl_wall = sh.get("taillight_wall", 0)
        self.hood_l = sh.get("hood_face")                  # from this level up, the middle of the front face is hood
        self.crease = sh.get("hood_crease", 0.006)          # height of the two hood creases; 0 for a plain hood
        # cosine of the angle up to which neighbouring faces are shaded as one surface; lower it for a body whose nose
        # rolls into the hood in a single step, so the roll is shaded round and not as a fold
        self.soft = sh.get("soft_edges", 0.75)
        self.crown_max = sh.get("hood_crown", 0.10)        # how far the hood's centre line may rise above the shoulder, ahead of the cowl
        self.ridge_x0 = sh.get("ridge_start", 0.0)         # the body side's character line fades in from here
        self.ridge_x1 = sh.get("ridge_end", L)             # and has faded out again by here
        self.fan_short = bool(sh.get("fan_short"))          # wheel arch fans split along the shorter diagonal
        self.side_normals = bool(sh.get("side_normals"))    # body side shaded with the normals of its smooth surface
        self.low_l = sh.get("low_layout_level", LOW_L)     # front face levels up to here use the bumper column layout
        self.intake_lean = sh.get("intake_lean", (1.10, 0.92))   # width factor of the centre opening at its bottom and top
        self.corner_pockets = sh.get("corner_pockets", True)     # pockets beside the centre opening
        self.grille_j = sh.get("grille_columns", LIGHT_J)  # the grille takes the face columns up to here; a body-colour rim may fill the rest
        self.body_cells = sh.get("bumper_body", ())        # [row, from column, to column]: front bumper cells that keep the body colour
        # face_lean [[level, factor], ...]: how far out the headlights' inner edge sits at each face level, traced from the
        # front photo. It replaces the grille hexagon: slanted lamps, a nose that tapers, a grille with leaning sides.
        self._lean, lean = None, sh.get("face_lean")
        if lean:
            self.hex = (lean[0][1], lean[-1][1], None)
        self.recess = dict(RECESS)
        if "headlight_floor" in sh:          # reflector colour behind the clear cover
            self.recess["headlight"] = RECESS["headlight"][:3] + (sh["headlight_floor"],)
        if "grille_wall" in sh:              # rim of the grille opening; chrome by default
            self.recess["front_grille"] = RECESS["front_grille"][:2] + (sh["grille_wall"],)
        self.hl_l = sh.get("headlight_level", HEADLIGHT_L)
        # wedge-shaped lights: the headlight's lower edge rises by the first value at the grille and drops by the second
        # at the corner; the taillight's lower edge rises by tl_wedge toward the middle of the car
        self.hl_wedge = sh.get("headlight_wedge", (0.0, 0.0))
        self.tl_wedge = sh.get("taillight_wedge", 0.0)
        self.hl_top = bool(sh.get("headlight_tall"))
        self.hl_hi = sh.get("headlight_top", NL)           # level where the headlight ends; body colour above it
        self.hl_tip = sh.get("headlight_tip", 0.055)       # height of the headlight where it ends on the fender       # the outer part of the headlight runs up into the shoulder
        self.step_r, self.step_z = 0.0, 0.0
        self.hl_skip = sh.get("headlight_split")           # a body-colour row that splits the headlight in two units
        self.hl_side = self.hl_skip + 1 if self.hl_skip else self.hl_l   # only the upper unit wraps round the corner
        self.tl_l, self.tail_j = sh.get("taillight", (TAIL_L, LIGHT_J))
        self.drl_top = sh.get("drl") == "top"              # daytime running strip along the upper edge of the headlight
        self.tail_sign = sh.get("tail_sign", "c" if sh.get("taillight_c") else "bar")   # bar, hook or c
        self.tl_skip = sh.get("taillight_c")               # row left out of the inner part of the taillight: a C shape
        self.arch_n = sh.get("arch_square", 2.0)           # superellipse exponent of the wheel arch; 2 is a circle
        self.nose_h = sh.get("nose_height", 0.515 * H)
        self.cowl_h = sh.get("cowl_height", 0.675 * H)
        self.belt_h = sh.get("belt_height", 0.70 * H)
        self.tail_h = sh.get("tail_height", self.belt_h)
        self.bow_ws = sh.get("windshield_bow", 0.20)
        self.bow_rw = sh.get("rear_window_bow", 0.12)
        self.bow_f, self.bow_r = sh.get("nose_bow", 0.09), sh.get("tail_bow", 0.04)
        self.crown_r, self.sag_f, self.sag_r = 0.045, 0.03, sh.get("roof_drop", 0.05)
        self.run_f = (H - self.crown_r - self.sag_f - self.cowl_h) / math.tan(math.radians(p["windshield_angle"]))
        self.run_r = (H - self.crown_r - self.sag_r - self.belt_h) / math.tan(math.radians(p["rear_window_angle"]))
        closed = self.rear in ("hatch", "van_box")       # greenhouse runs to the tail
        self.rear_lid = "trunk_lid" if self.rear == "trunk" else "tailgate"
        zs = zones.zones_for(body_type)
        # zones this body type lacks fall back on a neighbour: a soft top has no pillars (all of it is the roof), a two-door
        # car no rear door (None: the quarter panel), a panel van sheet metal where a car has its rear side glass
        self.rear_pillar = next((z for z in ("d_pillar", "c_pillar") if z + "_left" in zs), "roof")
        self.b_pillar = "b_pillar" if "b_pillar_left" in zs else self.rear_pillar
        self.door_r = next((z for z in ("door_rear", "sliding_door") if z + "_left" in zs), None)
        self.side_glass = "window_rear_left" in zs
        self.island = closed and self.rear_pillar == "d_pillar"   # quarter glass between the C and D pillars
        self.clad = bool(sh.get("cladding"))                      # black plastic arch, sill and bumper trims
        self.band = 0.06 if self.clad else ARCH_BAND
        self.low = 2 if self.clad else 1                          # side levels below this are dark
        self.tints = dict(PANEL_TINT, c_pillar="black") if self.island else dict(PANEL_TINT)
        if sh.get("a_pillar") == "black":
            self.tints["a_pillar"] = "black"
        self.tints.update(sh.get("tints", {}))                    # zone: palette name, or null for body colour

        # --- stations: named lines first (earlier names win a merge), then fill the gaps
        blk = self.Ra + self.band + 0.042
        fa0, fa1, ra0, ra1 = self.xf - blk, self.xf + blk, self.xr - blk, self.xr + blk
        xA = p["hood_length"] + self.bow_ws
        xC = L if closed else xA + self.run_f + p["roof_length"] + self.run_r
        # Traced profiles (shape.profile): tables of points read off a side photo of the reference car, in metres from
        # the nose and the ground. They replace the parametric curves they name:
        #   top       upper silhouette on the centre line: hood, roof, deck      [x, z]
        #   shoulder  upper edge of the body side: fender, belt line, quarter    [x, z]
        #   nose/tail how far the front/rear face sits back from its foremost point at each height   [z, dx]
        #   roof_x    where the roof starts and ends on the centre line; glass_base_x: foot of the rear window
        pr = sh.get("profile", {})
        self.top = Curve(pr["top"], 0.05) if "top" in pr else None
        self.shoulder = Curve(pr["shoulder"], 0.25) if "shoulder" in pr else None
        self.nose = Curve(pr["nose"], 0.03) if "nose" in pr else None
        self.tail = Curve(pr["tail"], 0.03) if "tail" in pr else None
        self.top_x = (pr["top"][0][0], pr["top"][-1][0]) if self.top else None
        #   plan_front/plan_rear  outline seen from above: [distance from the nose or tail, fraction of the half width]
        self.plan_f = Curve(pr["plan_front"], 0.03) if "plan_front" in pr else None
        self.plan_r = Curve(pr["plan_rear"], 0.03) if "plan_rear" in pr else None
        self.plan_x = (pr["plan_front"][-1][0], pr["plan_rear"][-1][0]) if self.plan_f else None
        if "roof_x" in pr:
            self.run_f = pr["roof_x"][0] + 0.6 * self.bow_ws - xA
            if not closed:
                xC = pr["glass_base_x"] - self.bow_rw
                self.run_r = xC - (pr["roof_x"][1] - 0.6 * self.bow_rw)
            else:
                self.run_r = L - sh.get("tail_lean", 0.09) - (pr["roof_x"][1] - 0.6 * self.bow_rw)
        xB = sh.get("b_pillar_x", self.xf + 0.61 * p["wheelbase"])
        cluster = (0.0, 0.04, 0.12, 0.27, 0.48, 0.72)
        req = [("n%d" % k, f * fa0) for k, f in enumerate(cluster)]
        req += [("t%d" % k, L - f * (L - ra1)) for k, f in enumerate(cluster)]
        req += [("A", xA), ("Ap", xA + PILLAR),      # the windshield foot wins over the arch and door lines next to it
                ("fa0", fa0), ("fa1", fa1), ("ra0", ra0), ("ra1", ra1), ("d1", fa1 + 0.05), ("Bm", xB - 0.045), ("B", xB), ("Bp", xB + 0.045),
                ("d3", self.xr + sh.get("rear_door", -0.15)), ("C", xC)]
        if self.island:
            req += [("Cp", req[-2][1] + 0.07), ("Dm", xC - sh.get("rear_pillar", 0.24))]
        if "front_door_x" in sh:             # cab-forward vans: the front door starts over the wheel arch
            req.append(("df", sh["front_door_x"]))
        named, line = [], {}
        for name, x in req:
            # nose and tail cluster lines are closely spaced on purpose and never merge
            hit = None if name[0] in "nt" else next((v for v in named if abs(v - x) < 0.04), None)
            if hit is None:
                named.append(x)
                hit = x
            line[name] = hit
        named.sort()
        xs = []
        for a, b in zip(named, named[1:]):
            in_arch = (fa0 - 1e-6 <= a and b <= fa1 + 1e-6) or (ra0 - 1e-6 <= a and b <= ra1 + 1e-6)
            n = math.ceil((b - a) / (STEP_ARCH if in_arch else STEP) - 1e-6)
            if a == line["A"] and b == line["Ap"]:
                n = 1                        # the A pillar is one cell wide
            xs += [a + (b - a) * k / n for k in range(n)]
        xs.append(named[-1])
        self.xs = xs
        self.i = i = {name: min(range(len(xs)), key=lambda k: abs(xs[k] - x)) for name, x in line.items()}
        self.iA, self.iC = i["A"], i["C"]
        self.i_door = i.get("df", i["d1"])   # front edge of the front door
        self.i_fender = max(i["d1"], self.i_door)   # the front fender runs back to here above the sill
        self.xA, self.xC = xs[self.iA], xs[self.iC]
        assert i["Ap"] == self.iA + 1 and i["A"] < i["Bm"], {k: (i[k], round(xs[i[k]], 3)) for k in ("fa1", "d1", "A", "Ap", "Bm", "Bp", "d3", "C")}
        assert i["Ap"] == self.iA + 1 and i["A"] < i["Bm"] < i["Bp"] < i["d3"] <= self.iC, "door lines out of order"
        assert not self.island or i["d3"] < i["Cp"] < i["Dm"] < self.iC, "quarter glass lines out of order"
        # width over which the side wall lines run parallel to the rear window
        self.pillar_r = self.xC - xs[i["Dm"]] if self.island else sh.get("rear_pillar", 0.30)
        if not closed:
            assert self.xC + self.bow_rw + 0.25 < L, "roof_length leaves no room for the rear deck"

        # --- profiles
        self.a_rf, self.a_rr = xs[i["n4"]], L - xs[i["t2"]]      # hood / deck roll-over lengths
        self.d_rf = 0.075
        self.x_fa1, self.x_ra0 = xs[i["fa1"]], xs[i["ra0"]]
        self.d_rr = 0.03 if self.rear == "trunk" else 0.0
        self.af, self.ar = 0.92 * fa0, min(0.5, 0.85 * (L - ra1))  # plan corner lengths
        self.p0f, self.p0r = sh.get("nose_square", 0.62), sh.get("tail_square", 0.72)
        if self.plan_f:
            self.p0f, self.p0r = pr["plan_front"][0][1], pr["plan_rear"][0][1]
        self.fade_f, self.fade_r = fa0, L - ra1                  # end shaping stays clear of the arches
        xA, xC = self.xA, self.xC
        self.hsh = Curve([(0, self.nose_h), (xA, self.cowl_h), (xC, self.belt_h), (L, self.tail_h)], 0.25)
        # shoulder radius and top strip width change over long, soft blends: short ones read as dents in glossy paint
        e0, e1 = self.edge_r
        pts = [(0, e0), (.15, e0), (.55 * xA, .06), (xA, .035), (xC, .035)]
        pts += [(xC + .1, e1), (L, e1)] if xC > L - .7 else [(xC + .25, .045), (L, e1)]      # long, even blend along the deck
        self.rs = Curve(pts, 0.2)
        ss = [(0, .03), (.4, .05), (xA - .7, .05), (xA - .1, .014), (xC + .1, .014)]
        ss += [(xC + .6, .09), (L, .09)] if xC + .6 < L else [(L, .014 + .076 * (L - xC - .1) / .5)] if xC + .1 < L else []
        self.ss = Curve(ss, 0.25)
        self.crown = Curve([(0, .05), (xA - .3, .06), (xA, .03), (L, .03)], 0.2)
        self.wx0 = xA - 0.6 * (xA - self.a_rf)                   # where the cowl bow starts on the hood
        self.wx1 = xC + 0.6 * (xs[i["t2"]] - xC)
        self.end_f = (zb + 0.30, self.h_eff(0) + self.crown(0), sh.get("nose_lean", 0.06), 0.07)
        self.end_r = (zb + 0.32, self.h_eff(L) + self.crown(L),
                      sh.get("tail_lean", {"trunk": 0.08, "hatch": 0.09}.get(self.rear, 0.02)), 0.08)

        def table(lev, x):
            """Level heights 0..4 and the fractions of levels 5..7 for one end of the car."""
            if not lev:
                return self.zabs, self.up
            za = self.h_eff(x) - self.rs(x)
            return (zb,) + tuple(lev[:4]), ((lev[4] - lev[3]) / (za - lev[3]), (lev[5] - lev[3]) / (za - lev[3]), 1.0)
        self.tab = (self.zabs, self.up), table(self.lev_f, 0.0), table(self.lev_r, L)

        # --- greenhouse
        self.xC_side = self.top_pt(self.iC, JH)[0]
        self.rho = 1 - sh.get("tumblehome", 0.19) / self.cols(xs[i["B"]])[JH]
        self.bow_tf, self.bow_tr = 0.6 * self.bow_ws, 0.6 * self.bow_rw
        self.xt0, self.xt1 = self.xtop(self.iA), self.xtop(self.iC)
        assert self.xt1 - self.xt0 > 0.5, "roof too short"
        self.roof_length = self.xt1 - self.xt0

        # --- wheel arches
        self.arch = {"f": self._arch(i["fa0"], i["fa1"], self.xf), "r": self._arch(i["ra0"], i["ra1"], self.xr)}
        # the body above the rear bumper sits back from it by a step
        self.step_z = self.lz(self.rb_l, L) - 0.05
        self.step_r = sh.get("tail_step", 0.0)
        if lean:
            self._lean = [(self.cap_z(True, l), f) for l, f in lean]
        else:
            self._hexz = tuple(self.cap_z(True, l) for l in (self.grille_l[0], self.hex[2], self.grille_l[1]))
        # lower edge of the rear plate: traced, or a little above the bumper
        self.plate_rz = sh.get("rear_plate_z", self.cap_z(False, self.rb_l) + sh.get("rear_plate", 0.07))
        self._pos = {}

    # ---- profiles --------------------------------------------------------------------

    def h_eff(self, x):
        """Shoulder line height (side view)."""
        if self.shoulder:
            return self.shoulder(clamp(x, 0.0, self.L))
        h = self.hsh(x)
        if x < self.xA:
            h += 0.02 * math.sin(math.pi * x / self.xA)
        return h - self.d_rf * ell(x / self.a_rf) - self.d_rr * ell((self.L - x) / self.a_rr)

    def plan(self, x):
        """Plan-view width factor: rounded front and rear corners."""
        if self.plan_f:                      # traced outline: half width as a fraction of the full one, by distance from each end
            return self.plan_f(min(x, self.plan_x[0])) * self.plan_r(min(self.L - x, self.plan_x[1]))
        p = 1.0
        if x < self.af:
            p *= self.p0f + (1 - self.p0f) * (1 - ell(x / self.af))
        if x > self.L - self.ar:
            p *= self.p0r + (1 - self.p0r) * (1 - ell((self.L - x) / self.ar))
        return p

    def w(self, x, z):
        """Half width of the body side at height z: tucked under at the sill, leaning in to the shoulder."""
        zf = (z - self.zb) / (self.h_eff(x) - self.zb)
        s = 1 - 0.045 * (1 - min(1.0, max(0.0, zf) / 0.30)) ** 2 - 0.012 * max(0.0, (zf - 0.5) / 0.5) ** 2
        hs = self.h_eff(x)
        zc = lerp(self.zabs[4], hs - self.rs(x), 0.70)      # shoulder crease runs along side level 6
        if z > zc:
            s -= 0.03 * (z - zc) / (hs - zc)
        # character line: a crisp ridge one sub-level wide along the crease, from headlight to taillight
        s += 0.009 * max(0.0, 1 - abs(z - zc) / (0.17 * (hs - self.rs(x) - self.zabs[4]))) * smooth((x - self.ridge_x0) / 0.3) * smooth((self.ridge_x1 - x) / 0.3)
        # pressed-in swage low on the doors
        s -= 0.008 * max(0.0, 1 - abs(z - self.zabs[3]) / 0.06) * smooth((x - self.x_fa1) / 0.2) * smooth((self.x_ra0 - x) / 0.2)
        return self.Wh * self.plan(x) * s

    def top_z(self, x):
        """Traced centre-line height at the actual position x."""
        return self.top(clamp(x, *self.top_x))

    def ztop(self, x, y):
        hs = self.h_eff(x)
        f = 1 - (y / self.w(x, hs)) ** 2.2
        if self.top:
            # the centre line follows the traced silhouette; grid points are shifted lengthwise by the glass bows and
            # by the nose and tail profiles, so the silhouette is read where the point actually ends up
            bw = 1 - clamp(y / (self.w(x, hs) - self.rs(x) - self.ss(x)), 0.0, 1.0) ** 2.2
            xa = x
            if x <= self.xA:
                xa -= self.bow_ws * bw * smooth((x - self.wx0) / (self.xA - self.wx0))
            elif self.rear == "trunk" and x >= self.xC:
                xa += self.bow_rw * bw * smooth((self.wx1 - x) / (self.wx1 - self.xC))
            xa += self.dx_end(x, 0.0, hs)
            cm = 0.10                        # the centre line may rise this far above the shoulder
            if self.crown_max != 0.10 and x < self.xA:
                # a hood traced higher than that keeps its height, and comes back to the limit at the windshield foot,
                # so the glass, the pillars and the belt line stay where they are
                cm = lerp(self.crown_max, 0.10, smooth((x - (self.xA - 0.35)) / 0.35))
            z = hs + (min(self.top_z(xa), hs + cm) - hs) * f
            if self.flat_tail and x > self.L - 1e-6:
                z = hs                       # upright tail: the window foot is level, whatever the table holds past the roof
        else:
            z = hs + self.crown(x) * f
        if x <= self.xA + 1e-6:
            # two creases running back from the grille corners along the third column line
            yh = self.w(x, self.h_eff(x)) - self.rs(x) - self.ss(x)
            cf = self.colf(x)
            z += self.crease * max(0.0, 1 - abs(y - cf[3] * yh) / (0.5 * (cf[3] - cf[2]) * yh)) * smooth(x / 0.15)
        return z

    def colf(self, x):
        """Where the first four top columns run, as fractions of the hood half width: the grille layout at the nose,
        fanning out to the regular one, so the hood creases start at the corners of the grille."""
        t = smooth(x / (0.6 * self.xA))
        c = [lerp(self.face_f[j] * self.hex[1], COL_F[j], t) for j in range(4)]
        if self.tail_f and x > self.L - 0.5:
            t = smooth((x - (self.L - 0.5)) / 0.5)
            c = [lerp(c[j], self.tail_f[j], t) for j in range(4)]
        return c

    def cols(self, x):
        """y of the top column lines 0..NJ-1 at station x."""
        yh = self.w(x, self.h_eff(x)) - self.rs(x) - self.ss(x)
        c = [f * yh for f in self.colf(x)]
        # the windshield and a lifting tailgate have a slim window frame: a wide flat one mirrors the ceiling lights
        frame = 0.035 if x <= self.xA + 1e-6 else self.rear_frame if self.rear != "trunk" and x > self.xC - 1e-6 else 0.075
        return c + [max(yh - frame, (c[3] + yh) / 2), yh, yh + self.ss(x)]

    def lz(self, l, x, lift=0.0):
        """Height of side level l at station position x. Level 7 is where the shoulder fillet starts; the levels below it
        come from the table of the nearer end of the car, blending into the regular one. lift moves the headlight's
        lower edge (level hl_side) up or down and squeezes the levels above it accordingly."""
        if l != int(l):
            return lerp(self.lz(int(l), x, lift), self.lz(int(l) + 1, x, lift), l - int(l))
        l = int(l)
        za = self.h_eff(x) - self.rs(x)
        if l >= NL - 1:
            return za
        wf = 1 - smooth(x / self.fade_f) if x < self.fade_f else 0.0
        wr = 1 - smooth((self.L - x) / self.fade_r) if x > self.L - self.fade_r else 0.0
        (zm, um), (zf, uf), (zr, ur) = self.tab

        def base(k):
            if k <= 4:
                return zm[k] + wf * (zf[k] - zm[k]) + wr * (zr[k] - zm[k])
            u = um[k - 5] + wf * (uf[k - 5] - um[k - 5]) + wr * (ur[k - 5] - um[k - 5])
            return lerp(base(4), za, u)
        z = base(l)
        if lift and l >= self.hl_side:
            z += (za - z) * lift / max(1e-6, za - base(self.hl_side))
        return z

    def hl_lift(self, f):
        """Lift of the headlight's lower edge across the front face: f runs from the grille edge (0) to the corner (1)."""
        return lerp(self.hl_wedge[0], -self.hl_wedge[1], smooth(f)) if f >= 0 else 0.0

    def hl_floor(self, y, yi, yo):
        """Height of the headlight's lower edge on the front face at lateral position y between yi and yo."""
        return self.lz(self.hl_side, 0.0, self.hl_lift(clamp((y - yi) / (yo - yi), 0.0, 1.0)))

    def hl_z(self, x):
        """Height of the headlight's lower edge along the body side."""
        return self.lz(self.hl_side, x, self.hl_taper(x))

    def hl_taper(self, x):
        """Headlight lower edge sweeps up toward its pointed tail, then the bumper seam drops back to the regular level."""
        x5 = self.xs[self.i[self.hl_end]]
        x6 = self.xf if self.hl_end == "fa0" else self.xs[self.i["fa0"]]
        x = max(0.0, x)
        if x >= x6:
            return 0.0
        top = self.h_eff(x5) - self.rs(x5) - self.hl_tip - self.lz(self.hl_side, x5)
        drop = self.hl_wedge[1]
        return (top + drop) * (x / x5) ** self.hl_sweep - drop if x < x5 else top * (1 - smooth((x - x5) / (x6 - x5)))

    @staticmethod
    def _end_prof(z, zb, zbp, ztop, lean, tuck):
        if z >= zbp:
            return lean * min(1.6, (z - zbp) / (ztop - zbp)) ** 1.7
        return tuck * ((zbp - z) / (zbp - zb)) ** 2

    def dx_end(self, x, y, z):
        """Lengthwise shaping of nose and tail: bumper profile in side view, bow in plan."""
        d = 0.0
        if x < self.fade_f:
            d += (1 - smooth(x / self.fade_f)) * (
                (self.nose(z) if self.nose else self._end_prof(z, self.zb, *self.end_f)) + self.bow_f * min(1.0, y / (self.Wh * self.p0f)) ** 2)
        if x > self.L - self.fade_r:
            d -= (1 - smooth((self.L - x) / self.fade_r)) * (
                (self.tail(z) if self.tail else self._end_prof(z, self.zb, *self.end_r)) + self.bow_r * min(1.0, y / (self.Wh * self.p0r)) ** 2
                + self.step_r * smooth((z - self.step_z) / 0.05))
        return d

    # ---- surface points (left half; y is mirrored for the right) ---------------------

    def side_xyz(self, x, z):
        y = self.w(x, z)
        return (x + self.dx_end(x, y, z), y, z)

    def side_normal(self, key):
        """Outward normal of the smooth body side at a vertex that lies on it, or None for any other vertex: grid points
        up to where the shoulder fillet starts, and the rings of a wheel arch fan up to the first ring of the flare. Averaging the
        slim triangles of a fan gives every vertex a slightly different normal, and glossy paint shows that as ripples."""
        kind, sd = key[0], key[-1]
        if kind == "s" and key[2] <= NL - 1 and 0 < key[1] < len(self.xs) - 1:     # not the corners, which round into the end faces
            x = self.xs[key[1]]
            z = self.lz(key[2], x, self.hl_taper(x))
        elif kind == "am" or (kind == "af" and key[3] == 0):
            x, _, z = self.arch[key[1]]["mids"][key[3] - 1][key[2]] if kind == "am" else self.arch[key[1]]["rings"][0][key[2]]
            if z <= self.zb + 1e-6:
                return None                  # the foot of the arch, on the sill's lower edge
        else:
            return None
        e = 0.004
        (ax, ay, az), (bx, by, bz) = self.side_xyz(x + e, z), self.side_xyz(x - e, z)
        (cx, cy, cz), (fx, fy, fz) = self.side_xyz(x, z + e), self.side_xyz(x, z - e)
        u, v = (ax - bx, ay - by, az - bz), (cx - fx, cy - fy, cz - fz)
        n = (u[2] * v[1] - u[1] * v[2], u[0] * v[2] - u[2] * v[0], u[1] * v[0] - u[0] * v[1])      # v x u: away from the car
        ln = math.sqrt(sum(a * a for a in n))
        return [n[0] / ln, n[1] / ln * sd, n[2] / ln]

    def side_pt(self, i, l):
        x = self.xs[i]
        hs, r = self.h_eff(x), self.rs(x)
        if l <= NL - 1:
            return self.side_xyz(x, self.lz(l, x, self.hl_taper(x)))
        return self._shoulder(x, (l - (NL - 1)) / 2)

    def _shoulder(self, x, t):
        """Fillet between side and top: a quadratic arc from side level NL-1 (t=0) to the last top column (t=1)."""
        hs, r = self.h_eff(x), self.rs(x)
        we = self.w(x, hs)
        a, b, c = (1 - t) ** 2, 2 * t * (1 - t), t * t
        y = a * self.w(x, hs - r) + b * we + c * (we - r)
        z = a * (hs - r) + b * hs + c * self.ztop(x, we - r)
        return (x + self.dx_end(x, y, z), y, z)

    def col(self, x, j):
        """y of top column j, which may be fractional."""
        ys = self.cols(x)
        a = min(int(j), len(ys) - 2)
        return lerp(ys[a], ys[a + 1], j - a)

    def top_pt(self, i, j):
        x = self.xs[i]
        if j > NJ - 1:
            return self._shoulder(x, 1 - (j - (NJ - 1)) / 2)
        ys = self.cols(x)
        y = self.col(x, j)
        z = self.ztop(x, y)
        bow = 1 - clamp(y / ys[JH], 0.0, 1.0) ** 2.2   # windshield and rear window bases are bowed in plan
        dx = 0.0
        if bow > 0 and x <= self.xA + 1e-6:
            dx = -self.bow_ws * bow * smooth((x - self.wx0) / (self.xA - self.wx0))
        elif bow > 0 and self.rear == "trunk" and x >= self.xC - 1e-6:
            dx = self.bow_rw * bow * smooth((self.wx1 - x) / (self.wx1 - self.xC))
        return (x + dx + self.dx_end(x, y, z), y, z)

    def cap_z(self, front, l, y=0.0):
        """Height of cap level l at lateral position y."""
        x = 0.0 if front else self.L
        return self.ztop(x, abs(y)) if l >= NL else self.lz(l, x)

    def hexf(self, z):
        """Width factor of the grille at height z: 1 at its widest level, less at its bottom and top."""
        if self._lean:
            pts = self._lean
            for (z0, f0), (z1, f1) in zip(pts, pts[1:]):
                if z <= z1:
                    return lerp(f0, f1, clamp((z - z0) / max(1e-6, z1 - z0), 0.0, 1.0))
            return pts[-1][1]
        zl, zm, zh = self._hexz
        if z < zm:
            return lerp(self.hex[0], 1.0, clamp((z - zl) / max(1e-6, zm - zl), 0.0, 1.0))
        return lerp(1.0, self.hex[1], clamp((z - zm) / max(1e-6, zh - zm), 0.0, 1.0))

    def cap_y(self, front, j, z, low=False):
        """Lateral position of cap column j at height z; the grille edge leans in toward the bottom.

        low: the bumper layout, where the columns frame the centre opening and the corner pockets.
        """
        x = 0.0 if front else self.L
        if low:
            # the centre opening is a trapezoid, wider at the bottom
            z1, z2 = self.lz(1, x), self.lz(2, x)
            lean = lerp(*(self.intake_lean if front else (1.10, 0.92)), clamp((z - z1) / (z2 - z1), 0.0, 1.0)) if j == (self.intake_j if front else INTAKE_J) else 1.0
            f = LOW_F[j] * lean
            if front and j < self.intake_j < len(LOW_F):    # an opening that leans in far must not cross the columns inside it
                f = min(f, 0.93 * LOW_F[self.intake_j] * lerp(*self.intake_lean, clamp((z - z1) / (z2 - z1), 0.0, 1.0)))
            return f * self.w(x, z)
        ys = self.cols(x)
        whs = self.w(x, self.h_eff(x))
        if not front:
            return ys[j] / whs * self.w(x, z)
        # the grille edge (column LIGHT_J) bulges with the hexagon; the columns inside follow it in proportion and the
        # ones outside keep their place between it and the corner
        y3 = ys[LIGHT_J] / whs * self.w(x, z) * self.hexf(z) / self.hex[1]
        if j <= LIGHT_J:
            return y3 * self.face_f[j] / self.face_f[LIGHT_J]
        return lerp(y3, self.w(x, z), (ys[j] - ys[LIGHT_J]) / (whs - ys[LIGHT_J]))

    def cap_pt(self, e, j, l):
        x = self.xs[e]
        p = q = None
        ll = self.low_l if e == 0 else LOW_L
        if j != int(j):                      # between two columns (the last one is the body side)
            a = int(j)
            p, q, f = self.cap_pt(e, a, l), self.side_pt(e, l) if a + 1 == NJ else self.cap_pt(e, a + 1, l), j - a
        elif l > NL - 1:                     # top row, up to the hood or deck edge
            p, q, f = self.cap_pt(e, j, NL - 1), self.top_pt(e, j), l - (NL - 1)
        elif ll < l < ll + 1:                # the column layout changes over this row
            p, q, f = self.cap_pt(e, j, ll), self.cap_pt(e, j, ll + 1), l - ll
        if p:
            y, z = lerp(p[1], q[1], f), lerp(p[2], q[2], f)
        else:
            j = int(j)
            z = self.lz(l, x, self.hl_lift((j - LIGHT_J) / (NJ - LIGHT_J)) if e == 0 else 0.0)
            if e and self.tl_wedge:
                z += self.tl_wedge * max(0.0, 1 - abs(l - self.tl_l)) * (1 - smooth((j - self.tail_j) / (JH - self.tail_j)))
            if l == NL - 1:                  # a hood edge that dips below the shoulder would fold the top row and turn its pocket inside out
                z = min(z, self.top_pt(e, j)[2] - TOP_ROW)
            y = self.cap_y(e == 0, j, z, l <= ll)
        return (x + self.dx_end(x, y, z), y, z)

    def glass_xyz(self, front, b, t):
        """Point on the windshield or rear window: b across (-1 right .. 1 left), t up (0 base .. 1 roof edge)."""
        f = 1 - abs(b) ** 2.2
        if front:
            yh = self.cols(self.xA)[JH]
            base = (self.xA - self.bow_ws * f, b * yh, self.ztop(self.xA, abs(b) * yh))
            xt = self.xt0 - self.bow_tf * f
            top = (xt, b * yh * self.rho, (self.top_z(xt) if self.top else self.H - self.sag_f) - self.crown_r * b * b)
        else:
            yh = self.cols(self.xC)[JH]
            y, bow = abs(b) * yh, self.bow_rw if self.rear == "trunk" else 0.0
            z = self.ztop(self.xC, y)
            base = (self.xC + bow * f + self.dx_end(self.xC, y, z), b * yh, z)
            xt = self.xt1 + self.bow_tr * f
            top = (xt, b * yh * self.rho, (self.top_z(xt) if self.top else self.H - self.sag_r) - self.crown_r * b * b)
        return tuple(lerp(base[k], top[k], t) for k in range(3))

    def windshield_xyz(self, b, t):
        return self.glass_xyz(True, b, t)

    def wall_uv(self, u, t):
        """Point on the left greenhouse side wall: u is a fractional station index, t runs up to the roof."""
        i = min(int(u), len(self.xs) - 2)
        p, q = self.wall_at(i, JH, t), self.wall_at(i + 1, JH, t)
        return tuple(lerp(p[k], q[k], u - i) for k in range(3))

    def roof_uv(self, u, b):
        """Point on the roof: u is a fractional station index, b runs across (-1 right .. 1 left)."""
        i = min(int(u), self.iC - 1)
        p, q = self.roof_b(i, abs(b)), self.roof_b(i + 1, abs(b))
        r = [lerp(p[k], q[k], u - i) for k in range(3)]
        return (r[0], math.copysign(r[1], b), r[2])

    def cap_xyz(self, front, y, z):
        """Continuous point on the front or rear face (for parts mounted on it)."""
        x = 0.0 if front else self.L
        return (x + self.dx_end(x, abs(y), z), y, z)

    # ---- greenhouse ------------------------------------------------------------------

    @staticmethod
    def _g(d, w=PILLAR):
        return d if d <= w else w + 0.12 * (d - w)

    def _wall_x(self, i, t, base_x):
        """Side wall lines stay vertical until they meet the raked A or C line, then follow it."""
        x = self.xs[i]
        front = max(base_x, self.xA + t * self.run_f + self._g(x - self.xA))
        if self.rear == "trunk":
            return min(front, self.xC_side - t * self.run_r - self._g(self.xC - x))
        # greenhouse up to the tail: lines inside the rear pillar run parallel to the rear window, further forward they straighten up
        lean = clamp(1 - (self.xC - x - self.pillar_r) / max(0.6, 1.5 * self.run_r), 0.0, 1.0)
        return min(front, base_x - t * self.run_r * lean) if lean else front

    def xtop(self, i):
        return self._wall_x(i, 1.0, self.xs[i] if self.rear == "trunk" else self.top_pt(i, JH)[0])

    def roof_xyz(self, i, j):
        x = self.xs[i]
        return self.roof_b(i, self.col(x, j) / self.cols(x)[JH])

    def roof_b(self, i, b):
        """Roof point at station i, b of the way from the centre line to the side edge."""
        a = (self.xtop(i) - self.xt0) / (self.xt1 - self.xt0)
        x = self.xtop(i) - self.bow_tf * (1 - b ** 2.2) * (1 - a) ** 3 + self.bow_tr * (1 - b ** 2.2) * a ** 3
        sag = self.sag_f * ((0.4 - a) / 0.4) ** 2 if a < 0.4 else self.sag_r * ((a - 0.4) / 0.6) ** 2
        return (x, b * self.cols(self.xs[i])[JH] * self.rho, (self.top_z(x) if self.top else self.H - sag) - self.crown_r * b * b)

    def wall_pt(self, i, j, m):
        if m > NM - 1:                       # last row, up to the roof border
            p, q = self.wall_at(i, j, self.wall_t[NM - 1]), self.roof_pt(i, j)
            return tuple(lerp(p[k], q[k], m - (NM - 1)) for k in range(3))
        a = min(int(m), NM - 2)
        return self.wall_at(i, j, lerp(self.wall_t[a], self.wall_t[a + 1], m - a))

    def wall_at(self, i, j, t):
        if JH - 1 < j < JH:                  # pillar column: blend into the side wall
            p, q = self.wall_at(i, JH - 1, t), self.wall_at(i, JH, t)
            return tuple(lerp(p[k], q[k], j - (JH - 1)) for k in range(3))
        base, top = self.top_pt(i, j), self.roof_xyz(i, j)
        x, y, z = (lerp(base[k], top[k], t) for k in range(3))
        if j == JH:
            x = self._wall_x(i, t, base[0])
            y += 0.015 * 4 * t * (1 - t)       # side glass curvature
        return (x, y, z)

    def roof_pt(self, i, j):
        if JH - 1 < j < JH:
            p, q = self.roof_pt(i, JH - 1), self.roof_pt(i, JH)
            return tuple(lerp(p[k], q[k], j - (JH - 1)) for k in range(3))
        if self.iA < i < self.iC and j < JH:
            return self.roof_xyz(i, j)
        # roof border: middle of the fillet between wall and roof
        a, c = self.wall_pt(i, j, NM - 1), self.roof_xyz(i, j)
        b = self.roof_xyz(i + (i == self.iA) - (i == self.iC), j - (j == JH))
        return tuple(0.25 * a[k] + 0.5 * c[k] + 0.25 * b[k] for k in range(3))

    # ---- wheel arches ----------------------------------------------------------------

    def _arch(self, i0, i1, xc):
        lt = next((l for l in (5, 6, 7) if self.lz(l, xc) >= self.R + self.Ra + self.band + 0.022), None)
        assert lt, "wheel arch does not fit under the shoulder line"
        border = ([(i0, l) for l in range(lt + 1)] + [(i, lt) for i in range(i0 + 1, i1 + 1)]
                  + [(i1, l) for l in range(lt - 1, -1, -1)])
        end = math.asin((self.R - self.zb) / self.Ra)
        ang = []
        for i, l in border:
            x = self.xs[i]
            a = math.atan2(self.lz(l, x) - self.R, x - xc)
            ang.append(a + 2 * math.pi if a < -math.pi / 2 else a)
        ang[0], ang[-1] = math.pi + end, -end
        assert all(a > b for a, b in zip(ang, ang[1:])), "wheel arch fan is not monotonic"
        ang = [a for p, q in zip(ang, ang[1:]) for a in (p, (p + q) / 2)] + [ang[-1]]
        # rings from the untouched body side (so the fan shades like the panel around it) to the arch edge;
        # the flare eases in, so the surface stays smooth up to the edge
        rings = [[] for _ in range(FLARE_N + 1)]
        sq = [(abs(math.cos(a)) ** self.arch_n + abs(math.sin(a)) ** self.arch_n) ** (-1 / self.arch_n) for a in ang]   # squared-off corners
        for a, f in zip(ang, sq):
            for n, ring in enumerate(rings):
                t = n / FLARE_N
                rad = self.Ra * f + self.band * (1 - t)
                x, y, z = self.side_xyz(xc + rad * math.cos(a), max(self.zb, self.R + rad * math.sin(a)))
                ring.append((x, y + ARCH_FLARE * t * t, z))
        # rings between the block border and the flare, on the true body side
        bp = []
        for i, l in border:
            x = self.xs[i]
            bp.append((x, self.lz(l, x, self.hl_taper(x))))
        mids = [[] for _ in range(FAN_N - 1)]
        for e, a in enumerate(ang):
            rad = self.Ra * sq[e] + self.band
            b = bp[e // 2] if e % 2 == 0 else tuple((u + v) / 2 for u, v in zip(bp[e // 2], bp[e // 2 + 1]))
            f = (xc + rad * math.cos(a), max(self.zb, self.R + rad * math.sin(a)))
            for n, ring in enumerate(mids, 1):
                ring.append(self.side_xyz(lerp(b[0], f[0], n / FAN_N), lerp(b[1], f[1], n / FAN_N)))
        return {"i0": i0, "i1": i1, "lt": lt, "xc": xc, "border": border, "pts": rings[-1], "rings": rings, "mids": mids}

    def in_arch(self, i, l):
        return any(a["i0"] <= i < a["i1"] and l < a["lt"] for a in self.arch.values())

    # ---- vertex lookup ---------------------------------------------------------------

    def pos(self, key):
        p = self._pos.get(key)
        if p is None:
            kind, sd = key[0], key[-1]
            if kind == "s":
                q = self.side_pt(key[1], key[2])
            elif kind == "t":
                q = self.top_pt(key[1], key[2])
            elif kind == "c":
                q = self.cap_pt(key[1], key[2], key[3])
            elif kind == "g":
                q = self.wall_pt(key[1], key[2], key[3])
            elif kind == "r":
                q = self.roof_pt(key[1], key[2])
            elif kind == "fl":
                q = (self.side_pt(key[1], 0)[0], 0.0, self.zb)
            elif kind == "fi":             # floor edge along the inside of a wheel well
                q = (self.side_pt(key[1], 0)[0], self.w(self.arch[key[2]]["xc"], self.R) - LINER, self.zb)
            elif kind == "hub":            # centre of the wall that closes the wheel well behind the tyre
                xc = self.arch[key[1]]["xc"]
                q = (xc, self.w(xc, self.R) - LINER, self.R)
            elif kind == "af":
                q = self.arch[key[1]]["rings"][key[3]][key[2]]
            elif kind == "am":
                q = self.arch[key[1]]["mids"][key[3] - 1][key[2]]
            else:
                q = self.arch[key[1]]["pts"][key[2]]
                if kind in ("lp", "ln"):   # folded arch lip, then the liner
                    q = (q[0], q[1] - (LINER if kind == "ln" else ARCH_LIP), q[2])
            p = self._pos[key] = (q[0], q[1] * sd, q[2])
        return p


def build(d):
    """All grid cells of the shell as quads of vertex keys, tagged for the classifiers."""
    nx = len(d.xs)
    cells = []

    def add(keys, **tag):
        cells.append(dict(tag, keys=keys))

    def sub(n):
        """(cell, start, end) of every strip the n grid cells are split into."""
        return [(c, c + a / SUB, c + (a + 1) / SUB) for c in range(n) for a in range(SUB)]

    for sd in (1, -1):
        def S(i, l):
            return ("s", i, l, sd)

        def T(i, j):
            return S(i, NL) if j == NJ else ("t", i, j, sd if j else 0)

        def C(e, j, l):
            if j == NJ:
                return S(e, l)
            return T(e, j) if l == NL else ("c", e, j, l, sd if j else 0)

        def G(i, j, m):
            if m == 0:
                return T(i, j)
            return ("r" if m == NM else "g", i, j) + ((m,) if m < NM else ()) + (sd if j else 0,)

        for i in range(nx - 1):
            for l, a, b in sub(NL):
                if not d.in_arch(i, l):
                    add([S(i, a), S(i + 1, a), S(i + 1, b), S(i, b)], face="side", i=i, l=l, sd=sd,
                        tint="black" if l < d.low else None)     # dark lower lip all round
            for j, a, b in sub(NJ):
                if not (d.iA <= i < d.iC and j < JH):          # under the greenhouse
                    add([T(i, a), T(i, b), T(i + 1, b), T(i + 1, a)], face="top", i=i, j=j, sd=sd,
                        tint="black" if j == JH and d.iA <= i < d.iC else None)   # window seal along the belt
            arch = next((w for w, a in d.arch.items() if a["i0"] <= i < a["i1"]), None)
            if not arch:
                add([S(i, 0), S(i + 1, 0), ("fl", i + 1, 0), ("fl", i, 0)], face="floor", i=i, sd=sd, skin=False, tint="black")
            else:                            # the wheel well is open below; the floor runs past it on the inside
                add([("fi", i, arch, sd), ("fi", i + 1, arch, sd), ("fl", i + 1, 0), ("fl", i, 0)], face="floor", i=i, sd=sd, skin=False, tint="black")
        for e, end in ((0, "front"), (nx - 1, "rear")):
            for j, ja, jb in sub(NJ):
                for l, la, lb in sub(NL):
                    add([C(e, ja, la), C(e, jb, la), C(e, jb, lb), C(e, ja, lb)],
                        face="cap", end=end, j=j, l=l, sd=sd, tint="black" if l < (d.low if e == 0 else d.rear_low) else None)   # dark insert low in the rear bumper
        js = [a for _, a, _ in sub(JH)] + [JH]
        ring = ([(d.iA, j) for j in js] + [(i, JH) for i in range(d.iA + 1, d.iC + 1)] + [(d.iC, j) for j in js[-2::-1]])
        for a, b in zip(ring, ring[1:]):
            if a[0] == b[0] == d.iA:
                seg, n = "front", int(a[1])
            elif a[1] == b[1] == JH:
                seg, n = "side", a[0]
            else:
                seg, n = "rear", int(b[1])
            for m, ma, mb in sub(NM):
                add([G(*a, ma), G(*b, ma), G(*b, mb), G(*a, mb)], face="wall", seg=seg, n=n, m=m, sd=sd)
        for i in range(d.iA, d.iC):
            for j, a, b in sub(JH):
                add([G(i, a, NM), G(i, b, NM), G(i + 1, b, NM), G(i + 1, a, NM)], face="roof", sd=sd)
        for which, a in d.arch.items():
            bd = a["border"]
            for k in range(len(bd) - 1):
                p, q = bd[k], bd[k + 1]
                if p[0] == q[0] == a["i0"]:
                    tag = dict(part="lead", l=p[1], i=p[0])
                elif p[0] == q[0]:
                    tag = dict(part="trail", l=q[1], i=p[0])
                else:
                    tag = dict(part="top", l=p[1], i=p[0])
                A, P, N = ([(kind, which, 2 * k + m, sd) for m in range(3)] for kind in ("a", "lp", "ln"))
                R = [[("af", which, 2 * k + m, n, sd) for m in range(3)] for n in range(FLARE_N)] + [A]
                M = [[("am", which, 2 * k + m, n, sd) for m in range(3)] for n in range(1, FAN_N)]
                rings = M + R
                F = rings[0]
                mids = [S(p[0], p[1] + (q[1] - p[1]) * n / SUB) for n in range(1, SUB)] if p[0] == q[0] else []
                low = "black" if tag["l"] < d.low and tag["part"] != "top" else None   # the dark lower lip runs into the arch
                trim = "black" if d.clad else low                                       # plastic arch trim
                edge = [S(*p)] + mids             # triangles up to the last piece, so both sides of the car triangulate alike
                if d.fan_short:
                    # every quad between the border and the first ring is cut along its shorter diagonal: a long one
                    # from the corner of the block carries the character line's ridge far down into the fan as a spur
                    for quad in ([edge[0], edge[-1], F[1], F[0]] if mids else [S(*p), F[1], F[0]], [edge[-1], S(*q), F[2], F[1]]):
                        if len(quad) == 3:
                            add(quad, face="fan", which=which, sd=sd, tint=low, **tag)
                            continue
                        k0, k1, k2, k3 = quad
                        p0, p1, p2, p3 = (d.pos(k[:-1] + (1,)) for k in quad)
                        if sum((u - v) ** 2 for u, v in zip(p0, p2)) <= sum((u - v) ** 2 for u, v in zip(p1, p3)):
                            tris = ([k0, k1, k2], [k0, k2, k3])
                        else:
                            tris = ([k0, k1, k3], [k1, k2, k3])
                        for tri in tris:
                            add(tri, face="fan", which=which, sd=sd, tint=low, **tag)
                else:
                    for u, v in zip(edge, edge[1:]):
                        add([u, v, F[1]], face="fan", which=which, sd=sd, tint=low, **tag)
                    add([edge[-1], S(*q), F[2], F[1]], face="fan", which=which, sd=sd, tint=low, **tag)
                    add([S(*p), F[1], F[0]], face="fan", which=which, sd=sd, tint=low, **tag)
                for m in range(2):
                    for n, (ra, rb) in enumerate(zip(rings, rings[1:])):
                        add([ra[m], ra[m + 1], rb[m + 1], rb[m]], face="fan", which=which, sd=sd, tint=low if n < len(M) else trim, **tag)
                    # the panel edge folds into the arch in body colour before the dark liner starts
                    add([A[m], A[m + 1], P[m + 1], P[m]], face="liner", which=which, sd=sd, skin=False, tint=trim, **tag)
                    add([P[m], P[m + 1], N[m + 1], N[m]], face="liner", which=which, sd=sd, skin=False, tint="black", **tag)
                    # back wall: without it the gap round the tyre shows daylight from the other side
                    add([N[m], N[m + 1], ("hub", which, sd)], face="liner", back=True, which=which, sd=sd, skin=False, tint="black", **tag)
            # close the floor between each end of the arch edge and the block's first and last station
            last = 2 * (len(bd) - 1)
            for i, k, part in ((a["i0"], 0, "lead"), (a["i1"], last, "trail")):
                add([S(i, 0), ("a", which, k, sd), ("ln", which, k, sd), ("fi", i, which, sd)],
                    face="liner", back=True, which=which, sd=sd, skin=False, tint="black", part=part, l=0, i=i)
    return cells


def classify(c, d):
    """Zones of the shell itself; lights, glass, bumpers and doors claim their cells first."""
    f, i = c["face"], d.i
    if f == "roof":
        return "roof"
    if f == "wall":
        if c["seg"] == "rear" and d.rear != "trunk":
            return d.rear_lid                # the lid carries the frame of its window
        if c["m"] == NM - 1:
            return "roof"
        if c["seg"] != "side":
            return "a_pillar" if c["seg"] == "front" else d.rear_pillar
        if c["n"] < i["Ap"]:
            return "a_pillar"
        if i["Bm"] <= c["n"] < i["Bp"]:
            return d.b_pillar
        return "c_pillar" if d.island and c["n"] < i["Dm"] else d.rear_pillar
    if f == "cap":
        if c["j"] >= JH:                     # corner of the frame above the lights
            return "fender_front" if c["end"] == "front" else "quarter_panel"
        return d.rear_lid
    if f == "top":
        if c["j"] >= JH:
            return "fender_front" if c["i"] < d.i_fender else "quarter_panel"
        return "hood" if c["i"] < d.iA else d.rear_lid
    if f == "side":
        if c["l"] < SILL_L and i["fa1"] <= c["i"] < i["ra0"]:
            return "sill"
        return "fender_front" if c["i"] < d.i_fender else "quarter_panel"
    if f == "floor":
        return "fender_front" if c["i"] < i["fa1"] else "sill" if c["i"] < i["ra0"] else "quarter_panel"
    # wheel arch fan and liner
    if c["part"] == ("trail" if c["which"] == "f" else "lead") and c["l"] < SILL_L:
        return "sill"
    return "fender_front" if c["which"] == "f" else "quarter_panel"


def pockets(c, d, name):
    """Pressed-in swage along the sill."""
    if name == "sill" and c["face"] == "side" and c["l"] == 1:
        return dict(recess=(0.008, 0.03, "black" if d.clad else None))
    if d.plate_recess and name == d.rear_lid and c["face"] == "cap" and c["j"] < 2 and d.rb_l <= c["l"] < d.tl_l:
        return dict(recess=(0.006, 0.06, None))      # soft pressed-in panel behind the rear plate
    return None


# ---- panels ---------------------------------------------------------------------------

def _normal(pts):
    n = [0.0, 0.0, 0.0]
    for a, b in zip(pts, pts[1:] + pts[:1]):
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    return n


def _unit(v):
    ln = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / ln for x in v]


def _mean(pts):
    return [sum(p[k] for p in pts) / len(pts) for k in range(3)]


def _orient(d, cells):
    """Wind every cell so its normal points away from the car (liners: toward the wheel)."""
    for c in cells:
        pts = [d.pos(k) for k in c["keys"]]
        n, ctr = _normal(pts), _mean(pts)
        if c["face"] == "liner":
            a = d.arch[c["which"]]
            out = (0.0, c["sd"], 0.0) if c.get("back") else (a["xc"] - ctr[0], 0.0, d.R - ctr[2])
        else:
            out = (ctr[0] - clamp(ctr[0], 0.25 * d.L, 0.75 * d.L), ctr[1], ctr[2] - 0.42 * d.H)
        if sum(n[k] * out[k] for k in range(3)) < 0:
            c["keys"].reverse()


def _edges(f):
    return list(zip(f, f[1:] + f[:1]))


def _tangent(v, n, centres):
    """Unit direction from point v toward the mean of centres, within the plane normal to n."""
    m = [a - b for a, b in zip(_mean(centres), v)]
    along = sum(m[k] * n[k] for k in range(3))
    return _unit([m[k] - along * n[k] for k in range(3)])


def _sink(verts, faces, skin, tint, pocket):
    """Move every group of faces sharing a recess spec below (or, for a negative depth, above) its
    rim and close the step with walls. Rim vertices stay where they are for the neighbours."""
    groups = defaultdict(list)
    for n, p in enumerate(pocket):
        if p:
            groups[p].append(n)
    for (depth, inset, wall, *cover), fs in groups.items():
        use = Counter(frozenset(e) for n in fs for e in _edges(faces[n]))
        nsum, centres = defaultdict(lambda: [0.0] * 3), defaultdict(list)
        for n in fs:
            pts = [verts[v] for v in faces[n]]
            nrm, ctr = _unit(_normal(pts)), _mean(pts)
            for v in faces[n]:
                nsum[v] = [nsum[v][k] + nrm[k] for k in range(3)]
                centres[v].append(ctr)
        rim_edges = [e for n in fs for e in _edges(faces[n]) if use[frozenset(e)] == 1]
        rim = {v for e in rim_edges for v in e}
        floor = {}
        for v in sorted(nsum):
            nrm = _unit(nsum[v])
            p = [verts[v][k] - depth * nrm[k] for k in range(3)]
            if v in rim:
                m = _tangent(verts[v], nrm, centres[v])
                floor[v] = len(verts)
                verts.append([p[k] + inset * m[k] for k in range(3)])
            elif cover:
                floor[v] = len(verts)
                verts.append(p)
            else:
                verts[v] = p
        for n in fs:
            f = [floor.get(v, v) for v in faces[n]]
            if cover:                        # the panel stays as the lens; the floor is a new face behind it
                faces.append(f)
                skin.append(False)
                tint.append(cover[0])
            else:
                faces[n] = f
        for a, b in rim_edges:
            w = [a, b, floor[b], floor[a]]
            faces.append(w if depth > 0 else w[::-1])
            skin.append(False)
            tint.append(wall)


def _panel(d, cells, zid, owner, shell):
    index, vkey, verts, faces, skin, tint, pocket, fn = {}, [], [], [], [], [], [], []
    for c in cells:
        f, ns = [], []
        own = _unit(_normal([d.pos(k) for k in c["keys"]]))
        for k in c["keys"]:
            if k not in index:
                index[k] = len(verts)
                vkey.append(k)
                verts.append(list(d.pos(k)))
            if index[k] not in f:
                f.append(index[k])
                # shading normal: every face of the whole shell round this vertex that is not across a real edge
                near = [n for u, n in shell.get(k, ()) if sum(a * b for a, b in zip(u, own)) > d.soft]
                smooth_n = d.side_normal(k) if d.side_normals and c["face"] in ("side", "fan") else None
                ns.append(smooth_n or (_unit([sum(n[a] for n in near) for a in range(3)]) if near else None))
        if len(f) >= 3:
            faces.append(f)
            fn.append(ns if c.get("skin", True) and c["face"] != "floor" else None)
            skin.append(c.get("skin", True))
            tint.append(c.get("tint"))
            pocket.append(c.get("recess"))
    use = Counter(frozenset(e) for f in faces for e in _edges(f))
    nsum, centres = defaultdict(lambda: [0.0] * 3), defaultdict(list)
    border = []
    for f, s in zip(faces, skin):
        if not s:
            continue
        pts = [verts[v] for v in f]
        n, ctr = _unit(_normal(pts)), _mean(pts)
        for v in f:
            nsum[v] = [nsum[v][k] + n[k] for k in range(3)]
            centres[v].append(ctr)
        border += [e for e in _edges(f) if use[frozenset(e)] == 1]
    edge = sorted({v for e in border for v in e})
    inward = {}
    for v in edge:                      # pull the panel edge back to open the gap
        m = inward[v] = _tangent(verts[v], _unit(nsum[v]), centres[v])
        verts[v] = [verts[v][k] + GAP * m[k] for k in range(3)]
    lip, back = {}, {}
    for v in edge:                      # fold a flange in
        n = _unit(nsum[v])
        lip[v] = len(verts)
        verts.append([verts[v][k] - FLANGE * n[k] for k in range(3)])
    for a, b in border:
        faces.append([b, a, lip[a], lip[b]])
        skin.append(False)
        tint.append("gap")
        # one of the two panels at a gap also folds back under it, so the shell is light-tight
        if owner.get(frozenset((vkey[a], vkey[b])), zid) == zid:
            for v in (a, b):
                if v not in back:
                    back[v] = len(verts)
                    verts.append([verts[lip[v]][k] - BACK * inward[v][k] for k in range(3)])
            faces.append([lip[b], lip[a], back[a], back[b]])
            skin.append(False)
            tint.append("gap")
    _sink(verts, faces, skin, tint, pocket)
    return {"verts": verts, "faces": faces, "skin": skin, "tint": tint, "fn": fn}


def assemble(d, cells, classifiers, pocketers=()):
    """Cut the shell into zone meshes: {zone_id: {verts, faces, skin}} in the car frame."""
    _orient(d, cells)
    groups = defaultdict(list)
    for c in cells:
        name = next(z for z in (f(c, d) for f in classifiers) if z)
        c.update(next((r for r in (f(c, d, name) for f in pocketers) if r), {}))
        if name in d.recess:
            c.setdefault("recess", d.recess[name])
        if c.get("tint") is None:
            c["tint"] = d.tints.get(name)
        elif c["tint"] == "body":            # a cell that keeps the paint inside a zone with a fixed colour
            c["tint"] = None
        groups[zones.resolve(name, c["sd"])].append(c)
    owner = {}                           # skin edge -> the zone that closes the gap under it
    for zid, cl in groups.items():
        for c in cl:
            if c.get("skin", True):
                for e in _edges(c["keys"]):
                    e = frozenset(e)
                    if len(e) == 2 and zid < owner.get(e, "~"):
                        owner[e] = zid
    shell = defaultdict(list)            # vertex key -> (unit normal, area normal) of the skin faces round it, over all zones
    for c in cells:
        if c.get("skin", True) and c["face"] != "floor":
            n = _normal([d.pos(k) for k in c["keys"]])
            for k in set(c["keys"]):
                shell[k].append((_unit(n), n))
    return {zid: _panel(d, cl, zid, owner, shell) for zid, cl in groups.items()}


def closed_mesh(verts, faces, tint=None, skin=True, convex=False):
    """Mesh dict for a closed part, wound so the normals point out (positive volume).

    tint is one palette name for the whole part or a list with one name per face.
    convex: wind every face away from the part's centre instead (for boxes whose faces are not wound alike);
    three.js culls back faces, so a face wound the wrong way is simply missing there.
    """
    if convex:
        ctr = _mean(verts)
        faces = [f if sum(a * (b - c) for a, b, c in zip(_normal([verts[v] for v in f]), _mean([verts[v] for v in f]), ctr)) >= 0 else f[::-1]
                 for f in faces]
    vol = 0.0
    for f in faces:
        for b, c in zip(f[1:], f[2:]):
            p, q, r = verts[f[0]], verts[b], verts[c]
            vol += (p[0] * (q[1] * r[2] - q[2] * r[1]) - p[1] * (q[0] * r[2] - q[2] * r[0])
                    + p[2] * (q[0] * r[1] - q[1] * r[0]))
    if vol < 0:
        faces = [f[::-1] for f in faces]
    tint = tint if isinstance(tint, list) else [tint] * len(faces)
    return {"verts": [list(v) for v in verts], "faces": faces, "skin": [skin] * len(faces), "tint": tint}


def merge(*meshes):
    out = {"verts": [], "faces": [], "skin": [], "tint": [], "fn": []}
    for m in meshes:
        off = len(out["verts"])
        out["fn"] += [None] * (len(out["faces"]) - len(out["fn"])) + m.get("fn", [])
        out["verts"] += m["verts"]
        out["faces"] += [[v + off for v in f] for f in m["faces"]]
        out["skin"] += m["skin"]
        out["tint"] += m["tint"]
    return out


def mirrored(m):
    return dict(m, verts=[[v[0], -v[1], v[2]] for v in m["verts"]], faces=[f[::-1] for f in m["faces"]])


# ---- details: small parts and decals added on top of the panels --------------------------
# They belong to the zone they sit on but are not "skin": zone metrics ignore them.

def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _outward(d, p):
    return (p[0] - clamp(p[0], 0.25 * d.L, 0.75 * d.L), p[1], p[2] - 0.42 * d.H)


def _lifted(d, fn, u, v, lift, e=0.006):
    """Point fn(u, v) moved `lift` along the outward surface normal."""
    p = fn(u, v)
    n = _unit(_cross([a - b for a, b in zip(fn(u + e, v), fn(u - e, v))], [a - b for a, b in zip(fn(u, v + e), fn(u, v - e))]))
    if sum(a * b for a, b in zip(n, _outward(d, p))) < 0:
        n = [-a for a in n]
    return [p[k] + lift * n[k] for k in range(3)]


def _decal(d, verts, faces, tint):
    out = []
    for f in faces:
        pts = [verts[v] for v in f]
        out.append(f if sum(a * b for a, b in zip(_normal(pts), _outward(d, _mean(pts)))) >= 0 else f[::-1])
    return {"verts": verts, "faces": out, "skin": [False] * len(out), "tint": [tint] * len(out)}


def surf_patch(d, fn, us, vs, lift, tint):
    """Thin patch floating `lift` above the surface fn(u, v): lamps, trims, dark recesses."""
    nv = len(vs)
    verts = [_lifted(d, fn, u, v, lift) for u in us for v in vs]
    faces = [[a * nv + b, (a + 1) * nv + b, (a + 1) * nv + b + 1, a * nv + b + 1]
             for a in range(len(us) - 1) for b in range(nv - 1)]
    return _decal(d, verts, faces, tint)


def surf_disc(d, fn, uc, vc, r, lift, tint, n=10):
    verts = [_lifted(d, fn, uc + r * math.cos(2 * math.pi * k / n), vc + r * math.sin(2 * math.pi * k / n), lift) for k in range(n)]
    return _decal(d, verts, [list(range(n))], tint)


def surf_box(d, fn, u0, u1, v0, v1, height, tint, inset=0.006):
    """Small raised block on the surface (door handle, wiper blade)."""
    base = [_lifted(d, fn, u, v, -0.003) for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]
    su, sv = math.copysign(inset, u1 - u0), math.copysign(inset, v1 - v0)
    top = [_lifted(d, fn, u, v, height) for u, v in ((u0 + su, v0 + sv), (u1 - su, v0 + sv), (u1 - su, v1 - sv), (u0 + su, v1 - sv))]
    faces = [[0, 1, 2, 3], [4, 5, 6, 7]] + [[k, (k + 1) % 4, 4 + (k + 1) % 4, 4 + k] for k in range(4)]
    return closed_mesh(base + top, faces, tint, skin=False, convex=True)


def _facing(d, mesh, probe=0):
    """Flip a consistently wound detail as a whole so that its face `probe` looks away from the car."""
    pts = [mesh["verts"][v] for v in mesh["faces"][probe]]
    if sum(a * b for a, b in zip(_normal(pts), _outward(d, _mean(pts)))) < 0:
        mesh["faces"] = [f[::-1] for f in mesh["faces"]]
    return mesh


def surf_slab(d, fn, us, vs, lo, hi, tint):
    """Strip with real thickness: its top is `hi` above the surface fn(u, v), skirts run down to `lo`."""
    nu, nv = len(us), len(vs)
    verts = [_lifted(d, fn, u, v, hi) for u in us for v in vs]
    faces = [[a * nv + b, (a + 1) * nv + b, (a + 1) * nv + b + 1, a * nv + b + 1] for a in range(nu - 1) for b in range(nv - 1)]
    ring = ([(a, 0) for a in range(nu)] + [(nu - 1, b) for b in range(1, nv)]
            + [(a, nv - 1) for a in range(nu - 2, -1, -1)] + [(0, b) for b in range(nv - 2, 0, -1)])
    n0, nr = len(verts), len(ring)
    verts += [_lifted(d, fn, us[a], vs[b], lo) for a, b in ring]
    top = [a * nv + b for a, b in ring]
    faces += [[top[(k + 1) % nr], top[k], n0 + k, n0 + (k + 1) % nr] for k in range(nr)]
    return _facing(d, {"verts": verts, "faces": faces, "skin": [False] * len(faces), "tint": [tint] * len(faces)})


def surf_lamp(d, fn, uc, vc, r, lo, hi, bezel, lens, n=16):
    """Round lamp standing on a pocket floor: a bezel cone from `lo` up to `hi` around a domed lens."""
    def ring(rad, lift):
        return [_lifted(d, fn, uc + rad * math.cos(2 * math.pi * k / n), vc + rad * math.sin(2 * math.pi * k / n), lift) for k in range(n)]
    verts = ring(r + 0.009, lo) + ring(r + 0.004, hi) + ring(r, hi - 0.007) + [_lifted(d, fn, uc, vc, hi - 0.002)]
    faces, tint = [], []
    for band in range(2):
        a, b = band * n, band * n + n
        faces += [[a + k, a + (k + 1) % n, b + (k + 1) % n, b + k] for k in range(n)]
    faces += [[2 * n + k, 2 * n + (k + 1) % n, 3 * n] for k in range(n)]
    tint = [bezel] * (2 * n) + [lens] * n
    return _facing(d, {"verts": verts, "faces": faces, "skin": [False] * len(faces), "tint": tint}, probe=2 * n)


def surf_bar(d, fn, p, q, half, lo, hi, tint):
    """Ridge-shaped bar from p to q in the surface's (u, v): wiper arms, fins."""
    du, dv = q[0] - p[0], q[1] - p[1]
    ln = math.hypot(du, dv)
    su, sv = -dv / ln * half, du / ln * half
    verts = []
    for u, v in (p, q):
        verts += [_lifted(d, fn, u + su, v + sv, lo), _lifted(d, fn, u, v, hi), _lifted(d, fn, u - su, v - sv, lo)]
    faces, ctr = [], _mean(verts)
    for f in ([0, 3, 4, 1], [1, 4, 5, 2], [0, 1, 2], [3, 5, 4]):
        # wind every face away from the middle of the bar: three.js culls back faces on glass and trim
        pts = [verts[v] for v in f]
        faces.append(f if sum(n * (c - m) for n, c, m in zip(_normal(pts), _mean(pts), ctr)) >= 0 else f[::-1])
    return {"verts": verts, "faces": faces, "skin": [False] * 4, "tint": [tint] * 4}


def linspace(a, b, n):
    return [a + (b - a) * k / (n - 1) for k in range(n)]


def _spoiler(d, n=9):
    """Roof spoiler over the top of the rear window, with the high-mounted brake light in its trailing edge.
    shape.spoiler is [reach past the glass, thickness of the trailing edge]; thin by default."""
    reach, thick = d.p.get("shape", {}).get("spoiler", (0.07, 0.011))
    verts = []
    for b in linspace(-0.94, 0.94, n):
        e, u = d.glass_xyz(False, b, 1.0), d.glass_xyz(False, b, 0.92 - 1.2 * (reach - 0.07))
        r = reach * (1 - 0.3 * b * b)
        verts += [(e[0] - 0.07, e[1], e[2] + 0.006), (e[0] + r, e[1], e[2] - 0.004 - 0.06 * (reach - 0.07)),
                  (e[0] + r, e[1], e[2] - 0.004 - 0.06 * (reach - 0.07) - thick), (u[0] + 0.004, u[1], u[2] + 0.003)]
    faces, tint = [], []
    for a in range(n - 1):
        for k in range(4):
            faces.append([4 * a + k, 4 * a + (k + 1) % 4, 4 * a + 4 + (k + 1) % 4, 4 * a + 4 + k])
            tint.append("red" if k == 1 and n // 2 - 1 <= a <= n // 2 else None)
    faces += [[0, 1, 2, 3], [4 * n - 4, 4 * n - 3, 4 * n - 2, 4 * n - 1]]
    return closed_mesh(verts, faces, tint + [None, None], skin=False)


def details(d):
    """Roof antenna and trim, third brake light, fuel filler door, trunk handle recess."""
    out = {}
    sh = d.p.get("shape", {})
    # shark-fin antenna near the rear edge of the roof
    x0, x1 = d.xt1 - 0.26, d.xt1 - 0.10
    z = d.H - d.sag_r * ((0.9 - 0.4) / 0.6) ** 2 - 0.006
    if sh.get("antenna_x"):                  # traced position: the fin stands on the roof there
        x0, x1 = sh["antenna_x"], sh["antenna_x"] + 0.16
        z = d.top_z(x0 + 0.08) - 0.008
    fin = [(x0, 0.02, z), (x0, -0.02, z), (x1, -0.028, z), (x1, 0.028, z), (x1 - 0.03, 0.0, z + 0.048), (x0 + 0.075, 0.0, z + 0.03)]
    roof = [closed_mesh(fin, [[0, 1, 2, 3], [0, 3, 4, 5], [1, 5, 4, 2], [3, 2, 4], [0, 5, 1]], "black", skin=False)]
    if sh.get("antenna_x", 1) is None:       # no fin at all
        roof = []
    # trim strips along the roof edges, high-mounted brake light above the rear window
    us = linspace(d.iA + 0.45, d.iC - 0.45, d.iC - d.iA)
    rails = sh.get("roof_rails")             # true: black, or a palette name
    if rails:
        roof += [surf_slab(d, d.roof_uv, linspace(d.iA + 1.2, d.iC - 1.0, d.iC - d.iA), [s * 0.80, s * 0.85], 0.0, 0.034,
                           "black" if rails is True else rails) for s in (1, -1)]
    else:
        roof += [surf_patch(d, d.roof_uv, us, [s * 0.80, s * 0.845], 0.003, "black") for s in (1, -1)]
    if d.rear == "trunk":
        roof.append(surf_slab(d, lambda b, t: d.glass_xyz(False, b, t), linspace(-0.17, 0.17, 3), [0.905, 0.945], -0.006, 0.008, "red"))
    if sh.get("roof_trim", True):            # a fabric top carries none of this
        out["roof"] = merge(*roof)
    # fuel filler door: a dark ring on the right rear quarter
    def right(u, v):
        p = d.side_xyz(u, v)
        return (p[0], -p[1], p[2])
    zc = 0.5 * (d.R + d.Ra + d.h_eff(d.xr)) + 0.02
    if sh.get("fuel_door", True):            # vans hide theirs behind a front door
        out["quarter_panel_right"] = merge(surf_disc(d, right, d.xr + 0.14, zc, 0.082, 0.0025, "gap", 14),
                                           surf_disc(d, right, d.xr + 0.14, zc, 0.076, 0.004, None, 14))
    if d.rear in ("trunk", "hatch") and d.plate_rz > d.cap_z(False, d.rb_l):     # handle strip above a plate that sits in the lid
        z0 = d.plate_rz + 0.125
        out[d.rear_lid] = surf_slab(d, lambda y, v: d.cap_xyz(False, y, v), linspace(-0.30, 0.30, 5), [z0, z0 + 0.022], 0.0, 0.009, "black")
    if d.rear == "hatch":
        out[d.rear_lid] = merge(*([out[d.rear_lid]] if d.rear_lid in out else []), _spoiler(d))
    if sh.get("barn_doors"):                 # two wing doors: a seam down the middle of the rear face
        z0, z1 = d.cap_z(False, d.rb_l) + 0.01, d.cap_z(False, NL - 1)
        parts = [surf_patch(d, lambda y, v: d.cap_xyz(False, y, v), [-0.005, 0.005], linspace(z0, z1, 7), 0.002, "gap")]
        for t0, t1 in ((0.0, d.wall_t[d.rear_rows[0]]), (d.wall_t[d.rear_rows[1]], d.wall_t[NM - 1])):
            if t1 - t0 > 0.02:
                parts.append(surf_patch(d, lambda b, t: d.glass_xyz(False, b, t), [-0.006, 0.006], linspace(t0, t1, 4), 0.002, "gap"))
        out[d.rear_lid] = merge(*([out[d.rear_lid]] if d.rear_lid in out else []), *parts)
    return out
