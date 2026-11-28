---
name: car-damage
description: Document damage on a rental car as an interactive 3D report. Use when someone describes or photographs scratches, dents, cracks, stains, burns or missing parts on a hire vehicle, outside or inside, at pick-up or return and wants them recorded, compared or shown on the car. Produces a three.js page with a realistic car template, numbered damage pins on named body zones and a list of interior damage.
---

# Car damage report

Turn a damage description into a report page: a 3D car of the right body type, one numbered pin per damage, and a ledger of findings.

## Workflow

1. **Pick the body type.** Templates live in `assets/templates/`. Available now: `sedan`, `hatchback`, `estate`, `suv_compact`, `convertible`, `van` (mid-size panel van) and `van_large` (long high-roof panel van). If the car is something else, pick the closest and say so.
2. **Locate each damage as a pin ID**: `<zone>.<row>.<column>`, for example `door_front_left.lower.rear`.
   - Zones and their grid cells are listed in `assets/templates/<body_type>.zones.json` under `zones.<zone>.anchors`. Read that file; do not guess zone names.
   - Left and right are the car's own (driver sits on the left in LHD cars). Rows are `upper`, `middle`, `lower`. Columns are `front`, `center`, `rear` on side and top zones, `left`, `center`, `right` on front and rear zones.
   - `sedan` and `convertible` have `trunk_lid`, the others `tailgate` (on `van_large` it is the pair of rear wing doors). `estate`, `suv_compact` and both vans have `d_pillar_*`.
   - Both vans have `sliding_door_left` and `sliding_door_right` instead of rear doors and no rear side windows; on a real van with a single sliding door, use the side that has it.
   - `convertible` has two doors, no B or C pillars and a fabric top that is the zone `roof`.
   - The soft top, the vans' bumpers and the lower band of `van_large` stay black whatever `vehicle.color` says.
   - Damage inside the car has no pin: give it a place from the interior list instead (see Report JSON). Glass and door skins are body zones even when the damage is seen from inside; seats, trim, carpets, the boot and missing equipment are interior.
3. **Ask which language the page should be in**, unless the user has said: the whole page speaks one language, chosen when the artifact is created (see Language). Offer the language the user writes in.
4. **Write the report JSON** (shape below). When the user attached the rental agreement or photos, read them first (see Intake). Ask for anything that decides the record and is missing: which side, new or pre-existing, the make of the car, which rental company, and the rental agreement for its assistance number and terms link. Do not invent plate, VIN or mileage; leave unknown fields out.
5. **Build the page**: `python3 scripts/build_report.py report.json -o report.html --lang <code>` (without `--lang` the page is Czech). The script rejects unknown zones, cells and enum values and names each one; fix the JSON and rerun.
6. **Publish** `report.html` as an artifact. Where the Artifact tool takes `capabilities`, pass `{"db": {}, "sample": {"images": true}, "assets": {}}`: `db` keeps the records people add on the page with the report, shared by everyone who opens it; `sample` lets the page read photos (see Intake); `assets` lets the page keep the photos people add (see Photos), for those who may edit the artifact. Everyone who opens a page that declares `sample` with images is told it can send images to Claude; leave `sample` out when that is not wanted. Add `--standalone` only when the file is to be opened directly from disk.
7. **Later, pick up what people added.** With the `db` capability the added records are documents in the artifact's `damages` collection (read them with the artifact data tool), and the photos are rows of `photos` (see Photos). Without it the page keeps them in the viewer's browser and offers "Kopírovat doplněné záznamy", which copies the same JSON for the user to paste to you. Either way, merge them into `damages` in the report JSON, rebuild and republish.

## Language

The whole page is in one language, chosen when the artifact is created: every label, button and message, the dates and numbers, the name of the artifact and the address of the new-rental form. Build with `--lang <code>`; a catalog has one language for all its rentals. The choice lasts as long as the artifact: to change it, rebuild with another `--lang` and republish (the records stay as they are).

