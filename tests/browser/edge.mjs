// Browser check of the report page. Needs Playwright with Chromium and WebKit, and the pages served locally:
//   python3 skill/car-damage/scripts/build_report.py --catalog skill/car-damage/examples/*.json -o site/cat3/index.html --standalone
//   python3 skill/car-damage/scripts/build_report.py --catalog -o site/empty/index.html --standalone
//   python3 skill/car-damage/scripts/build_report.py skill/car-damage/examples/sedan.json -o site/sedan.html --standalone
//   python3 skill/car-damage/scripts/build_report.py --catalog --lang en -o site/en/index.html --standalone
//   (cd site && python3 -m http.server 48713 --bind 127.0.0.1)
// PLAYWRIGHT = path to playwright's index.js, BASE = where the pages are served, OUT = where screenshots go.
// Edge cases of the page in one engine + device profile:  node edge.mjs <chromium|webkit> <phone|desktop>
const pw = (await import(process.env.PLAYWRIGHT || '/opt/homebrew/lib/node_modules/playwright/index.js')).default;
const SITE = process.env.BASE || 'http://127.0.0.1:48713/', OUT = process.env.OUT || '.';
const [engine, size] = process.argv.slice(2);
const phone = size === 'phone';
const device = phone ? (engine === 'webkit' ? pw.devices['iPhone 15 Pro'] : { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true }) : { viewport: { width: 1280, height: 800 } };
const BASE = SITE;
let failed = 0;
const ok = (cond, what, detail = '') => { if (!cond) failed++; console.log((cond ? '  ok   ' : '  FAIL ') + what + (detail !== '' ? '  [' + detail + ']' : '')); };
const b = await pw[engine].launch();
const errs = [];
const open = async (url, opt = {}, init, prep) => {
  const ctx = await b.newContext({ ...device, ...opt });
  if (init) await ctx.addInitScript(init);
  if (prep) await prep(ctx);
  const p = await ctx.newPage();
  p.on('pageerror', e => errs.push(String(e))); p.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });
  await p.goto(url); await p.waitForTimeout(3800);
  return p;
};
const plus = n => { const d = new Date(); d.setDate(d.getDate() + n); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };   // a day n days from today
const setDate = (p, id, v) => p.evaluate(([id, v]) => { const i = document.getElementById(id); i.value = v; i.dispatchEvent(new Event('input', { bubbles: true })); i.dispatchEvent(new Event('change', { bubbles: true })); }, [id, v]);
const tap = (p, sel) => phone ? p.locator(sel).first().tap() : p.locator(sel).first().click();
// a tap on the photo in the viewer, at a fraction of its width and height
const onPhoto = async (p, fx, fy) => { await p.locator('#shot-frame').scrollIntoViewIfNeeded(); const r = await p.locator('#shot-frame').boundingBox(); await (phone ? p.touchscreen.tap(r.x + r.width * fx, r.y + r.height * fy) : p.mouse.click(r.x + r.width * fx, r.y + r.height * fy)); await p.waitForTimeout(250); };
const onCar = async (p, fx, fy) => { await p.locator('#shot-car canvas').scrollIntoViewIfNeeded(); const r = await p.locator('#shot-car canvas').boundingBox(); await (phone ? p.touchscreen.tap(r.x + r.width * fx, r.y + r.height * fy) : p.mouse.click(r.x + r.width * fx, r.y + r.height * fy)); await p.waitForTimeout(300); };
const markAt = p => p.evaluate(() => [...document.querySelectorAll('#shot-marks .mark')].map(m => parseFloat(m.style.left).toFixed(0) + '/' + parseFloat(m.style.top).toFixed(0) + (m.getAttribute('aria-current') ? '*' : '')).join(' '));
const overflow = p => p.evaluate(() => document.documentElement.scrollWidth - innerWidth);
console.log('== edge ' + engine + ' ' + size);

// ---- an empty catalog: nothing to show yet, and the first rental can be filed ----
let p = await open(BASE + 'empty/index.html');
ok(await p.locator('#board').isHidden() && /zatím není žádná půjčka/.test(await p.locator('#cat-note').textContent()) && await p.locator('#new-rental').isVisible(), 'empty catalog says so and offers the first rental');
await tap(p, '#new-rental'); await p.waitForTimeout(700);
ok(/^PV-\d{4}-0001$/.test(await p.locator('#in-id').inputValue()), 'the first protocol number is 0001', await p.locator('#in-id').inputValue());
// the date box: the system control lies over our text and takes the tap
ok(await p.evaluate(() => { const i = document.getElementById('in-date'); i.scrollIntoView({ block: 'center' }); const r = i.parentNode.getBoundingClientRect(); return document.elementFromPoint(r.left + r.width / 3, r.top + r.height / 2) === i; }), 'a tap on the date box lands on the system date control');
ok(await p.evaluate(() => { const i = document.getElementById('in-color'); i.scrollIntoView({ block: 'center' }); const r = i.parentNode.getBoundingClientRect(); return document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === i && i.parentNode.querySelector('.show').textContent === '#8b9299'; }), 'and on the colour box on the system colour control');
await p.context().close();

// ---- the cars still out: the card steps through them, the strip starts a row only where two rentals overlap, and says the days left ----
const car = (make, model, from, due, back) => ({ body_type: 'sedan', vehicle: { make, model, plate: '1AB 2345' }, rental: { name: 'Hertz' }, damages: [],
  report: Object.assign({ id: 'T-' + model, date: plus(from) }, due != null ? { due: plus(due) } : {}, back != null ? { returned: plus(back) } : {}) });
