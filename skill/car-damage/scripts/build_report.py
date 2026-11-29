#!/usr/bin/env python3
"""Build a self-contained damage report page (three.js viewer + template + pins) from a report JSON.

    python3 scripts/build_report.py report.json -o report.html [--standalone] [--lang en]
    python3 scripts/build_report.py --catalog [report.json ...] -o catalog.html    one page for all rentals
    python3 scripts/build_report.py --row report.json -o row.json                  a checked row for the catalog

--lang picks the language of the whole page: a file in assets/lang/ (cs is the default and the reference; every
other file must have the same texts). To add a language, translate cs.json into assets/lang/<code>.json.

Stdlib only. The output is page content for the Artifact tool; --standalone adds a doctype so the
file also opens straight from disk or a web server. --catalog also writes templates/<body_type>.json beside
the page: the page fetches the car from there and reads its rentals from the artifact's database.
"""
import argparse
import base64
import html
import json
import re
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
TEMPLATES = ASSETS / "templates"
SEVERITY = ("minor", "moderate", "severe")
STATUS = ("existing", "new")
TYPES = ("scratch", "dent", "crack", "chip", "paint", "missing", "other")
# inside the car there is no zone and no pin: the place is one of these, the kind one of INTERIOR_TYPES (the page has the same two lists)
INTERIOR = ("seat_driver", "seat_passenger", "seat_rear", "seat_belt", "dashboard", "steering_wheel", "controls", "center_console",
            "door_trim", "headliner", "floor", "cargo", "equipment", "other")
INTERIOR_TYPES = ("stain", "tear", "burn", "scratch", "crack", "missing", "odor", "other")
COMPANIES = ASSETS / "rental_companies.json"
LANG = ASSETS / "lang"
REFERENCE = "cs"                                  # the language file every other one is checked against
HEAD = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'


def body_types():
    return sorted(p.name[: -len(".zones.json")] for p in TEMPLATES.glob("*.zones.json") if (TEMPLATES / p.name.replace(".zones.json", ".glb")).is_file())


def languages():
    return sorted(p.stem for p in LANG.glob("*.json"))


def holes(text):
    """The {names} a text expects to be filled in; for a text with number forms, those of all its forms."""
    return set(re.findall(r"\{(\w+)\}", " ".join(text.values()) if isinstance(text, dict) else text))


def complete(reference, words, lang):
    """Raise ValueError unless `words` says everything the reference language says, with the same {names} to fill in."""
    errors = ["%s is missing" % k for k in reference if k not in words] + ["%s is not a text of the page" % k for k in words if k not in reference]
    for key, text in words.items():
        if key not in reference:
            continue
        if isinstance(text, dict):                # number forms: {"one": ..., "other": ...}, plus whatever forms the language has
            if "other" not in text or not all(isinstance(v, str) for v in text.values()):
                errors.append('%s: number forms must be texts and include "other"' % key)
                continue
        elif not isinstance(text, str):
            errors.append("%s must be a text" % key)
            continue
        if holes(text) != holes(reference[key]):
            errors.append("%s must keep %s" % (key, ", ".join("{%s}" % h for h in sorted(holes(reference[key]))) or "no {names}"))
    if errors:
        raise ValueError("language file %s.json:\n%s" % (lang, "\n".join(errors)))


def strings(lang):
    """The texts of the page in one language, checked against the reference language."""
    path = LANG / ("%s.json" % lang)
    if not re.fullmatch(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})*", str(lang)) or not path.is_file():
        raise ValueError("no language file for %r; available: %s. To add a language, translate assets/lang/%s.json into assets/lang/<code>.json"
                         % (lang, ", ".join(languages()), REFERENCE))
    words = json.loads(path.read_text())
    complete(json.loads((LANG / (REFERENCE + ".json")).read_text()), words, lang)
    if not re.fullmatch(r"(?!p-)[a-z0-9]+(-[a-z0-9]+)*", words["route_new"]):
        raise ValueError("language file %s.json: route_new is part of the page's address: lower-case letters without accents, digits and hyphens, "
                         "and it must not start with p- (that is how a protocol's address starts)" % lang)
    return words


