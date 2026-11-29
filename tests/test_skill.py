"""The skill builds a report page for every example and refuses bad input."""
import json
import os
import re
import sys
import unittest
import zipfile
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / "skill" / "car-damage"
sys.path.insert(0, str(SKILL / "scripts"))
import build_report  # noqa: E402


class SkillTest(unittest.TestCase):
    def test_examples_build(self):
        examples = sorted((SKILL / "examples").glob("*.json"))
        self.assertTrue(examples)
        for path in examples:
            report = json.loads(path.read_text())
            if report["body_type"] not in build_report.body_types():
                continue                      # template not generated yet
            page = build_report.build(report)
            self.assertNotIn("__REPORT_DATA__", page)
            self.assertNotIn("<!doctype", page.lower())
            self.assertLess(len(page.encode()), 16 * 1024 * 1024)

    def test_rejects_bad_input(self):
        body = build_report.body_types()[0]
        bad = {"body_type": body, "vehicle": {"make": "Test"}, "rental": {"company": "ukazkova-pujcovna"}, "damages": [{"pin": "door_front_left.lower.sideways", "type": "scratch", "severity": "huge", "status": "new"},
                                               {"pin": "spoiler.upper.left", "type": "dent", "severity": "minor", "status": "new"}]}
        with self.assertRaises(ValueError) as e:
            build_report.build(bad)
        for word in ("sideways", "severity", "spoiler"):
            self.assertIn(word, str(e.exception))
        with self.assertRaises(ValueError):
            build_report.build({"body_type": "spaceship"})

    def test_requires_make_and_rental_company(self):
        body = build_report.body_types()[0]
        with self.assertRaises(ValueError) as e:
            build_report.build({"body_type": body, "vehicle": {"model": "X"}, "rental": {"terms_url": "http://a.example", "helplines": [{"label": "x"}]}, "damages": []})
        for word in ("vehicle.make", "rental.name", "terms_url", "helplines"):
            self.assertIn(word, str(e.exception))
        with self.assertRaises(ValueError) as e:
            build_report.build({"body_type": body, "vehicle": {"make": "X"}, "rental": {"company": "nobody"}, "damages": []})
        self.assertIn("nobody", str(e.exception))
        # a company from the registry alone is enough; its details come from the rental agreement when known
        self.assertIn("Hertz", build_report.build({"body_type": body, "vehicle": {"make": "X"}, "rental": {"company": "hertz"}, "damages": []}))
        full = {"name": "A", "agreement_no": "RA-1", "terms_url": "https://a.example/terms", "helplines": [{"label": "Help", "phone": "+420 1"}]}
        self.assertIn("a.example/terms", build_report.build({"body_type": body, "vehicle": {"make": "X"}, "rental": full, "damages": []}))

    def test_marker_without_details_is_accepted_and_half_filled_is_not(self):
        body = build_report.body_types()[0]
        report = {"body_type": body, "vehicle": {"make": "X"}, "rental": {"company": "ukazkova-pujcovna"},
                  "damages": [{"pin": "hood.middle.center", "at": [0, 0.9, 1.5, 0, 1, 0]}]}
        self.assertIn("hood.middle.center", build_report.build(report))
        report["damages"] = [{"pin": "hood.middle.center", "type": "dent"}, {"pin": "hood.middle.center", "at": [1, 2]}]
        with self.assertRaises(ValueError) as e:
            build_report.build(report)
        for word in ("severity", "status", "at must be"):
            self.assertIn(word, str(e.exception))

    def test_interior_damage_has_a_place_from_the_list_and_no_pin(self):
        body = build_report.body_types()[0]
        report = {"body_type": body, "vehicle": {"make": "X"}, "rental": {"company": "ukazkova-pujcovna"},
                  "damages": [{"interior": "seat_rear", "type": "stain", "severity": "minor", "status": "new", "size_cm": 8},
                              {"interior": "floor"}]}                       # the second is only a note that something is there
        self.assertIn('"interior": "seat_rear"', build_report.build(report))
        report["damages"] = [{"interior": "glovebox", "type": "stain", "severity": "minor", "status": "new"},
                             {"interior": "floor", "pin": "hood.middle.center", "type": "dent", "severity": "minor", "status": "new"}]
        with self.assertRaises(ValueError) as e:
            build_report.build(report)
        for word in ("glovebox", "not both", "damage 2: type"):              # a dent is a kind of body damage, not of interior damage
            self.assertIn(word, str(e.exception))
        page = (SKILL / "assets" / "viewer.html").read_text()                # the page offers exactly the places and kinds the script accepts
        for name, keys in (("cabin.", build_report.INTERIOR), ("cabin_type.", build_report.INTERIOR_TYPES)):
            block = page.split("words('%s', [" % name)[1].split("]")[0]
            self.assertEqual(sorted(re.findall(r"'(\w+)'", block)), sorted(keys))

    def test_a_mark_on_a_photo_names_the_photo_and_a_place_inside_it(self):
        body = build_report.body_types()[0]
        report = {"body_type": body, "vehicle": {"make": "X"}, "rental": {"company": "ukazkova-pujcovna"},
                  "damages": [{"pin": "hood.middle.center", "photo": "abc", "spot": [0.4, 0.62]}, {"interior": "floor", "photo": "abc"}]}
        self.assertIn('"spot": [0.4, 0.62]', build_report.build(report))
        for bad in ({"pin": "hood.middle.center", "spot": [0.4, 0.62]}, {"pin": "hood.middle.center", "photo": "abc", "spot": [0.4, 1.2]},
                    {"pin": "hood.middle.center", "photo": "abc", "spot": "0.4,0.6"}):
            with self.assertRaises(ValueError) as e:
                build_report.build(dict(report, damages=[bad]))
            self.assertIn("spot must be", str(e.exception))
        page = (SKILL / "assets" / "viewer.html").read_text()                # the page keeps both fields when it stores a record
        self.assertIn("'photo', 'spot'", page.split("FIELDS = [")[1].split("]")[0])

    def test_the_page_speaks_the_language_it_is_built_in(self):
        report = json.loads((SKILL / "examples" / "sedan.json").read_text())
        source = (SKILL / "assets" / "viewer.html").read_text()
        self.assertIsNone(re.search("[áčďéěíňóřšťúůýž]", source, re.I))      # the page source holds no words of any one language
        cs, en = (json.loads((SKILL / "assets" / "lang" / (code + ".json")).read_text()) for code in ("cs", "en"))
        used = set(re.findall(r"\{\{([\w.]+)\}\}", source)) | set(re.findall(r"say\('([\w.]+)'", source))
        # every text the page asks for by name exists; a name that ends in a dot is the start of a family ("body." + type)
        self.assertEqual(sorted(k for k in used if k not in cs and not (k.endswith(".") and any(c.startswith(k) for c in cs))), [])
        build_report.complete(cs, en, "en")                                  # and English says everything Czech says
        page = build_report.catalog([report], lang="en")
        for word in ("<title>Rental catalog</title>", "Rental overview", '"lang": "en"'):
            self.assertIn(word, page)
        self.assertNotIn("{{", page.split('<script id="report-data"')[0])
        self.assertNotIn("Přehled půjček", page)
        self.assertIn("<title>Report PV-2026-0412</title>", build_report.build(report, lang="en"))
        self.assertIn("<title>Protokol PV-2026-0412</title>", build_report.build(report))      # Czech unless asked otherwise
        with self.assertRaises(ValueError) as e:
            build_report.build(report, lang="xx")
        self.assertIn("available: cs, en", str(e.exception))
        broken = dict(en, in_view="In view: {some}.")                        # a translation that lost a text and a {name}
        del broken["cancel"]
        with self.assertRaises(ValueError) as e:
            build_report.complete(cs, broken, "en")
        for word in ("cancel is missing", "in_view must keep {some}, {total}"):
            self.assertIn(word, str(e.exception))

    def test_a_rental_says_when_the_car_came_back(self):
        report = json.loads((SKILL / "examples" / "van.json").read_text())
        self.assertEqual(build_report.check(report, row=True)[0]["report"]["returned"], "11. 6. 2026")
        report["report"]["returned"] = "yesterday"
        with self.assertRaises(ValueError) as e:
            build_report.check(report, row=True)
        self.assertIn("report.returned", str(e.exception))
        del report["report"]["returned"]                                     # no day of return: the car is still out
        report["report"]["due"] = "2026-06-12"                               # and it is due back on a known day
        self.assertEqual(build_report.check(report, row=True)[0]["report"]["due"], "2026-06-12")
        report["report"]["due"] = "next week"
        with self.assertRaises(ValueError) as e:
            build_report.check(report, row=True)
        self.assertIn("report.due", str(e.exception))

    def test_report_text_cannot_break_out_of_the_data_script(self):
        body = build_report.body_types()[0]
        page = build_report.build({"body_type": body, "vehicle": {"make": "</script><script>alert(1)</script>"},
                                   "rental": {"company": "ukazkova-pujcovna"}, "damages": []})
        self.assertNotIn("alert(1)</script>", page)


    def test_catalog_page_and_row(self):
        report = json.loads((SKILL / "examples" / "sedan.json").read_text())
        page = build_report.catalog([report])
        self.assertIn('"catalog": true', page)
        for word in ('"body_types": ["', '"Hertz"', 'id="in-form"'):      # the new-rental form and what it offers
            self.assertIn(word, page)
        self.assertNotIn("Ukázková", page.split('"companies": [')[1].split("]")[0])    # the sample company is not offered
        marker = dict(report, damages=[{"pin": "hood.middle.center", "suggest": {"type": "dent", "severity": "minor"}}])
        self.assertEqual(build_report.check(marker)[0]["damages"][0]["suggest"]["type"], "dent")   # a photo's proposal stays a marker
        self.assertIn("<title>Katalog půjček</title>", page)
        self.assertLess(len(page.encode()), 400_000)          # templates are files beside the page, not inside it (one alone is over a megabyte)
        row, _ = build_report.check(report, row=True)
        self.assertEqual(row["rental"]["name"], "Ukázková půjčovna s.r.o.")
        del report["report"]["id"]
        with self.assertRaises(ValueError) as e:
            build_report.check(report, row=True)
        self.assertIn("report.id", str(e.exception))

    def test_the_app_package_is_current(self):
        """dist/car-damage.zip is what people upload to the Claude app: the skill as it is now, within the app's limits."""
        front = (SKILL / "SKILL.md").read_text().split("---")[1]
        self.assertLessEqual(len(re.search(r"^description: (.*)$", front, re.M).group(1)), 200)
        want = {}
        for root, _, files in os.walk(SKILL, followlinks=True):      # assets/templates is a link
            if {"previews", "__pycache__"} & set(Path(root).parts):
                continue
            for name in files:
                if name != ".DS_Store":
                    want["car-damage/" + (Path(root) / name).relative_to(SKILL).as_posix()] = (Path(root) / name).read_bytes()
        with zipfile.ZipFile(SKILL.parent.parent / "dist" / "car-damage.zip") as z:
            packed = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
        hint = "rebuild dist/car-damage.zip, the command is in README.md"
        self.assertEqual(sorted(packed), sorted(want), hint)
        self.assertFalse([n for n in want if packed[n] != want[n]], hint)

if __name__ == "__main__":
    unittest.main()