const fleet = [car('Opel', 'Vivaro', -200), car('Dacia', 'Duster', -20, null, -12), car('Ford', 'Focus', -9, -2), car('Škoda', 'Fabia', -4, 3), car('Škoda', 'Octavia', -2), car('Kia', 'Ceed', 9, 14)];
p = await open(BASE + 'empty/index.html', {}, 'try { localStorage.setItem("car-damage:rentals", ' + JSON.stringify(JSON.stringify(fleet)) + '); } catch (e) {}');
await p.locator('#fl-year').selectOption(''); await p.waitForTimeout(900);
const focus = async () => (await p.locator('#g-focus').innerText()).replace(/\s+/g, ' ');
const at = () => p.locator('.f-step span').textContent();
const names = () => p.evaluate(() => [...document.querySelectorAll('.g-item .lab span')].map(l => l.textContent).join('|'));
const seen = () => p.evaluate(() => { const g = document.getElementById('gantt').getBoundingClientRect(), r = document.querySelector('.g-item[aria-pressed=true] .bar').getBoundingClientRect(); return Math.min(r.right, g.right) - Math.max(r.left, g.left) > 12; });
ok(await names() === 'Škoda Octavia|Škoda Fabia|Ford Focus' && await p.locator('#g-all').textContent() === 'Zobrazit všech 6 půjček' && await p.locator('#g-all').getAttribute('aria-expanded') === 'false',
  'the strip shows the three newest cars out and offers the rest', await names());
ok(/^Škoda Octavia/.test(await focus()) && /3 dny od převzetí/.test(await focus()) && await at() === '1 / 4', 'the card opens on the newest car out and counts the others', (await focus()).slice(0, 60));
const pair = await p.evaluate(() => { const a = document.getElementById('f-prev').getBoundingClientRect(), z = document.getElementById('f-next').getBoundingClientRect(); return a.top === z.top && Math.min(a.width, a.height, z.width, z.height); });
ok(pair >= 40, 'its two arrows share a row and are a finger wide', String(pair));
await tap(p, '#f-next'); await p.waitForTimeout(900);
ok(/^Škoda Fabia/.test(await focus()) && /3 dny zbývají/.test(await focus()) && await at() === '2 / 4' && /Fabia/.test(await p.locator('.g-item[aria-pressed=true]').textContent()) && await seen(), 'the arrow moves the card to the next car out, and the strip marks it', (await focus()).slice(0, 50));
await tap(p, '#f-next'); await tap(p, '#f-next'); await p.waitForTimeout(1100);
ok(/^Opel Vivaro/.test(await focus()) && await at() === '4 / 4' && await p.locator('.g-item').count() === 6 && await p.locator('#g-all').getAttribute('aria-expanded') === 'true' && await seen(),
  'a step to a car out that is not among the newest three opens the strip to all, so that it is found', (await focus()).slice(0, 40));
ok(await names() === 'Škoda Octavia|Škoda Fabia|Ford Focus|Opel Vivaro|Kia Ceed|Dacia Duster', 'all of them: the cars out first, then the rest, each from the newest to the oldest', await names());
const lanes = await p.evaluate(() => { const row = {}; [...document.querySelectorAll('.g-item')].forEach(i => { row[i.querySelector('.lab span').textContent] = (parseInt(i.style.top) - 28) / 48; }); return row; });
ok(lanes['Škoda Octavia'] === 0 && lanes['Kia Ceed'] === 0 && lanes['Dacia Duster'] === 0 && lanes['Škoda Fabia'] === 1 && lanes['Ford Focus'] === 2 && lanes['Opel Vivaro'] === 3,
  'rentals follow one another along a row; a new row starts only where two overlap in time', JSON.stringify(lanes));
const tags = await p.evaluate(() => [...document.querySelectorAll('.g-item .lab')].map(l => l.querySelector('span').textContent + '=' + ((l.querySelector('small') || {}).textContent || '') + ((l.querySelector('small.n.late') && '!') || (l.querySelector('small.n') && '#') || '')).join('|'));
ok(/Ford Focus=2 dny po termínu!/.test(tags) && /Škoda Fabia=zbývají 3 dny#/.test(tags) && /Škoda Octavia=· bez termínu(\||$)/.test(tags) && /Kia Ceed=· 9 dní do převzetí/.test(tags) && /Dacia Duster=(\||$)/.test(tags),
  'each bar says the days left until its return as a figure; none where no day is agreed', tags);
ok(await p.evaluate(() => { const g = document.getElementById('gantt').getBoundingClientRect(), l = [...document.querySelectorAll('.g-item .lab')].filter(l => /Vivaro/.test(l.textContent))[0].getBoundingClientRect(); return l.left >= g.left && l.right <= g.right + 1; }),
  'the name of a rental that began long before the part in view stays in sight');
await p.locator('#gantt').evaluate(g => { g.scrollLeft = 0; }); await p.waitForTimeout(300);
await tap(p, '#f-next'); await p.waitForTimeout(1300);
ok(/^Škoda Octavia/.test(await focus()) && await at() === '1 / 4' && await seen(), 'past the last car out the step comes round to the first, and brings its bar into view from far away in time');
await tap(p, '#f-prev'); await p.waitForTimeout(900);
ok(/^Opel Vivaro/.test(await focus()) && await at() === '4 / 4', 'and back from the first to the last');
if (!phone) {
  await p.locator('#f-next').focus(); await p.keyboard.press('Enter'); await p.waitForTimeout(600); await p.keyboard.press('Enter'); await p.waitForTimeout(600);
  ok(/^Škoda Fabia/.test(await focus()) && await p.evaluate(() => document.activeElement.id) === 'f-next', 'from the keyboard the arrow keeps the focus while the card is drawn anew');
  await p.locator('.g-item[aria-pressed=true]').focus(); await p.keyboard.press('ArrowDown'); await p.waitForTimeout(500);
  const down = (await focus()).slice(0, 10); await p.keyboard.press('ArrowLeft'); await p.waitForTimeout(500);
  ok(/^Ford Focus/.test(down) && /^Dacia Dust/.test(await focus()), 'on the strip the down arrow goes to the next row, the left arrow to the rental before it in time', down + ' > ' + (await focus()).slice(0, 12));
}
await tap(p, '.g-item:has(.g-done)'); await p.waitForTimeout(700);
ok(/^Dacia Duster/.test(await focus()) && await at() === '4', 'a returned rental on the card: the step shows how many cars are out');
await tap(p, '#g-all'); await p.waitForTimeout(600);
ok(await names() === 'Škoda Octavia|Škoda Fabia|Ford Focus' && /^Škoda Octavia/.test(await focus()) && await overflow(p) === 0, 'closed again, the strip keeps the newest three and the card returns to the first of them', 'overflow ' + await overflow(p));
await p.locator('#chart').scrollIntoViewIfNeeded(); await p.waitForTimeout(400);
await p.screenshot({ path: `${OUT}/edge_${engine}_${size}_out.png` });
await p.context().close();