def rental(spec, errors):
    """The rental company block. The registry only spells company names; the help line, the terms link and
    the agreement number come from the renter's own rental agreement and are given inline."""
    spec = dict(spec or {})
    known = json.loads(COMPANIES.read_text())
    company = spec.pop("company", None)
    if company is not None and company not in known:
        errors.append("rental.company %r is not in rental_companies.json (known: %s); give rental.name instead"
                      % (company, ", ".join(sorted(known))))
    out = dict(known.get(company, {}), **spec)
    if not str(out.get("name", "")).strip():
        errors.append("rental.name is required: the report must say whose car this is")
    if out.get("terms_url") and not str(out["terms_url"]).startswith("https://"):
        errors.append("rental.terms_url must be an https:// link, or be left out")
    lines = out.get("helplines", [])
    if not isinstance(lines, list) or not all(isinstance(h, dict) and str(h.get("label", "")).strip() and str(h.get("phone", "")).strip() for h in lines):
        errors.append("rental.helplines must be a list of {label, phone}, taken from the rental agreement, or be left out")
    return out


def check(report, row=False):
    """Return (report with the rental company resolved, its template); raise ValueError listing everything wrong.
    A catalog row also needs report.id: it is the row's key in the catalog."""
    body = report.get("body_type")
    if body not in body_types():
        raise ValueError("body_type %r has no template; available: %s" % (body, ", ".join(body_types())))
    template = json.loads((TEMPLATES / (body + ".zones.json")).read_text())
    zones, errors = template["zones"], []
    if row and not str((report.get("report") or {}).get("id", "")).strip():
        errors.append("report.id is required in a catalog: it is the key of the rental")
    if not str((report.get("vehicle") or {}).get("make", "")).strip():
        errors.append("vehicle.make is required: the make of the rented car (the model goes in vehicle.model)")
    for field, what in (("returned", "the day the car was returned; leave it out while the car is still out"),
                        ("due", "the day the car is to be returned by the rental agreement; leave it out when it is not known")):
        value = (report.get("report") or {}).get(field)
        if value and not re.fullmatch(r"\d{4}-\d\d-\d\d|\d{1,2}\.\s*\d{1,2}\.\s*\d{4}", str(value)):
            errors.append("report.%s must be a day, as YYYY-MM-DD or D. M. YYYY: %s" % (field, what))
    company = rental(report.get("rental"), errors)
    for n, d in enumerate(report.get("damages", []), 1):
        inside = "interior" in d
        zone, _, cell = str(d.get("pin", "")).partition(".")
        at = d.get("at")
        if inside:
            if d.get("pin") or at is not None:
                errors.append("damage %d: give either pin (a spot on the body) or interior (a place inside the car), not both" % n)
            if d["interior"] not in INTERIOR:
                errors.append("damage %d: interior %r is not a place inside the car; use one of %s" % (n, d["interior"], ", ".join(INTERIOR)))
        elif zone not in zones:
            errors.append("damage %d: zone %r does not exist on a %s" % (n, zone, body))
        elif cell not in zones[zone]["anchors"]:
            errors.append("damage %d: %r is not a grid cell of %s; use one of %s" % (n, cell, zone, ", ".join(zones[zone]["anchors"])))
        if at is not None and not (isinstance(at, list) and len(at) == 6 and all(isinstance(v, (int, float)) for v in at)):
            errors.append("damage %d: at must be [x, y, z, nx, ny, nz], the exact spot and its normal as the page stored it" % n)
        spot = d.get("spot")
        if spot is not None and not (d.get("photo") and isinstance(spot, list) and len(spot) == 2
                                     and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in spot)):
            errors.append("damage %d: spot must be [x, y] between 0 and 1, the place of the damage on its photo, and needs photo (the id of that photo's row)" % n)
        if not any(d.get(f) for f in ("severity", "status", "type")):
            continue                              # a marker placed on the car and not filled in yet is a record too
        for field, allowed in (("severity", SEVERITY), ("status", STATUS), ("type", INTERIOR_TYPES if inside else TYPES)):
            if d.get(field) not in allowed:
                errors.append("damage %d: %s must be one of %s" % (n, field, ", ".join(allowed)))
    if errors:
        raise ValueError("\n".join(errors))
    return dict(report, rental=company), template