- Shipped: `cs` (the reference, and the default) and `en`, as `assets/lang/<code>.json`.
- Any other language: copy `assets/lang/cs.json` to `assets/lang/<code>.json` and translate every value. The code (`de`, `pl`, `pt-BR`) is also what the page uses to write dates and numbers, to sort and to pick number forms, so use a real language tag and set `"lang"` in the file to the same code.
- Keep every key and every `{name}` inside a text. A text with number forms is an object, `{"one": "{n} rental", "other": "{n} rentals"}`: give the forms the language has (`one`, `few`, `many`, `other`; `other` is required). `route_new` is part of an address: lower-case letters without accents, digits and hyphens. The script refuses a file that lacks a text or a `{name}` and names each one.
- A button's label never wraps and two buttons share one row on a 320 px phone, so keep labels about as long as the Czech or English ones. After adding a language, build the catalog in it and look at it at phone width before publishing.
- Records are not translated and do not need to be: they store zone ids, kinds and statuses, and a date typed on the page is stored as `YYYY-MM-DD`. What people type (notes, places, company names) stays as typed. Claude reading photos on the page is asked to write its notes in the page's language.

## Intake: from documents and photos

Two ways in, same data. Either way a person confirms what was read before it becomes a record.

**In the conversation.** When the user attaches the rental agreement, a handover protocol or photos of the car:

1. Read every attachment before asking anything. From the agreement and the handover protocol take: rental company, agreement number, make, model, plate, VIN, mileage, pick-up date and place, the assistance number with its hours, the link to the terms, and any damage already drawn or listed at pick-up (those are `status: existing`).
2. From each photo of damage take the panel, the spot on it, the kind, the severity and the rough size, and turn the spot into a pin from the zones file. Use a second photo or the plate in frame to tell left from right; if the side cannot be told, ask. A photo taken inside the car becomes an interior record: its place from the interior list, and which seat or door in the note.
3. Copy plates, VINs, agreement numbers and phone numbers character by character. What is not on the page or cannot be read stays out; do not fill it from memory.
4. A photo never says when the damage happened. Take `status` from the documents (listed at pick-up means `existing`) or ask the user; do not default it.
5. Show the user one short confirmation before building: what was read and from which document, what is missing, and the questions that decide the record (side, status). Then build the page, or the catalog row.

**On the page.** Photos can be read in three places, and each time the result is a proposal a person confirms:

- **When the rental is filed.** "Nová půjčka" opens with "Fotky smlouvy" and "Fotky škod". Photos of the agreement prefill the form, and the filled fields are highlighted for the person to check. Photos of damage are read right after the rental is saved, when the car and its zones are known: the protocol opens with one marker per damage found (`suggest`), or an interior record when the photo was taken inside the car.
- **In an open rental.** "Přidat fotky" in the group "Fotky" does the same for photos taken later. One photo may show several damages; a photo whose place cannot be told is counted and reported, not guessed, and keeps Claude's reason for the person who opens it.
- **While a record is filled in.** "Rozpoznat z fotky" inside the editor reads one damage and proposes its kind, severity and size (and the place, for an interior record). It never overwrites a note already written. The photo becomes that record's photo when the record is saved.