// ---- hostile content: the longest names a rental could carry, no date, no plate ----
const long = [{ body_type: 'van_large', vehicle: { make: 'Mercedes-Benz', model: 'Sprinter 519 CDI L4H3 Extra Long Wheelbase Panel Van Automatic' },
  rental: { name: 'Mezinárodní půjčovna užitkových vozidel a přívěsů Brno-venkov, spol. s r.o.', helplines: [{ label: 'Nepřetržitá asistenční služba pro užitková vozidla nad 3,5 tuny', phone: '+420 800 123 456 789 000' }] },
  report: { id: 'DLOUHE-CISLO-PROTOKOLU-2026-000000000123', location: 'Letiště Václava Havla Praha, Terminál 2, parkoviště P1 Economy, stání 4127', inspector: 'Ing. Maxmilián Schwarzenberg-Lobkowicz, Ph.D.' },
  damages: [{ pin: 'hood.middle.center', type: 'scratch', severity: 'severe', status: 'new', note: 'Pneumonoultramicroscopicsilicovolcanoconiosis_bez_mezer_'.repeat(4) }] }];
p = await open(BASE + 'cat3/index.html', {}, 'try { localStorage.setItem("car-damage:rentals", ' + JSON.stringify(JSON.stringify(long)) + '); } catch (e) {}');
await p.locator('#fl-year').selectOption(''); await p.waitForTimeout(700);
ok(await p.locator('.rent').count() === 8 && await overflow(p) === 0, 'a rental with very long names and no date fits the list', 'overflow ' + await overflow(p));
await p.locator('#fl-place').selectOption({ index: 1 }); await p.waitForTimeout(400);
ok(await overflow(p) === 0, 'and its long place fits the place filter');
await p.goto(BASE + 'cat3/index.html#p-DLOUHE-CISLO-PROTOKOLU-2026-000000000123'); await p.waitForTimeout(4200);
ok(await p.locator('#model').count() === 1 && await overflow(p) === 0, 'its protocol fits too', 'overflow ' + await overflow(p));
await p.screenshot({ path: `${OUT}/edge_${engine}_${size}_long.png`, fullPage: !phone });

// ---- the 3D stage: the wheel does not trap the page, the buttons zoom ----
if (!phone) {
  await p.evaluate(() => window.scrollTo(0, 0));
  const c = await p.locator('#view').boundingBox();
  await p.mouse.move(c.x + c.width / 2, c.y + c.height / 2);
  await p.mouse.wheel(0, 400); await p.waitForTimeout(500);
  ok(await p.evaluate(() => scrollY) > 200, 'the mouse wheel over the car scrolls the page', 'scrollY ' + await p.evaluate(() => scrollY));
  await p.evaluate(() => window.scrollTo(0, 0)); await p.waitForTimeout(600);
}
const shotA = await p.locator('#view').screenshot();
await tap(p, '#zoom-in'); await p.waitForTimeout(900);
ok(Buffer.compare(shotA, await p.locator('#view').screenshot()) !== 0, 'the + button brings the car closer');
await p.context().close();

// ---- reduced motion: no fly-in, no count-up, no turntable; everything still works ----
p = await open(BASE + 'cat3/index.html', { reducedMotion: 'reduce' }, () => {
  window.__draws = 0;
  for (const C of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) if (C) for (const f of ['drawElements', 'drawArrays']) {
    const orig = C.prototype[f]; C.prototype[f] = function () { window.__draws++; return orig.apply(this, arguments); }; }
});
await p.waitForTimeout(2500);                               // the web font arriving redraws the pin numbers once; after that nothing moves
const d0 = await p.evaluate(() => window.__draws); await p.waitForTimeout(1200);
const d1 = await p.evaluate(() => window.__draws);
ok(d1 === d0 && d0 > 0 && await p.locator('#hero-stage canvas').count() === 1, 'reduced motion: the stage shows the car but does not turn', d0 + ' -> ' + d1 + ', canvases ' + await p.locator('#hero-stage canvas').count());
await tap(p, '.rent'); await p.waitForTimeout(3500);
ok(await p.locator('#model').textContent() === 'Škoda Octavia' && await p.locator('#items .item').count() === 6 && await p.locator('#items-in .item').count() === 1, 'reduced motion: a protocol opens, with its body and interior records');
await p.context().close();

