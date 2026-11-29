# car-damage

A Claude skill that turns "there is a scratch on the left front door" into a rental-car damage report you can turn around in 3D.

![Overview of all rentals: filters, the newest car on a 3D stage with its damage pins, and the counts for the year](docs/img/overview_desktop.png)

## Why

When you pick up a rental car you get a few minutes and a paper sketch to record every scratch. When you return it, the question is always the same: was that there before? The photos sit in your camera roll with no place on the car, the sketch says "left side", and the one detail that decides who pays, whether the damage was recorded at pick-up or found at return, is written nowhere.

This skill gives Claude a way to keep that record properly. You describe the damage or send photos and the rental agreement, and Claude builds a page with:

- a 3D model of the right body type, painted in the car's colour,
- one numbered pin per damage, placed on a named zone of the body (`door_front_left.lower.rear`),
- the kind, severity, size and status of every damage: **recorded at pick-up** or **new at return**,
- damage inside the car (seats, trim, boot, missing equipment) as a list of its own,
- the rental company, the agreement number and the assistance line, taken from your own agreement.

Claude does not invent a plate, a VIN, a mileage or a status. What it cannot read from your documents it asks for or leaves out.

## What you get

| <img src="docs/img/protocol_phone.png" width="200" alt="Protocol of one rental on a phone: plate, dates and the 3D car with numbered pins"> | <img src="docs/img/records_phone.png" width="200" alt="List of damage records with kind, size, severity, status and zone id"> | <img src="docs/img/photo_phone.png" width="200" alt="Photo viewer in the dark theme with a spot picked on the photo"> | <img src="docs/img/timeline_phone.png" width="200" alt="Timeline of rentals in the dark theme with the days left until return"> |
|:-:|:-:|:-:|:-:|
| One rental, with the car and its pins | Every record says when it was found | A damage marked on a photo | Days left until the car is due back |

The pictures show the Czech page built from the sample data in `skill/car-damage/examples/`. The page also ships in English.

### One report

A single page for one rental. This is the one to hand to a rental company or an insurer.

![Protocol of one rental on a desktop: vehicle header, preset views and the car with six numbered pins](docs/img/protocol_desktop.png)

- Turn the car, zoom, or jump to a preset view. A click on a record turns the car towards its pin.
- A pin is filled for new damage, white with a coloured rim for damage from pick-up, and coloured by severity.
- People mark damage themselves: a tap on the car leaves a numbered marker on that exact spot. It can be filled in later, or never. The point is that the marker is there.

### A catalog of all rentals

One page for the whole history, so there is one link instead of one per rental.

![Timeline: a card with the days left for the car still on rental, and a strip with one bar per rental](docs/img/timeline_desktop.png)

- Filters by year, month, date range, place and whether the car is back.
- The timeline answers first what matters most: how many days are left until the car on rental is due back. An overdue car turns red.
- A new rental is one form on the page, or one database write by Claude. Nothing is rebuilt.
- Every rental has its own address, so a link opens its protocol directly.

### Photos

- Photos of damage are kept with the rental. A tap on a photo marks the damage on it, and the same damage gets its pin on the car.
- Where the page may ask Claude (an artifact on claude.ai), photos of the rental agreement prefill the form for a new rental and photos of damage are turned into proposed markers.
- A person confirms every proposal. Whether a damage is new is never read from a photo: someone always picks "at pick-up" or "at return".

### Languages

Czech (the default) and English. Another language is one JSON file in `skill/car-damage/assets/lang/`; the build script refuses a file with a missing text and names it.

## The car templates

![Seven body types rendered side by side: sedan, hatchback, estate, compact SUV, convertible, van and large van](docs/img/body_types.png)

Seven body types come out of one parametric Blender script: `sedan`, `hatchback`, `estate`, `suv_compact`, `convertible`, `van` and `van_large`. Each is a `.glb` model of about 1.2 MB and a zone map.

A template has up to 42 named zones (doors, fenders, pillars, bumpers, lights, glass, wheels, roof) and each zone has a 3 by 3 grid of cells. A pin is `<zone>.<row>.<column>`. The build script rejects an unknown zone or cell by name, so a typo cannot put a pin on the wrong panel.

The models are low-poly and generic on purpose. A pin marks the panel and the area of it, not a position in millimetres.

## Try it

You need Python 3 (standard library only) and a connection to the internet, because the page loads three.js from a CDN.

