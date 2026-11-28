"""Validation of every built template in templates/.

    cd tests && npm install        (once, for the three.js r128 check)
    python3 -m unittest discover -s tests -v
"""
import json
import math
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "generator"))
import zones  # noqa: E402

TEMPLATES = ROOT / "templates"
BUILT = sorted(p.stem for p in TEMPLATES.glob("*.glb"))
TRI_MIN, TRI_MAX, MAX_BYTES = 5000, 60000, 5_000_000   # raised from 15000 / 1.5 MB on 2026-11-27 for realism
PARAM_KEYS = {"length", "width", "height", "wheelbase", "front_overhang", "ground_clearance", "wheel_diameter",
              "hood_length", "roof_length", "windshield_angle", "rear_window_angle", "door_count", "rear_type", "bed_length"}


def read_glb(path):
    data = path.read_bytes()
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    assert magic == b"glTF" and version == 2 and length == len(data), "not a glb 2.0 file"
    size, kind = struct.unpack_from("<II", data, 12)
    assert kind == 0x4E4F534A, "first chunk is not JSON"
    return json.loads(data[20:20 + size])


class Params(unittest.TestCase):
    def test_every_body_type_has_params(self):
        for body in zones.BODY_TYPES:
            with self.subTest(body=body):
                p = json.loads((ROOT / "generator" / "params" / (body + ".json")).read_text())
                self.assertFalse(PARAM_KEYS - set(p), "missing params")
                self.assertIn(p["rear_type"], ("trunk", "hatch", "bed", "van_box"))
                self.assertGreater(p["length"] - p["front_overhang"] - p["wheelbase"], 0.6, "rear overhang")


class Templates(unittest.TestCase):
    def test_at_least_one_template_is_built(self):
        self.assertTrue(BUILT, "no glb in templates/")
        self.assertFalse(set(BUILT) - set(zones.BODY_TYPES), "glb with an unknown body type")

    def each(self):
        for body in BUILT:
            with self.subTest(body=body):
                yield body, read_glb(TEMPLATES / (body + ".glb"))

    def test_zones_complete_and_no_unknown_names(self):
        for body, gltf in self.each():
            nodes = [n for n in gltf["nodes"] if "mesh" in n]
            names = [n["name"] for n in nodes]
            expected = zones.zones_for(body)
            self.assertEqual(sorted(set(expected) - set(names)), [], "missing zones")
            self.assertEqual(sorted(set(names) - set(zones.ZONES)), [], "unknown zone names")
            self.assertEqual(sorted(set(names) - set(expected)), [], "zones that do not belong to this body type")
            self.assertEqual(len(names), len(set(names)), "duplicate zone objects")
            for n in nodes:
                # one primitive and no transform: three.js then yields exactly one Mesh named after the zone
                self.assertEqual(len(gltf["meshes"][n["mesh"]]["primitives"]), 1, n["name"])
                self.assertFalse({"translation", "rotation", "scale", "matrix"} & set(n), n["name"])

    def test_triangle_budget(self):
        for body, gltf in self.each():
            tris = sum(gltf["accessors"][p["indices"]]["count"] // 3 for m in gltf["meshes"] for p in m["primitives"])
            self.assertTrue(TRI_MIN <= tris <= TRI_MAX, "%d triangles" % tris)

    def test_file_size_and_no_compression(self):
        for body, gltf in self.each():
            self.assertLess((TEMPLATES / (body + ".glb")).stat().st_size, MAX_BYTES)
            used = set(gltf.get("extensionsUsed", [])) | set(gltf.get("extensionsRequired", []))
            self.assertFalse(used & {"KHR_draco_mesh_compression", "EXT_meshopt_compression"}, used)
            self.assertFalse(gltf.get("extensionsRequired"), "three.js r128 must not need any extension")

    def test_loads_in_threejs_r128(self):
        self.assertTrue((ROOT / "tests" / "node_modules" / "three").is_dir(), "run `npm install` in tests/ first")
        for body, gltf in self.each():
            run = subprocess.run(["node", "load_glb.mjs", str(TEMPLATES / (body + ".glb"))], cwd=ROOT / "tests",
                                 capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stderr)
            loaded = json.loads(run.stdout)
            self.assertEqual(loaded["revision"], "128")
            self.assertEqual(sorted(loaded["meshes"]), sorted(zones.zones_for(body)), "mesh names as three.js sees them")
            tris = sum(m["triangles"] for m in loaded["meshes"].values())
            self.assertTrue(TRI_MIN <= tris <= TRI_MAX, "%d triangles" % tris)
            self.assertTrue(all(m["hasNormals"] for m in loaded["meshes"].values()))
            # detail colours (dark gaps, rims, lamps) travel as vertex colours on the single primitive
            self.assertTrue(all(m["hasColors"] for m in loaded["meshes"].values()))

    def test_zones_json(self):
        for body, gltf in self.each():
            data = json.loads((TEMPLATES / (body + ".zones.json")).read_text())
            self.assertEqual(data["body_type"], body)
            self.assertEqual(list(data["zones"]), zones.zones_for(body))
            self.assertFalse(PARAM_KEYS - {"rear_type"} - set(data["dimensions"]))
            box = {}
            for n in gltf["nodes"]:
                if "mesh" in n:
                    acc = gltf["accessors"][gltf["meshes"][n["mesh"]]["primitives"][0]["attributes"]["POSITION"]]
                    box[n["name"]] = (acc["min"], acc["max"])
            for zid, z in data["zones"].items():
                lo, hi = z["bbox"]["min"], z["bbox"]["max"]
                self.assertAlmostEqual(math.hypot(*z["normal"]), 1.0, places=3, msg=zid)
                self.assertTrue(all(a <= b for a, b in zip(lo, hi)), zid)
                self.assertEqual(sorted(z["anchors"]), sorted(p.split(".", 1)[1] for p in zones.pin_ids(zid)), zid)
                pts = [a["position"] for a in z["anchors"].values()] + [z["centroid"]]
                for p in pts:
                    for k in range(3):
                        # anchors sit on the zone's skin, and the skin sits inside the exported mesh (same coordinates)
                        self.assertTrue(lo[k] - 1e-3 <= p[k] <= hi[k] + 1e-3, "%s outside its bbox" % zid)
                        self.assertTrue(box[zid][0][k] - 2e-3 <= p[k] <= box[zid][1][k] + 2e-3, "%s outside its glb mesh" % zid)
                self.assertEqual(len({tuple(a["position"]) for a in z["anchors"].values()}), 9, "%s anchors collapse" % zid)
                for a in z["anchors"].values():
                    self.assertAlmostEqual(math.hypot(*a["normal"]), 1.0, places=3, msg=zid)
                if zid.endswith("_left"):
                    r = data["zones"][zid[:-4] + "right"]
                    for a, b in zip(z["centroid"], r["centroid"]):
                        self.assertAlmostEqual(abs(a), abs(b), places=3, msg="%s is not mirrored" % zid)
                    self.assertAlmostEqual(z["centroid"][0], -r["centroid"][0], places=3, msg=zid)
                    self.assertGreater(z["centroid"][0], 0, "%s is not on the car's left (+X)" % zid)

    def test_previews_exist(self):
        for body, _ in self.each():
            for view in ("front_left", "front_right", "rear_left", "rear_right"):
                self.assertTrue((TEMPLATES / "previews" / ("%s_%s.png" % (body, view))).is_file(), view)


if __name__ == "__main__":
    unittest.main()