// ---- photos: the picker is a label over a real file input; Claude's answer fills the form (Claude is mocked here) ----
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==', 'base64');
p = await open(BASE + 'cat3/index.html', {}, () => {
  const ask = () => Promise.reject({ code: 'invalid_request' });
  ask.limits = () => Promise.resolve({ maxPromptBytes: 262144, images: { maxCount: 4, maxInputBytes: 2e7, mediaTypes: ['image/jpeg', 'image/png'] } });
  const answer = prompt => /one damage/.test(prompt) ? { type: 'dent', severity: 'severe', size_cm: 7.5, note: 'Hluboká promáčklina', interior: 'floor' } : /rental agreement/.test(prompt)
    ? { make: 'Škoda', model: 'Fabia', plate: '1AB 2345', km: 15230, body: 'hatchback', company: 'Hertz', terms: 'javascript:alert(1)', 'help-phone': '+420 111 222 333', date: '2026-11-20', location: '<b>Brno</b>' }
    : [{ photo: 1, x: 0.4, y: 0.6, zone: 'door_front_left', row: 'lower', column: 'rear', type: 'scratch', severity: 'moderate', size_cm: 12, note: 'Škrábanec <i>x</i>' }, { photo: 2, zone: null, note: 'nelze určit stranu' },
       { photo: 3, zone: null, interior: 'seat_rear', type: 'burn', severity: 'minor', size_cm: 1, note: 'Propálená díra' }, { photo: 4, zone: null, interior: 'constructor', type: 'stain' }];
  ask.json = (prompt, opts) => new Promise(ok => setTimeout(() => ok(answer(prompt)), window.__slow || 0));   // __slow: how long Claude takes, to see the wait
  window.claude = { use: n => Promise.resolve(n === 'sample' ? ask : null) };
});
await tap(p, '#new-rental'); await p.waitForTimeout(700);
ok(await p.locator('#in-scan-btn').isVisible() && await p.locator('#in-dmg-btn').isVisible() && await p.locator('#in-form .cam-off').isHidden(), 'with Claude available the form offers to read the agreement and photos of damage');
ok(await p.evaluate(() => { const a = document.getElementById('in-scan-btn').getBoundingClientRect(), b = document.getElementById('in-dmg-btn').getBoundingClientRect(); return Math.abs(a.top - b.top) < 2 && a.height < 52 && b.height < 52; }), 'the two photo buttons share one row');
const [chooser] = await Promise.all([p.waitForEvent('filechooser', { timeout: 5000 }).catch(() => null), tap(p, '#in-scan-btn')]);
ok(!!chooser, 'a tap on "Fotky smlouvy" opens the system file picker');
if (chooser) await chooser.setFiles({ name: 'smlouva.png', mimeType: 'image/png', buffer: png }); else await p.locator('#in-file').setInputFiles({ name: 'smlouva.png', mimeType: 'image/png', buffer: png });
await p.waitForTimeout(600);
const got = await p.evaluate(() => ['body', 'make', 'plate', 'km', 'company', 'terms', 'help-phone', 'location'].map(k => document.getElementById('in-' + k).value).join('|') + '|' + document.getElementById('in-date').parentNode.querySelector('.show').textContent + '|' + document.querySelectorAll('.ctl.read').length);
ok(got === 'hatchback|Škoda|1AB 2345|15230|Hertz||+420 111 222 333|<b>Brno</b>|20. 11. 2026|9', 'the agreement fills the form as plain text, highlights what it read and drops the unsafe link', got);
await p.screenshot({ path: `${OUT}/edge_${engine}_${size}_scanned.png` });
await p.locator('#in-dmg-file').setInputFiles([1, 2].map(n => ({ name: 'skoda' + n + '.png', mimeType: 'image/png', buffer: png }))); await p.waitForTimeout(300);
ok(/Vybráno fotek škod: 2/.test(await p.locator('#in-dmg-note').textContent()), 'photos of damage picked in the form wait for the rental to be saved');
await p.locator('#in-id').fill('PV-2026-0600'); await tap(p, '#in-form button[type=submit]'); await p.waitForTimeout(4500);
ok(await p.locator('#items .item').count() === 1 && await p.locator('#items-in .item').count() === 1 && /Z fotek přibylo záznamů: 2/.test(await p.locator('#scan-note').textContent()),
  'after saving, the protocol opens with what the photos showed, as records to confirm', await p.locator('#scan-note').textContent());
ok(await p.locator('#photo-btn').isVisible() && await p.locator('#g-shots + .btn').count() === 1, 'the protocol offers to add photos');
ok(await p.locator('#shots .shot').count() === 2 && (await p.locator('#shots .cap').allInnerTexts()).join('|') === 'Přední dveře vlevo|Neurčeno' && await p.locator('#items .thumb').count() === 1 && await p.locator('#items-in .thumb').count() === 0,
  'the photos stay with the protocol: each says what it shows where Claude could tell, and the record made from one carries it', (await p.locator('#shots .cap').allInnerTexts()).join('|'));
await p.evaluate(() => { window.__slow = 1600; });
await p.locator('#photo-file').setInputFiles([1, 2, 3, 4].map(n => ({ name: n + '.png', mimeType: 'image/png', buffer: png }))); await p.waitForTimeout(500);
ok(await p.evaluate(() => { const n = document.getElementById('photo-note'); return n.classList.contains('loading') && /Rozpoznávám škody z 4 fotek/.test(n.textContent) && /Zrušit/.test(n.textContent)
  && document.getElementById('photo-btn').classList.contains('busy') && document.getElementById('photo-file').disabled && document.getElementById('stage').classList.contains('scanning'); }),
  'while photos are read the page shows it: what is being done, a way out, a busy button, a light over the car');
await p.screenshot({ path: `${OUT}/edge_${engine}_${size}_loading.png` });
await p.waitForTimeout(1900); await p.evaluate(() => { window.__slow = 0; });
ok(await p.evaluate(() => !document.querySelector('.loading, .busy, .scanning') && !document.getElementById('photo-file').disabled), 'and gives the page back when the answer is in');
ok(await p.locator('#shots .shot').count() === 6 && await p.locator('#n-shots').textContent() === '6', 'every photo added is kept, whatever Claude made of it');
const led = (await p.locator('#items').innerText()).replace(/\s+/g, ' ');
ok(/návrh z fotky: Škrábanec, střední/.test(led) && /čeká na potvrzení/.test(led) && /Škrábanec <i>x<\/i>/.test(led) && /Bez určeného místa zůstalo fotek: 2/.test(await p.locator('#photo-note').textContent()), 'a photo becomes a marker with a proposal; those without a place are reported', led.slice(0, 80));
const ledIn = (await p.locator('#items-in').innerText()).replace(/\s+/g, ' ');
ok(/Poškození interiéru Zadní sedadla návrh z fotky: Propálení, drobné čeká na potvrzení/.test(ledIn) && await p.locator('#items-in .item').count() === 2, 'a photo of the interior becomes an interior record to confirm; a place that is not on the list is not', ledIn.slice(0, 90));
await tap(p, '.rowact .link >> nth=0'); await p.waitForTimeout(500);
ok(await p.locator('#f-type').inputValue() === 'scratch' && await p.locator('input[name=f-sev]:checked').inputValue() === 'moderate' && await p.locator('#f-size').inputValue() === '12' && await p.locator('input[name=f-status]:checked').count() === 0,
  'the editor is prefilled from the photo, except whether the damage is new');