```bash
git clone https://github.com/tirnovar/car-damage-templates.git
cd car-damage-templates
python3 skill/car-damage/scripts/build_report.py skill/car-damage/examples/sedan.json -o report.html --standalone
open report.html
```

The catalog with all seven samples needs a local web server:

```bash
python3 skill/car-damage/scripts/build_report.py --catalog skill/car-damage/examples/*.json -o site/index.html --standalone
(cd site && python3 -m http.server 8000)
```

Then open `http://127.0.0.1:8000/`. Add `--lang en` to either command for the English page.

## Use it as a skill

**In Claude Code.** Copy the skill folder to where Claude Code looks for personal skills. `-L` matters: it copies the templates the folder links to.

```bash
cp -RL skill/car-damage ~/.claude/skills/car-damage
```

**In the Claude app.** Upload the packaged skill once:

1. Download [`car-damage.zip`](https://github.com/tirnovar/car-damage-templates/raw/main/dist/car-damage.zip) (3.3 MB).
2. On claude.ai open [Customize > Skills](https://claude.ai/customize/skills), press "+", then "+ Create skill" and "Upload a skill", and pick the ZIP.
3. Check that "Code execution and file creation" is on in Settings > Capabilities. Skills do not run without it.

The skill was built and tested with Claude Code. In a chat in the app the same script builds the same page, but that path is not tested yet, on the phone apps in particular, and the catalog's shared database and stored photos depend on how the page is published.

Then talk to Claude:

> I picked up a grey Octavia from Hertz at Prague airport. There is an 18 cm scratch low on the left front door and a chip in the windscreen. Make a damage report.

Claude picks the body type, asks for what decides the record (which side, at pick-up or at return), writes the report JSON, builds the page and publishes it as an artifact. [`SKILL.md`](skill/car-damage/SKILL.md) is the full reference: the workflow, the report format, the catalog and how photos are handled.

A published page can use three artifact capabilities: a shared database for the records people add, the ability to ask Claude to read photos, and storage for the photos. Without them the page still works; added records stay in the viewer's browser and can be copied out.

## Report format

```json
{
  "body_type": "sedan",
  "vehicle": {"make": "Škoda", "model": "Octavia", "plate": "5AB 1234", "color": "#8b9299"},
  "rental": {"company": "hertz", "agreement_no": "RA-..."},
  "report": {"id": "PV-2026-0412", "date": "26. 11. 2026", "due": "3. 12. 2026", "location": "Praha, letiště"},
  "damages": [
    {"pin": "door_front_left.lower.rear", "type": "scratch", "severity": "moderate", "status": "new", "size_cm": 18},
    {"interior": "seat_rear", "type": "stain", "severity": "minor", "status": "existing"}
  ]
}
```

One complete sample per body type is in [`skill/car-damage/examples/`](skill/car-damage/examples/).

## What is in the repository

| Folder | Contents |
|---|---|
| `skill/car-damage/` | The skill: `SKILL.md`, the page (`assets/viewer.html`, one file, three.js r128), the build script, the languages and the samples |
| `templates/` | The built templates: a `.glb` and a `.zones.json` per body type, plus preview renders |
| `generator/` | The Blender script that builds a template from the parameters in `generator/params/` |
| `tests/` | Unit tests of the templates and the skill, and browser suites for ten device profiles |
| `dist/` | The skill packaged for upload to the Claude app |

Rebuilding a template needs Blender (built with 5.3):

```bash
blender -b -P generator/build_car.py -- --type sedan
blender -b -P generator/check_shell.py
```

Running the tests:

```bash
(cd tests && npm install)
python3 -m unittest discover -s tests
```

The browser suites in `tests/browser/` need Playwright with Chromium and WebKit. The commands are at the top of each file.

After a change to the skill, rebuild the package for the app. A unit test fails while it is out of date.

```bash
(cd skill && zip -rq -X -FS ../dist/car-damage.zip car-damage -x '*/previews/*' '*/__pycache__/*' '*.DS_Store')
```

## Limits

- The templates are generic shapes, not models of particular cars. Pick the closest body type.
- `suv_full` and `pickup` have parameters in the generator but no built template yet.
- Photos are read only where the page can ask Claude. Elsewhere they are kept and the damage on them is marked by hand.
- Everyone who can open a catalog sees every rental in it, with plates and VINs. Hand outsiders a single report, not the catalog.

## License

[MIT](LICENSE). Take it, change it, build on it. The license covers everything in the repository: the skill, the generator, the car templates and the sample reports.

three.js is not part of the repository. The page loads it from a CDN, under its own MIT license.