def car(body):
    """What the page needs of a template: its size, its zones and the model itself (glb as base64: artifacts serve no .glb)."""
    template = json.loads((TEMPLATES / (body + ".zones.json")).read_text())
    return {"dimensions": template["dimensions"],
            "zones": {z: {"category": v["category"], "bbox": v["bbox"], "anchors": v["anchors"]} for z, v in template["zones"].items()},
            "glb": base64.b64encode((TEMPLATES / (body + ".glb")).read_bytes()).decode()}


def page(data, title, standalone, lang):
    """The page in one language. Its markup takes its words at build time ({{key}} in viewer.html), its script from
    the same dictionary, built in with the data. title: (key, id) of the page's own name in the artifact gallery."""
    words = strings(lang)
    text = (ASSETS / "viewer.html").read_text()
    assert text.count("__REPORT_DATA__") == 1
    markup, mark, script = text.partition('<script id="report-data"')
    name = words[title[0]].replace("{id}", str(title[1])) if title else words["title"]

    def word(match):
        value = name if match.group(1) == "title" else words.get(match.group(1))
        if not isinstance(value, str):
            raise ValueError("language file %s.json: %s must be one plain text, the markup of the page uses it" % (lang, match.group(1)))
        return html.escape(value)

    markup = re.sub(r"\{\{([\w.]+)\}\}", word, markup)
    # the payload sits inside a <script> element: no "<" may survive, whatever the report text says
    payload = json.dumps(dict(data, strings=words), ensure_ascii=False).replace("<", "\\u003c")
    return (HEAD if standalone else "") + markup + mark + script.replace("__REPORT_DATA__", payload)


def build(report, standalone=False, lang=REFERENCE):
    """Return the report page as a string; raise ValueError listing everything wrong with the input."""
    report = check(report)[0]
    rid = (report.get("report") or {}).get("id")
    return page(dict(report, **car(report["body_type"])), ("title_report", rid) if rid else None, standalone, lang)


def catalog(reports=(), standalone=False, lang=REFERENCE):
    """The page for all rentals. The given reports are built in and shown only where the page has no database."""
    names = sorted(c["name"] for key, c in json.loads(COMPANIES.read_text()).items() if not key.startswith("ukazkova"))
    # body_types and companies feed the page's new-rental form: what a rental can be filed under
    return page({"catalog": True, "body_types": body_types(), "companies": names,
                 "rentals": [check(r, row=True)[0] for r in reports]}, ("title_catalog", ""), standalone, lang)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("report", nargs="*", help="report JSON, see examples/")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--standalone", action="store_true", help="add a doctype so the file opens outside an Artifact")
    ap.add_argument("--catalog", action="store_true", help="build the catalog page for all rentals")
    ap.add_argument("--row", action="store_true", help="write the checked report as a row for the catalog's rentals collection")
    ap.add_argument("--lang", default=REFERENCE, help="language of the page: %s (a file in assets/lang/)" % ", ".join(languages()))
    a = ap.parse_args()
    if not a.catalog and len(a.report) != 1:
        ap.error("give exactly one report JSON")
    try:
        reports = [json.loads(Path(p).read_text()) for p in a.report]
        if a.catalog:
            out = catalog(reports, a.standalone, a.lang)
        elif a.row:
            out = json.dumps(check(reports[0], row=True)[0], ensure_ascii=False, indent=1)
        else:
            out = build(reports[0], a.standalone, a.lang)
    except ValueError as e:
        sys.exit("report rejected:\n%s" % e)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)   # -o site/index.html on a fresh clone, out/catalog.html in a sandbox
    Path(a.out).write_text(out)
    if a.catalog:
        folder = Path(a.out).parent / "templates"
        folder.mkdir(exist_ok=True)
        for body in body_types():
            (folder / (body + ".json")).write_text(json.dumps(car(body)))
            print("wrote %s" % (folder / (body + ".json")), flush=True)
    print("wrote %s (%d kB)" % (a.out, len(out.encode()) // 1024), flush=True)


if __name__ == "__main__":
    main()