Photos of damage are kept with the protocol in all three cases (the agreement's photos are not): see Photos.

While photos are being read the page shows it: the button turns into a spinner, a strip says what is being done and how many seconds it has taken (no percentage: how long Claude needs is not known), a band of light passes over the car, and "Zrušit" gives the page back at once; an answer that arrives after that is dropped.

Whether the damage is new is never read from a photo: the person picks "při vrácení" or "při převzetí" every time. Reading is there only where the page was published with `sample` and the viewer's Claude can take images. Elsewhere "Přidat fotky" and the editor's "Přidat fotku" still keep the photos, and the page says that the damage on them is marked by hand; the form for a new rental has no photo buttons there. Only image files work on the page: a PDF agreement goes to you in the conversation. Photos are scaled down in the browser before they are sent (longest side 1600 px).

## Catalog: one page for all rentals

Use the catalog when the user keeps a history of rentals and wants one artifact instead of one per rental. It opens on an overview of the year: filters (year, month, a date range, whether the car is back or still out, the place), the newest rental in view turning slowly on a 3D stage, four counts (rentals, with how many of them are not returned yet; new damage; damage from pick-up; markers still to fill in), the rentals in time, and every rental as a row (date, place, whether the car is back and for how long it is still out, car, company, plate, counts).

The rentals in time are built as an instrument and read from the top (a Gantt chart with the answer first):

- **The card** shows one rental: its days as a large figure ("5 dní zbývá", "2 dny po termínu" in red, "3 dny trvala půjčka" for a car that is back), its span as a track with a node where today falls, the two dates under the track's ends, and "Otevřít protokol". Unasked it shows the newest car still out; with every car back, the newest rental. With more than one car out, two arrows beside the link step the card through the cars still out, from the newest to the oldest and round again ("2 / 4"); each step marks the car's bar on the strip and brings it into view, which is how a car on rental is found.
- **The strip** gives that rental its place in time: a ruler with a tick per day and a longer one per Monday, a bar per rental from pick-up to return, and the beam of today. A returned rental is a grey bar. A car still out shows the days gone in teal and the days left until `report.due` as a hatched outline; past that day the bar turns red. A car out with no `report.due` trails off in dashes. The name of the car stands over its bar and stays in sight for as long as any of the bar is on screen. Beside the name of a car still out stands the time left as a figure of its own ("zbývají 3 dny", red "2 dny po termínu"); a car out with no `report.due` says "bez termínu", so set `report.due` wherever the user wants a countdown. The strip covers what the filters cover (the year, one month, or everything), scrolls sideways inside its own box so a week stays readable on a phone, and opens on today. The order is the same everywhere on the timeline: the cars still out first, then the rest, each from the newest to the oldest. The strip shows the first three of them and, under it, "Zobrazit všech 8 půjček" opens it to all ("Jen 3 nejnovější" closes it again); a step of the card to a car that is not among the three opens it too. Rentals follow one another along a row: a new row starts only where two rentals overlap in time (a car out with no day agreed counts up to today), and a name with no room before the next bar is shortened or left to the card. The month names stay in sight while any of the month is on screen and are the month filter.
- **The map** under the strip is the whole stretch at once, with a frame around the part in view; a tap or a drag on it moves the strip, and "Dnes" beside the title brings the strip back to today.

A tap on a bar puts that rental on the card and does not leave the overview; a mouse over a bar previews it there; with a keyboard the strip is one tab stop: left and right walk the rentals in time, up and down in the order of the page, Home and End go to its first and last. Light runs along the bar of a car still out and the node of today pulses, for viewers who have not asked for reduced motion.

Each screen has its own address, so a link can go straight to it and the browser's Back works: `<catalog link>#p-<report.id>` opens one rental's protocol (when you tell the user about a rental, give this link), `<catalog link>#nova-pujcka` the form for a new one (that is the Czech page; the word is `route_new` of the page's language, `#new-rental` in English). Only a `report.id` made of letters, digits and hyphens gets an address, so number protocols that way (`PV-2026-0412`).

The filters read `report.date` (`26. 11. 2026` or `2026-11-26`) and `report.location`. Give every rental a date, and spell a place the same way each time (`Praha, letiště`), or it becomes a second entry in the place filter. A rental without a date shows only under "Všechny roky".

1. **Publish it once.** `python3 scripts/build_report.py --catalog --lang <code> -o out/catalog.html` writes the page and, beside it, `out/templates/<body_type>.json` for every template (the model with its zones; artifacts do not serve `.glb`). Publish `catalog.html` with `capabilities {"db": {}, "sample": {"images": true}, "assets": {}}` and those files as `files` under the same paths, `templates/<body_type>.json`. The page fetches the car by `body_type`. Rebuild and republish when a body type is added or a template changes.
2. **Add a rental = one database write.** Write the report JSON as usual (it must have `report.id`), check it with `python3 scripts/build_report.py --row report.json -o row.json`, and set `row.json` as the document `rentals/<report.id>` in the artifact's database. No rebuild, no republish. Changing or removing a rental is the same document. People add rentals themselves with "Nová půjčka" on the page; those rows have the same shape.
3. **Records people add on the page** land in the `damages` collection, each with a `rental` field naming its rental. Merge them into that rental's `damages` when the user asks, as above.
4. **One rental for an outsider.** Everyone who can open the catalog sees every rental in it, with plates, VINs and agreement numbers. To hand a single report to a rental company or an insurer, build it the single way (workflow above) and share that page, not the catalog.

Reports given after `--catalog` on the command line are built into the page and shown only where it has no database (a page served by a local web server, with `templates/` beside it); do not use them to seed a published catalog.

## Report JSON

```json
{
  "body_type": "sedan",
  "vehicle": {"make": "Škoda", "model": "Octavia", "plate": "5AB 1234", "color": "#8b9299", "vin": "...", "mileage_km": 48210},
  "rental": {"company": "hertz", "agreement_no": "RA-...", "terms_url": "https://...", "helplines": [{"label": "Asistenční služba", "phone": "...", "hours": "nonstop"}]},
  "report": {"id": "PV-2026-0412", "date": "26. 11. 2026", "location": "Praha, letiště", "inspector": "J. Novák"},
  "damages": [
    {"pin": "door_front_left.lower.rear", "type": "scratch", "severity": "moderate", "status": "new", "size_cm": 18, "note": "..."},
    {"interior": "seat_rear", "type": "stain", "severity": "minor", "status": "new", "size_cm": 8, "note": "..."}
  ]
}
```

- A damage is either on the body (`pin`) or inside the car (`interior`), never both.
- `type` on the body: `scratch`, `dent`, `crack`, `chip`, `paint`, `missing`, `other`
- `interior`: `seat_driver`, `seat_passenger`, `seat_rear`, `seat_belt`, `dashboard`, `steering_wheel`, `controls` (switches and screens), `center_console`, `door_trim`, `headliner`, `floor` (floor and mats), `cargo` (boot, or a van's load space), `equipment` (mats, parcel shelf, first-aid kit, cables), `other`. The list is the same for every body type; say which seat, door or side in `note`.
- `type` inside the car: `stain` (stains and dirt), `tear`, `burn`, `scratch`, `crack`, `missing`, `odor`, `other`. The script rejects a body-only kind such as `dent` on an interior record.
- `severity`: `minor`, `moderate`, `severe`
- `status`: `existing` (recorded at pick-up) or `new` (found at return). This is what decides liability, so never default it silently.
- A damage may be only a marker: `{"pin": "...", "at": [x, y, z, nx, ny, nz]}` with no `type`, `severity` or `status`. That is what the page stores when someone marks a spot on the car without filling it in. Keep such markers when you merge; do not guess their details. A record with only some of the three fields is rejected. The same holds for `{"interior": "..."}` alone, which is what a photo read on the page leaves behind.
- A marker may carry `"suggest": {"type": "...", "severity": "...", "size_cm": 12}`: what a photo read on the page proposed. It is not a finding until a person confirms it with a status; when you merge, keep it as a marker and ask, do not promote it.
- `photo` and `spot` are optional and go together with a stored photo (see Photos): `photo` is the id of the photo's row, `spot` is `[x, y]`, where on that photo the damage is, as fractions of its width and height from the top left. The script rejects a `spot` outside 0 to 1 or without `photo`.
- `at` is optional: the exact clicked point and surface normal in the template's coordinates. The page writes it; when you place a damage yourself, leave it out and the pin sits on the grid cell of its `pin`.
- `report.due` is the day the car is to be returned by the rental agreement (`YYYY-MM-DD` or `3. 12. 2026`). With it the page can say how long the car is still the renter's ("zbývají 3 dny"), that it is due today, or how many days it is overdue. Take it from the agreement; leave it out when it is not known.
- `report.returned` is the day the car came back (`YYYY-MM-DD` or `28. 11. 2026`). Leave it out while the car is still out: that is what marks a rental as not returned. Take it from the return protocol or ask; a damage with `status: new` does not by itself mean the car is back.
- `vehicle.make` is required: the report always names the make of the rented car. `vehicle.model` is optional.
- `vehicle.color`: hex paint colour; the template is repainted with it.
- `rental` is required: the report always names the rental company. `{"company": "<id>"}` picks the spelling from `assets/rental_companies.json` (names only: `hertz`, `sixt`, `okmobility`, `europcar`, `topcar`, `budget`); any other company goes in as `{"name": "..."}`.
- Everything specific to the rental comes from the renter's own rental agreement, given inline next to the company: `"agreement_no"`, `"terms_url"` (https) and `"helplines": [{"label": "...", "phone": "...", "hours": "..."}]`. Ask for a photo or PDF of the agreement, or for the assistance number printed on it or on the key tag, and copy the number exactly. Terms and help lines differ by country and change, so never take them from memory or from a web search; if the user cannot provide them, leave them out and the page tells the reader to look in the agreement.
- `"example": true` at the top level marks the page as sample data. Use it for demos only.

Complete samples: one per body type in `examples/`.

## The page

Glass panes over a mist gradient in the Zen palette (teal accent, light and dark), laid out for a phone first. When a report opens, the camera sweeps in from the far side of the car; viewers who ask their system for reduced motion get the still view.

Buttons and switches are glass tiles with squared corners, not pills; a choice of two or three is one segmented switch whose lit tile shows the choice (a severity lights up in its own colour).

Turning the car: with a mouse, drag; zoom with the + and − buttons or Ctrl and the wheel (a plain wheel scrolls the page). On a touch screen a sideways swipe turns the car, an up or down swipe scrolls the page, two fingers zoom.

On the car a record is a sticker: a small round label with the record's number, filled for new damage, white with a coloured rim for pre-existing, dashed while it waits to be filled in, coloured by severity. Stickers keep the same size in screen pixels at every zoom (about 23 px across on a phone), so they are found without zooming in and do not cover the car. Clicking a ledger row turns the car towards the sticker, steps in only a little so the surrounding part of the car stays in view, and puts a ring around it.

Every rental says whether the car is back. In a rental of the catalog the header has the switch "Půjčené / Vrácené": one tap on "Vrácené" stores today as the day of return, the date beside it can be changed, and clearing it puts the car back on rental. While the car is out the header has "Vrátit do" instead, the day it is due back, and under it how long that leaves. The page writes `report.returned` and `report.due` into the rental's row (`rentals/<report.id>`); "Nová půjčka" asks for "Vrátit do" too, and reading the agreement fills it in. The overview shows the state as a tag on each row ("půjčené, zbývají 3 dny" stands out, an overdue car is red, "vráceno 28. 11. 2026" is quiet). A single report page, and a rental built into a page without a database, shows the same as a tag beside the plate, from `report.returned` in its JSON.

The car render sits right under the vehicle header; the records and the rental company's panel come below it.

A click on the car stands a pointer (a teal drop with a plus) on that exact spot, so the user sees where they clicked; the pointer is only ever the one spot being placed. Another click moves it, and "Přidat značku" turns it into a marker. The line under the car always says where the dot is or what the next click will do. A placed marker can be moved later with "Přemístit" (the next click on the car is its new spot).

People mark damage on the car themselves. With "Označovat dotykem" switched on, every click on the model drops a numbered marker at that exact spot, as many as they like; nothing has to be filled in, the point is that the marker is there. A marker shows with a dashed ring and as "Označené poškození, čeká na vyplnění" in the list. "Vyplnit" opens the editor right under that record (kind, severity, found at pick-up or at return, size, note); a record is saved only with all three of kind, severity and status. Added records are marked "doplněno v protokolu" and can be edited or removed; the records built into the report cannot be changed on the page.

The list has two groups. "Karoserie" holds the records pinned on the car, numbered as their pins. "Interiér" holds damage inside the car: "Přidat záznam" opens the same editor with a list of places instead of a spot on the model, and the record is saved only when it is complete. Interior records carry letters (A, B, C) and a square badge, so nobody looks for their pin on the car, and they count in the overview's totals like any other record.

### Photos

The group "Fotky" in the protocol holds every photo of damage added to the rental, as thumbnails. Under each is what the photo shows, or "Neurčeno" while nobody has said; a small number counts the records made from it.

A tap on a thumbnail opens the photo large. There a person can go through the photos ("Předchozí", "Další"), say what the photo shows, and mark what else they see: a tap on the photo stands the pointer on that spot and "Přidat značku" leaves a record there. As soon as a spot is picked, the same button also appears at the top of the viewer, beside "Zavřít", and stays there while the viewer scrolls, so nobody has to scroll down past the car to keep the mark. The record is a marker like one placed on the car (or an interior record), it waits to be filled in, and it needs the photo to say what it shows first.

What the photo shows ("Co je na fotce") is picked on the car itself, not from a long list. While a photo is open the 3D car sits in the viewer, turned to the part Claude recognised if it recognised one (and its reason shown if it did not). A tap on a part picks it: the part lights up, its name stands above the car, and the pointer marks the exact spot, which is where the next marker made from this photo goes on the car. Only the records of the open photo show on the car meanwhile, so nothing hides the part to tap. A switch above the car says whether the photo is of the body ("Karoserie") or was taken inside ("Interiér"); inside, the place is one of the short list of interior places. "Vybrat díl ze seznamu" under the car opens the parts by name, for a keyboard or a screen reader and for a browser without 3D; a part picked there puts the marker in the middle of that part. The records of the photo are listed beside it; each can be filled in from there and its mark moved ("Přemístit značku": pick the new place, then the button). Marks that Claude placed are approximate and are moved the same way.

A record made from a photo shows that photo's thumbnail beside it in the list. A tap on it calls the photo back with the record's own mark lit. "Odebrat fotku" removes a photo after one question; its records stay.

Where the page is published with `db` and `assets`, a photo is stored as an asset of the artifact (scaled to 1600 px) and a row of the `photos` collection: `{"rental": "<report.id>", "asset": "<asset id>", "zone": "<zone id>" or "interior": "<place>", "note": "...", "created": "<ISO time>"}`. A record points at it with `"photo": "<the row's id>"` and `"spot": [x, y]`. Only people who may edit the artifact can store photos; for anyone else, and on a page without those capabilities, added photos live until the page is closed and the page says so. Everyone who can open the artifact can see its photos, so the catalog's warning about outsiders holds for them too.

To attach a photo from the conversation yourself: upload it as an asset of the artifact (the Artifact tool, publish with `asset: true`), add a `photos` row with that asset id, the rental and `created` (the page lists photos by `created`; a row without it is not shown), then set `photo` on the damage, in the `damages` collection or in the rental's row.

Required fields carry a red star after their name and each form says once what the star means: body type, make, rental company and protocol number in "Nová půjčka"; kind, severity and when it was found (plus the place, inside the car) in a record. A save that stops at a missing field rings that field, focuses it and names it; the ring goes when the field is touched.

Layout rules the page keeps, and that any change to it must keep: spacing comes from one scale (the `--s1` to `--s5`, `--pad` and `--gap` tokens at the top of `assets/viewer.html`), a button's label never wraps, and two buttons that belong together sit on one row at every width down to a 320 px phone. `tests/browser/e2e.mjs` checks all three on ten device profiles.

The labels quoted in this file are the Czech ones; a page built in another language shows that language's (see Language). Templates are low-poly procedural models, not manufacturer-specific shapes: a pin marks the panel and the area of it, not a millimetre position.