await p.locator('#f-photo').setInputFiles({ name: 'detail.png', mimeType: 'image/png', buffer: png }); await p.waitForTimeout(700);
ok(await p.locator('#f-type').inputValue() === 'dent' && await p.locator('input[name=f-sev]:checked').inputValue() === 'severe' && await p.locator('#f-size').inputValue() === '7.5' && await p.locator('#f-note').inputValue() === 'Škrábanec <i>x</i>'
  && await p.locator('input[name=f-status]:checked').count() === 0 && /Z fotky načteno: druh, závažnost, velikost\./.test(await p.locator('#f-photo-note').textContent()),
  'a photo added while filling in a record proposes kind, severity and size, keeps the note already there and still leaves "when" to the person', await p.locator('#f-photo-note').textContent());
await p.locator('#f-type').selectOption('scratch'); await p.evaluate(() => { window.__slow = 60000; });
await p.locator('#f-photo').setInputFiles({ name: 'detail.png', mimeType: 'image/png', buffer: png }); await p.waitForTimeout(500);
ok(/Rozpoznávám poškození z 1 fotky/.test(await p.locator('#f-photo-note').textContent()) && await p.locator('#f-photo-note .link').isVisible(), 'a long wait in the editor can be given up');
await tap(p, '#f-photo-note .link'); await p.waitForTimeout(300);
ok(await p.locator('#f-photo-note').textContent() === 'Čtení fotek zrušeno.' && await p.locator('#f-type').inputValue() === 'scratch' && await p.evaluate(() => !document.querySelector('.loading, .busy') && !document.getElementById('f-photo').disabled),
  '"Zrušit" stops the wait at once and leaves the record as the person had it');
await tap(p, '#f-status label >> nth=0'); await tap(p, '#add-form button[type=submit]'); await p.waitForTimeout(600);
ok(await p.locator('#shots .shot').count() === 8 && await p.evaluate(() => document.querySelector('#items .thumb img').src === [...document.querySelectorAll('#shots img')].pop().src),
  'a photo added in the editor is kept and, once the record is saved, belongs to it');

// ---- going through the photos: what one shows, what else is on it, and back from a record to its photo ----
const wrapH = () => p.evaluate(() => Math.round(document.querySelector('.stage-wrap').getBoundingClientRect().height)), h0 = await wrapH();
await tap(p, '#shots .shot >> nth=2'); await p.waitForTimeout(600);
ok(await p.evaluate(() => document.getElementById('shot').open) && await p.locator('#shot-title').textContent() === 'Fotka 3 z 8' && await p.locator('#shot-place').textContent() === 'Přední dveře vlevo' && await markAt(p) === '40/60',
  'a photo opens large: which one it is, what it shows and the mark of the damage Claude found on it', await markAt(p));
ok(await p.locator('#shot-car #stage').count() === 1 && await p.locator('.stage-wrap > #stage').count() === 0 && await p.locator('input[name=shot-kind]:checked').inputValue() === 'body' && await p.locator('#shot-list').evaluate(e => !e.open) && await wrapH() === h0,
  'the car has come into the viewer to be tapped; the list of parts stays folded, and the page behind keeps the car\'s place', h0 + ' -> ' + await wrapH());
await tap(p, '#shot-next'); await p.waitForTimeout(400);
ok(await p.locator('#shot-title').textContent() === 'Fotka 4 z 8' && /Ťukněte na vůz/.test(await p.locator('#shot-place').textContent()) && /nelze určit stranu/.test(await p.locator('#shot-note').textContent()) && await p.locator('#shot-add').isDisabled(),
  'the next photo: Claude could not tell what it shows and says why', await p.locator('#shot-note').textContent());
ok(await p.locator('#shot-save').isHidden(), 'with no place picked on the photo, nothing floats over it');
await onPhoto(p, 0.3, 0.4);
ok(await p.locator('#shot-drop').isVisible() && await p.locator('#shot-add').isEnabled(), 'a tap on the photo stands the pointer there and offers to mark the spot');
// the same button floats at the top of the viewer, beside "Zavřít", wherever the viewer is scrolled
const afloat = () => p.evaluate(() => { const v = document.getElementById('shot'), b = document.getElementById('shot-save').getBoundingClientRect(), c = document.getElementById('shot-close').getBoundingClientRect(), r = v.getBoundingClientRect();
  return { top: Math.round(b.top - r.top), inView: b.top >= r.top && b.bottom <= r.bottom && b.left >= r.left && b.right <= r.right, high: Math.round(b.height), clear: b.right <= c.left - 4 || b.bottom <= c.top || b.top >= c.bottom, onTop: document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2).id }; });
await p.evaluate(() => { document.getElementById('shot').scrollTop = 0; }); await p.waitForTimeout(300);
const up = await afloat(), level = await p.evaluate(() => Math.round(document.getElementById('shot-close').getBoundingClientRect().top - document.getElementById('shot').getBoundingClientRect().top));
await p.evaluate(() => { const v = document.getElementById('shot'); v.scrollTop = v.scrollHeight; }); await p.waitForTimeout(300);
const down = await afloat();
ok(await p.locator('#shot-save').textContent() === 'Přidat značku' && up.inView && up.clear && up.top === level && up.high >= 40 && up.onTop === 'shot-save' && down.inView && down.top === up.top && down.onTop === 'shot-save',
  'and the button to keep it appears at the top too, in the row of "Zavřít", and stays there however far the viewer is scrolled', JSON.stringify([up, down, level]));
await tap(p, '#shot-save'); await p.waitForTimeout(300);
ok(await p.evaluate(() => document.getElementById('shot-car').classList.contains('bad')) && /Nejdřív ukažte na voze, co je na fotce/.test(await p.locator('#shot-probe').textContent()),
  'a mark needs to know what the photo shows: the car is ringed and the line says so');
await tap(p, '#shot-kind label >> nth=1'); await p.waitForTimeout(300);
ok(await p.locator('#shot-in').isVisible() && await p.locator('#shot-car').isHidden() && await p.locator('.stage-wrap > #stage').count() === 1 && /Vyberte místo v interiéru/.test(await p.locator('#shot-place').textContent()),
  'for a photo taken inside the car the picker is a short list of places, and the car goes back to the page');
await p.locator('#shot-in').selectOption('floor'); await p.waitForTimeout(300);
const inBefore = await p.locator('#items-in .item').count();
await tap(p, '#shot-add'); await p.waitForTimeout(500);
ok(await markAt(p) === '30/40' && await p.locator('#shot-drop').isHidden() && await p.locator('#shot-save').isHidden() && await p.locator('#items-in .item').count() === inBefore + 1 && /Podlaha a koberce/.test(await p.locator('#shot-items').innerText()),
  'said to show the floor, the photo takes the mark and the protocol gets an interior record to fill in', await markAt(p));
await tap(p, '#shot-items .rowact .link >> nth=1'); await onPhoto(p, 0.7, 0.2);
ok(/^Umístit značku [A-Z]$/.test(await p.locator('#shot-add').textContent()), 'a mark can be moved: pick it, pick the new place', await p.locator('#shot-add').textContent());
await tap(p, '#shot-add'); await p.waitForTimeout(500);
ok(await markAt(p) === '70/20*', 'and the button puts it there', await markAt(p));
await p.screenshot({ path: `${OUT}/edge_${engine}_${size}_photo.png` });
await tap(p, '#shot-close'); await p.waitForTimeout(300);
ok(await p.evaluate(() => !document.getElementById('shot').open) && (await p.locator('#shots .cap').allInnerTexts())[3] === 'Podlaha a koberce' && await p.locator('#items-in .thumb').count() === 2, 'closed: the photo now says what it shows, and its record carries its thumbnail');
await tap(p, '#items-in .thumb >> nth=1'); await p.waitForTimeout(500);
ok(await p.locator('#shot-title').textContent() === 'Fotka 4 z 8' && await markAt(p) === '70/20*', 'the record calls its photo back, with its own mark lit', await markAt(p));
await tap(p, '#shot-rm .link'); await p.waitForTimeout(200);
ok((await p.locator('#shot-rm .link:visible').allInnerTexts()).join('|') === 'Opravdu odebrat|Ponechat', 'removing a photo asks once');
await tap(p, '#shot-rm .link:visible >> nth=0'); await p.waitForTimeout(500);
ok(await p.evaluate(() => !document.getElementById('shot').open) && await p.locator('#shots .shot').count() === 7 && await p.locator('#items-in .item').count() === inBefore + 1 && await p.locator('#items-in .thumb').count() === 1,
  'removed: the photo is gone, its record stays, without a thumbnail');
ok(await overflow(p) === 0, 'and the page still does not scroll sideways');
await p.context().close();

// ---- photos where the page has its store and may keep files (both mocked): the picture is an asset, its row sits beside the records; no Claude here ----
p = await open(BASE + 'cat3/index.html#p-PV-2026-0412', {}, () => {
  const cols = {}, col = n => cols[n] = cols[n] || { docs: new Map(), subs: new Set() };
  const plain = v => v && typeof v === 'object' && !Array.isArray(v), merge = (a, b) => { const o = { ...a }; for (const k in b) o[k] = plain(b[k]) && plain(a[k]) ? merge(a[k], b[k]) : b[k]; return o; };   // nested objects merge, as in the real store
  let seq = 0;
  const fire = c => setTimeout(() => c.subs.forEach(f => f({ docs: [...c.docs].map(([id, d]) => ({ id, data: () => JSON.parse(JSON.stringify(d)) })) })), 5);
  const collection = name => {
    const c = col(name), q = {
      orderBy: () => q,
      onSnapshot(next) {
        if (name === 'rentals' && !c.seeded) { c.seeded = true; JSON.parse(document.getElementById('report-data').textContent).rentals.forEach(r => c.docs.set(r.report.id, r)); }
        c.subs.add(next); fire(c); return () => c.subs.delete(next);
      },
      doc(id = 'doc' + (++seq)) {
        return { id, set: d => { c.docs.set(id, d); fire(c); return Promise.resolve(); }, delete: () => { c.docs.delete(id); fire(c); return Promise.resolve(); },
          update: d => { if (!c.docs.has(id)) return Promise.reject({ code: 'invalid_argument' }); c.docs.set(id, merge(c.docs.get(id), d)); fire(c); return Promise.resolve(); } };
      },
      add(d) { const r = q.doc(); return r.set(d).then(() => r); },
    };
    return q;
  };
  window.__db = cols; window.__assets = [];
  const assets = {
    upload: (blob, o) => { const id = String(window.__assets.length + 1).padStart(32, '0'); window.__assets.push({ id, type: o && o.type }); return Promise.resolve({ id, url: '/_blob/' + id, sizeBytes: blob.size, contentType: o && o.type }); },
    delete: id => { window.__assets = window.__assets.filter(a => a.id !== id); return Promise.resolve({ deleted: true }); } };
  window.claude = { use: n => Promise.resolve(n === 'db' ? { collection } : n === 'assets' ? assets : null) };
}, ctx => ctx.route('**/_blob/**', r => r.fulfill({ contentType: 'image/png', body: png })));
await p.waitForTimeout(800);
ok(await p.locator('#model').textContent() === 'Škoda Octavia' && await p.locator('#photo-btn').isVisible() && /Rozpoznávání škod tu není dostupné/.test(await p.locator('.ledger').innerText()) && await p.locator('#shots-note').textContent() === '',
  'without Claude the protocol still takes photos, and says they are marked by hand');
await tap(p, '#st-seg label >> nth=1'); await p.waitForTimeout(400);
const home = await p.evaluate(() => { const r = window.__db.rentals.docs.get('PV-2026-0412').report, n = new Date(); return [r.returned === n.getFullYear() + '-' + ('0' + (n.getMonth() + 1)).slice(-2) + '-' + ('0' + n.getDate()).slice(-2), r.id, r.location].join(' | '); });
ok(home === 'true | PV-2026-0412 | Praha, letiště' && await p.locator('#st-date-field').isVisible() && await p.locator('#model').textContent() === 'Škoda Octavia',
  'marking the car as returned writes today into the rental\'s row, keeps the rest of the row and leaves the open protocol as it is', home);
await tap(p, '#st-date-field .x'); await p.waitForTimeout(400);
ok(await p.evaluate(() => window.__db.rentals.docs.get('PV-2026-0412').report.returned) === null && await p.locator('input[name=st]:checked').inputValue() === 'out' && await p.locator('#st-date-field').isHidden(),
  'clearing the day of return puts the car back on rental');
await setDate(p, 'st-due', plus(2)); await p.waitForTimeout(400);
ok(await p.evaluate(() => window.__db.rentals.docs.get('PV-2026-0412').report.due) === plus(2) && await p.locator('#st-left').textContent() === 'zbývají 2 dny',
  'the day the car is due back is written into the rental\'s row, and the header counts the days left', await p.locator('#st-left').textContent());
await setDate(p, 'st-due', plus(-1)); await p.waitForTimeout(400);
ok(await p.locator('#st-left').textContent() === '1 den po termínu', 'a day past the agreed return, the header says the car is overdue', await p.locator('#st-left').textContent());
await p.locator('#photo-file').setInputFiles([1, 2].map(n => ({ name: n + '.png', mimeType: 'image/png', buffer: png }))); await p.waitForTimeout(900);
const kept = await p.evaluate(() => ({ assets: window.__assets.map(a => a.type).join(), rows: [...window.__db.photos.docs.values()].map(d => d.rental + ' ' + d.asset.length + ' ' + !!d.created).join('|'),
  src: [...document.querySelectorAll('#shots img')].map(i => i.getAttribute('src').slice(0, 7)).join(), note: document.getElementById('photo-note').textContent }));
ok(kept.assets === 'image/png,image/png' && kept.rows === 'PV-2026-0412 32 true|PV-2026-0412 32 true' && kept.src === '/_blob/,/_blob/' && /Fotek přidáno: 2/.test(kept.note),
  'each photo is stored as an asset with a row of its own under this rental, and shown from there', JSON.stringify(kept));
await tap(p, '#shots .shot'); await p.waitForTimeout(600);
await tap(p, '#shot-list summary'); await p.locator('#shot-what').selectOption('hood'); await p.waitForTimeout(1200);
await onPhoto(p, 0.5, 0.5); await tap(p, '#shot-add'); await p.waitForTimeout(600);
const row = await p.evaluate(() => { const d = [...window.__db.damages.docs.values()].pop(), ph = [...window.__db.photos.docs]; return [d.rental, d.pin, d.spot.map(v => v.toFixed(1)).join('/'), d.photo === ph[0][0], ph[0][1].zone, d.type || '-'].join(' '); });
ok(row === 'PV-2026-0412 hood.middle.center 0.5/0.5 true hood -' && await markAt(p) === '50/50' && await p.locator('#items .thumb').count() === 1,
  'what the photo shows is kept on its row; a mark on it is a record of the rental that points at the photo and at the place on it', row);
for (const [fx, fy] of [[0.5, 0.62], [0.45, 0.6], [0.55, 0.6]]) await onCar(p, fx, fy);      // the car has turned to the hood: a tap in the middle lands on the car
await onPhoto(p, 0.3, 0.3); await tap(p, '#shot-add'); await p.waitForTimeout(600);
const exact = await p.evaluate(() => { const d = [...window.__db.damages.docs.values()].pop(), ph = [...window.__db.photos.docs][0][1]; return [Array.isArray(d.at) && d.at.length, d.pin.split('.')[0] === ph.zone, document.getElementById('shot-place').textContent === document.querySelector('#shots .cap').textContent].join(' '); });
ok(exact === '6 true true', 'a tap on the car says what the photo shows, and the next mark made from the photo lands on that very spot of the car', exact);
await tap(p, '#shot-rm .link'); await tap(p, '#shot-rm .link:visible >> nth=0'); await p.waitForTimeout(600);
const gone = await p.evaluate(() => { const d = [...window.__db.damages.docs.values()].pop(); return [window.__assets.length, window.__db.photos.docs.size, d.photo, d.spot, d.pin].map(String).join(' '); });
ok(/^1 1 null null \w+\.\w+\.\w+$/.test(gone) && await p.locator('#items .thumb').count() === 0 && await p.locator('.stage-wrap > #stage').count() === 1, 'removing a photo removes its file and its row; the record stays and no longer points at it', gone);
await p.context().close();

// ---- another language: the same page built with --lang en. No Czech word is left, no key shows raw, and no label wraps or spills, on a phone down to 320 px ----
p = await open(BASE + 'en/index.html', phone ? { viewport: { width: 320, height: 640 } } : {});
const foreign = () => p.evaluate(() => {
  const czech = /[áčďéěíňóřšťúůýž„]/i, key = /^[a-z]+([_.][a-z]+)+$/, bad = [], shown = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && !e.closest('[hidden]'); };
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n; (n = walk.nextNode());) {
    const s = n.nodeValue.trim(), box = n.parentNode;
    if (!s || box.closest('script, style, code')) continue;
    if (czech.test(s)) bad.push('Czech: ' + s.slice(0, 40)); else if (key.test(s)) bad.push('raw key: ' + s);
  }
  document.querySelectorAll('[aria-label], [placeholder], [alt]').forEach(e => ['aria-label', 'placeholder', 'alt'].forEach(a => { const v = e.getAttribute(a); if (v && (czech.test(v) || key.test(v))) bad.push(a + ': ' + v.slice(0, 40)); }));
  document.querySelectorAll('.btn, .link, .seg span').forEach(e => { if (shown(e) && (e.scrollWidth > e.clientWidth + 1 || e.getBoundingClientRect().height > 52)) bad.push('does not fit: ' + e.textContent.trim()); });
  if (document.documentElement.scrollWidth > innerWidth) bad.push('the page scrolls sideways');
  return bad.join(' | ');
});
ok(await p.evaluate(() => document.documentElement.lang) === 'en' && await p.locator('#overview h1').textContent() === 'Rental overview' && /no rental in the catalog yet/.test(await p.locator('#cat-note').textContent()) && await p.title() === 'Rental catalog',
  'built in English, the page says so and speaks English from its title down');
ok(await foreign() === '', 'English overview: nothing Czech, every label fits', await foreign());
await tap(p, '#new-rental'); await p.waitForTimeout(700);
await tap(p, '#in-form button[type=submit]');
ok(await p.locator('#in-err').textContent() === 'Enter the make of the car.' && await p.evaluate(() => location.hash) === '#new-rental' && /^[A-Z][a-z]{2} \d{1,2}, \d{4}$/.test(await p.locator('#in-date').evaluate(e => e.parentNode.querySelector('.show').textContent)),
  'the form asks in English and writes the date the English way', await p.locator('#in-date').evaluate(e => e.parentNode.querySelector('.show').textContent));
ok(await foreign() === '', 'English form: nothing Czech, every label fits', await foreign());
await p.screenshot({ path: `${OUT}/edge_${engine}_${size}_en_form.png` });
await p.locator('#in-make').fill('Ford'); await p.locator('#in-model').fill('Focus'); await p.locator('#in-company').fill('Hertz'); await p.locator('#in-km').fill('15230');
await setDate(p, 'in-due', plus(1));
await tap(p, '#in-form button[type=submit]'); await p.waitForTimeout(4500);
ok(await p.locator('#st-left').textContent() === '1 day left', 'one day left reads as one day in English', await p.locator('#st-left').textContent());
ok(await p.locator('#model').textContent() === 'Ford Focus' && /report/i.test(await p.locator('#facts').innerText()) && /15,230 km/.test(await p.locator('#facts').innerText()), 'the protocol opens in English, numbers written the English way', (await p.locator('#facts').innerText()).replace(/\s+/g, ' '));
await tap(p, '#add-cabin'); await p.waitForTimeout(500);
await tap(p, '#add-form button[type=submit]');
ok(await p.locator('#f-err').textContent() === 'Pick the place in the interior.', 'the editor asks in English');
ok(await foreign() === '', 'English protocol with the editor open: nothing Czech, every label fits', await foreign());
await p.locator('#f-in').selectOption('seat_driver'); await p.locator('#f-type').selectOption('stain'); await tap(p, '#f-sev label >> nth=0'); await tap(p, '#f-status label >> nth=1');
await tap(p, '#add-form button[type=submit]'); await p.waitForTimeout(600);
const enRow = (await p.locator('#items-in li').first().innerText()).replace(/\s+/g, ' ');
ok(/Stain or dirt/.test(enRow) && /Driver's seat/.test(enRow) && /minor/.test(enRow) && /at pick-up/.test(enRow) && /^1 record/.test((await p.locator('#tally').innerText()).replace(/\s+/g, ' ')), 'a record reads in English, and one record is "1 record"', enRow.slice(0, 80));
await p.locator('#photo-file').setInputFiles({ name: 'a.png', mimeType: 'image/png', buffer: png }); await p.waitForTimeout(900);
await tap(p, '#shots .shot'); await p.waitForTimeout(600);
await tap(p, '#shot-list summary'); await p.locator('#shot-what').selectOption('door_front_left'); await onPhoto(p, 0.5, 0.5); await tap(p, '#shot-add'); await p.waitForTimeout(500);
ok(await p.locator('#shot-title').textContent() === 'Photo 1 of 1' && /Front door \(left\), middle centre/.test(await p.locator('#shot-items').innerText()), 'the photo viewer and a place on the car read in English', (await p.locator('#shot-items').innerText()).replace(/\s+/g, ' ').slice(0, 80));
ok(await foreign() === '', 'English photo viewer: nothing Czech, every label fits', await foreign());
await p.screenshot({ path: `${OUT}/edge_${engine}_${size}_en_photo.png` });
await tap(p, '#shot-close'); await p.waitForTimeout(300);
await p.evaluate(() => window.scrollTo(0, 0)); await p.waitForTimeout(300);
await p.screenshot({ path: `${OUT}/edge_${engine}_${size}_en_protocol.png` });
await p.context().close();

// ---- a single report page (not the catalog) uses the same sheet ----
p = await open(BASE + 'sedan.html');
ok(await p.locator('#model').textContent() === 'Škoda Octavia' && await p.locator('#overview').isHidden() && await p.locator('#back').isHidden() && await p.locator('#items .item').count() === 6 && await p.locator('#items-in .item').count() === 1 && await overflow(p) === 0, 'the single report page shows its sheet and nothing of the catalog');
await p.screenshot({ path: `${OUT}/edge_${engine}_${size}_single.png` });
await p.context().close();

ok(!errs.length, 'no script errors', errs.join(' | '));
console.log(failed ? '== edge ' + engine + ' ' + size + ': ' + failed + ' FAILED' : '== edge ' + engine + ' ' + size + ': all passed');
await b.close();
process.exit(failed ? 1 : 0);
