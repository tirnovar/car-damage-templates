// Browser check of the report page. Needs Playwright with Chromium and WebKit, and the pages served locally:
//   python3 skill/car-damage/scripts/build_report.py --catalog skill/car-damage/examples/*.json -o site/cat3/index.html --standalone
//   python3 skill/car-damage/scripts/build_report.py --catalog -o site/empty/index.html --standalone
//   python3 skill/car-damage/scripts/build_report.py skill/car-damage/examples/sedan.json -o site/sedan.html --standalone
//   (cd site && python3 -m http.server 48713 --bind 127.0.0.1)
// PLAYWRIGHT = path to playwright's index.js, BASE = where the pages are served, OUT = where screenshots go.
// End to end check of the catalog page in one engine + device profile:  node e2e.mjs <profile> [outdir]
import fs from 'node:fs';
const pw = (await import(process.env.PLAYWRIGHT || '/opt/homebrew/lib/node_modules/playwright/index.js')).default;
const PHOTO = { name: 'bok.png', mimeType: 'image/png', buffer: fs.readFileSync(new globalThis.URL('../../screenshots/sedan_left.png', import.meta.url)) };   // any picture of a car will do
const SITE = process.env.BASE || 'http://127.0.0.1:48713/', OUT = process.env.OUT || '.';
const PROFILES = {
  'cr-desktop': ['chromium', { viewport: { width: 1440, height: 900 } }, 'light'],
  'cr-phone': ['chromium', { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true }, 'dark'],
  'cr-phone-small': ['chromium', { viewport: { width: 320, height: 640 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true }, 'light'],
  'cr-phone-land': ['chromium', { viewport: { width: 844, height: 390 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true }, 'light'],
  'cr-tablet': ['chromium', { viewport: { width: 820, height: 1180 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true }, 'light'],
  'wk-iphone': ['webkit', pw.devices['iPhone 15 Pro'], 'dark'],
  'wk-iphone-land': ['webkit', pw.devices['iPhone 15 Pro landscape'], 'light'],
  'wk-ipad': ['webkit', pw.devices['iPad Pro 11'], 'light'],
  'wk-ipad-land': ['webkit', pw.devices['iPad Pro 11 landscape'], 'dark'],
  'wk-desktop': ['webkit', { viewport: { width: 1280, height: 800 } }, 'light'],
};
const [profile, out = OUT] = process.argv.slice(2);
const [engine, device, scheme] = PROFILES[profile];
const URL = SITE + 'cat3/index.html';
const touch = !!device.hasTouch;
const plus = n => { const d = new Date(); d.setDate(d.getDate() + n); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };   // a day n days from today
let failed = 0;
const ok = (cond, what, detail = '') => { if (!cond) failed++; console.log((cond ? '  ok   ' : '  FAIL ') + what + (detail !== '' ? '  [' + detail + ']' : '')); };

const b = await pw[engine].launch();
const ctx = await b.newContext({ ...device, colorScheme: scheme });
await ctx.addInitScript(() => {            // count what the 3D stage draws, to prove it rests when nothing changes
  window.__draws = 0;
  for (const C of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) if (C) for (const f of ['drawElements', 'drawArrays']) {
    const orig = C.prototype[f]; C.prototype[f] = function () { window.__draws++; return orig.apply(this, arguments); };
  }
});
const p = await ctx.newPage();
const errs = []; p.on('pageerror', e => errs.push(String(e))); p.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });
const shot = name => p.screenshot({ path: `${out}/e2e_${profile}_${name}.png` });
const tap = sel => touch ? p.locator(sel).first().tap() : p.locator(sel).first().click();
const draws = async ms => { const a = await p.evaluate(() => window.__draws); await p.waitForTimeout(ms); return (await p.evaluate(() => window.__draws)) - a; };

// geometry of everything a person operates: no control leaves its cell, no two cells overlap, nothing is too small for a finger
const audit = async (label) => {
  const r = await p.evaluate((touch) => {
    const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && !e.closest('[hidden]') && getComputedStyle(e).visibility !== 'hidden'; };
    const name = e => e.id ? '#' + e.id : '.' + String(e.className).split(' ')[0];
    const fields = [...document.querySelectorAll('.field')].filter(vis), bad = [], small = [], zoom = [];
    fields.forEach(f => {
      const c = f.querySelector('.ctl'), fr = f.getBoundingClientRect(), cr = c.getBoundingClientRect(), n = name(c.querySelector('select, input, textarea'));
      if (cr.right > fr.right + 0.5 || cr.left < fr.left - 0.5) bad.push(n + ' leaves its cell by ' + Math.round(Math.max(cr.right - fr.right, fr.left - cr.left)));
      if (!c.classList.contains('area') && (cr.height < 38 || cr.height > 50)) bad.push(n + ' is ' + Math.round(cr.height) + ' high');
    });
    for (let i = 0; i < fields.length; i++) for (let j = i + 1; j < fields.length; j++) {
      const a = fields[i].getBoundingClientRect(), b = fields[j].getBoundingClientRect();
      const w = Math.min(a.right, b.right) - Math.max(a.left, b.left), h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (w > 0.5 && h > 0.5) bad.push('cells overlap: ' + name(fields[i].querySelector('select, input, textarea')) + ' and ' + name(fields[j].querySelector('select, input, textarea')));
    }
    document.querySelectorAll('button, a, label.btn, .seg label, .ctl').forEach(e => {
      if (!vis(e) || e.classList.contains('mon') || e.classList.contains('area')) return;
      const r = e.getBoundingClientRect();
      if (touch && r.height < 43.5) small.push(name(e) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
    });
    document.querySelectorAll('select, input:not([type=radio]):not([type=file]):not([type=color]), textarea').forEach(e => { if (vis(e) && parseFloat(getComputedStyle(e).fontSize) < 16) zoom.push(name(e)); });
    // buttons: a label never wraps or spills out of its pill, and two that stand together share one row
    const rows = [], groups = new Map();
    document.querySelectorAll('.btn, .link, .seg span').forEach(e => {
      if (!vis(e)) return;
      const r = e.getBoundingClientRect(), g = e.closest('.seg') || e.parentNode;
      if (e.scrollWidth > e.clientWidth + 1) rows.push(name(e) + ' "' + e.textContent.trim() + '" spills by ' + (e.scrollWidth - e.clientWidth));
      if (r.height > 52) rows.push(name(e) + ' "' + e.textContent.trim() + '" wraps');
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g).push(r);
    });
    groups.forEach((rs, g) => { if ((rs.length === 2 || g.matches('.pair, .seg, .zoom')) && rs.some(r => Math.abs(r.top - rs[0].top) > 2)) rows.push(rs.length + ' buttons of ' + name(g) + ' are not on one row'); });
    const wide = [...document.querySelectorAll('.view:not([hidden]) *')].filter(e => vis(e) && !e.closest('.views') && !e.closest('.ctl') && !e.closest('.gantt') && e.getBoundingClientRect().right > innerWidth + 0.5).slice(0, 3).map(name);
    return { overflow: document.documentElement.scrollWidth - innerWidth, bad, small: [...new Set(small)], zoom, wide, rows, fields: fields.length };
  }, touch);
  ok(r.overflow === 0 && !r.wide.length, label + ': page does not scroll sideways', r.overflow + ' ' + r.wide.join(' '));
  ok(!r.bad.length, label + ': every control stays in its cell, no cells overlap (' + r.fields + ' cells)', r.bad.join('; '));
  ok(!r.small.length, label + ': targets fit a finger', r.small.join('; '));
  ok(!r.zoom.length, label + ': fields are 16px so iOS does not zoom', r.zoom.join(' '));
  ok(!r.rows.length, label + ': button labels stay on one line and paired buttons on one row', r.rows.join('; '));
};
// the same audit with native date and colour controls forced to a size they should not have, as iOS does on its own
const hostile = async (label) => {
  const style = await p.addStyleTag({ content: 'input[type="date"], input[type="color"] { min-width: 480px !important; width: 480px !important; min-height: 96px !important; height: 96px !important; }' });
  await audit(label + ' with oversized native date and colour controls');
  await style.evaluate(e => e.remove());
};
const kpi = () => p.evaluate(() => ['k-rent', 'k-new', 'k-old', 'k-open'].map(i => document.getElementById(i).textContent).join('/'));
const rowsN = () => p.locator('.rent').count();
const setDate = (id, v) => p.evaluate(([id, v]) => { const i = document.getElementById(id); i.value = v; i.dispatchEvent(new Event('input', { bubbles: true })); i.dispatchEvent(new Event('change', { bubbles: true })); }, [id, v]);

console.log('== ' + profile + ' (' + engine + ', ' + scheme + ')');
await p.goto(URL); await p.waitForTimeout(3800);

// ---- overview ----
ok(await kpi() === '7/25/15/0' && await rowsN() === 7, 'overview shows the year: 7 rentals', await kpi());
ok(await p.locator('#hero-stage #sheet canvas').count() === 1, 'the newest rental turns on the stage');
// the rentals in time (the strip of 2026: today is on it only during that year, like every date these checks expect)
const strip = await p.evaluate(() => { const g = document.getElementById('gantt'), now = document.querySelector('.g-now'); return { items: document.querySelectorAll('.g-item').length, months: document.querySelectorAll('.mon').length,
  now: !!now, seen: !now || (now.getBoundingClientRect().left > g.getBoundingClientRect().left && now.getBoundingClientRect().left < g.getBoundingClientRect().right), scrolls: g.scrollWidth > g.clientWidth,
  out: [...document.querySelectorAll('.g-item')].filter(i => i.querySelector('.g-out')).map(i => i.textContent).join('|'), done: document.querySelectorAll('.g-item .g-done').length, rows: new Set([...document.querySelectorAll('.g-item')].map(i => i.style.top)).size, figure: (document.querySelector('.g-item .lab .n') || {}).textContent }; });
ok(strip.items === 3 && strip.months >= 12 && strip.now && strip.seen && strip.scrolls && strip.done === 2 && await p.locator('#g-all').textContent() === 'Zobrazit všech 7 půjček' && await p.locator('#g-all').getAttribute('aria-expanded') === 'false',
  'the rentals lie on a strip of months that scrolls in its own box and opens on today; it shows the newest three until asked for all', JSON.stringify(strip));
ok(/^Škoda Octavia\s*(zbýv|vrátit dnes|\d+ \S+ po termínu)/.test(strip.out) && /^(zbýv|vrátit dnes|\d+ \S+ po termínu)/.test(strip.figure || ''), 'the car still out says on the strip how long it is still ours, or how far past its day it is', strip.out);
ok(strip.rows === 1 && await p.locator('#f-next').count() === 0, 'rentals that follow one another share one row; with one car out the card has nothing to step through', 'rows ' + strip.rows);
// the timeline as an instrument: the card has the answer, the strip its place in time, the map the whole stretch
const card = async () => (await p.locator('#g-focus').innerText()).replace(/\s+/g, ' ');
ok(/^Škoda Octavia/.test(await card()) && /^\d+$/.test(await p.locator('#f-n').textContent()) && /(zbýv|vrátit dnes|po termínu)/.test(await card()) && /Škoda Octavia/.test(await p.locator('.g-item[aria-pressed=true]').textContent()) && await p.locator('.g-item[tabindex="0"]').count() === 1,
  'the card shows, unasked, the rental most in need of a look: the car still out, its days as a figure', (await card()).slice(0, 70));
ok(await p.locator('#g-map').isVisible() && await p.locator('#g-map i').count() === 3 && await p.locator('#g-today').isVisible() && await p.locator('#g-win').evaluate(w => parseFloat(w.style.width) < 100 && parseFloat(w.style.left) > 0),
  'under the strip, a map of the whole year frames the part in view');
await tap('#g-all'); await p.waitForTimeout(600);
ok(await p.locator('.g-item').count() === 7 && await p.locator('.g-item .g-done').count() === 6 && await p.locator('#g-map i').count() === 7 && await p.locator('#g-all').getAttribute('aria-expanded') === 'true' && await p.locator('#g-all').textContent() === 'Jen 3 nejnovější'
  && /^Škoda Octavia/.test(await p.locator('.g-item >> nth=0').textContent()) && /^Volkswagen Golf/.test(await p.locator('.g-item >> nth=1').textContent()) && /^Fiat Ducato/.test(await p.locator('.g-item >> nth=6').textContent()),
  'opened, the strip shows every rental: the car still out first, then from the newest to the oldest');
await tap('.g-item >> nth=6'); await p.waitForTimeout(700);
ok(/^Fiat Ducato/.test(await card()) && /3 dny trvala půjčka/.test(await card()) && /17\. 3\. 2026/.test(await card()) && await p.locator('.g-item >> nth=6').getAttribute('aria-pressed') === 'true' && await p.locator('#overview').isVisible(),
  'a tap on a bar puts that rental on the card, and stays on the overview', (await card()).slice(0, 80));
if (!touch) {
  await p.keyboard.press('ArrowRight'); await p.waitForTimeout(500);
  ok(/^Volkswagen Transporter/.test(await card()) && await p.evaluate(() => document.activeElement.classList.contains('g-item') && document.activeElement.getAttribute('aria-pressed') === 'true'), 'the arrow keys walk the rentals in time, the card following', (await card()).slice(0, 40));
  await p.keyboard.press('ArrowLeft'); await p.waitForTimeout(400);
}
await audit('timeline'); await shot('timeline');
await tap('#g-today'); await p.waitForTimeout(1100);
ok(await p.evaluate(() => { const g = document.getElementById('gantt').getBoundingClientRect(), n = document.querySelector('.g-now').getBoundingClientRect(); return n.left > g.left && n.left < g.right; }), '"Dnes" brings the strip back to today');
await tap('#f-open'); await p.waitForTimeout(3600);
ok(await p.locator('#model').count() === 1 && await p.locator('#model').textContent() === 'Fiat Ducato L3H2', 'the card opens the protocol of the rental it shows');
await tap('#back'); await p.waitForTimeout(3200);
ok(await p.locator('#overview').isVisible() && /^Fiat Ducato/.test(await card()), 'and back on the overview the card still shows it');
await tap('#g-all'); await p.waitForTimeout(600);
ok(await p.locator('.g-item').count() === 3 && /^Škoda Octavia/.test(await card()) && await p.locator('#g-all').getAttribute('aria-expanded') === 'false', 'closed again, the strip is back to the newest three and the card to the car still out', (await card()).slice(0, 30));
await p.evaluate(() => window.scrollTo(0, 0)); await p.waitForTimeout(400);      // back to the top, where the stage is
await audit('overview'); await hostile('overview');
await shot('overview');
ok(await draws(900) > 0, 'the turntable draws while it is in view');
await p.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight)); await p.waitForTimeout(500);
const off = await p.evaluate(() => { const r = document.getElementById('hero-stage').getBoundingClientRect(); return r.bottom < 0; });
if (off) ok(await draws(900) === 0, 'and rests when scrolled out of view'); else console.log('  skip  stage still in view at the page bottom');
await p.evaluate(() => window.scrollTo(0, 0)); await p.waitForTimeout(300);

await tap('.mon >> nth=9'); await p.waitForTimeout(700);
ok(await p.locator('.mon').count() === 1 && await p.locator('.mon[aria-pressed=true]').count() === 1 && await p.locator('.g-item').count() === 1 && await p.locator('#gantt').evaluate(g => g.scrollWidth <= g.clientWidth + 1) && /říjen 2026/.test(await p.locator('#chart-title').textContent()),
  'the strip closes in on the picked month and fits the screen', await p.locator('#chart-title').textContent());
ok(await rowsN() === 1 && await p.locator('#fl-month').inputValue() === '10' && await p.locator('#fl-reset').isEnabled(), 'a tap on October narrows to that month', await kpi());
await tap('#fl-reset'); await p.waitForTimeout(500);
ok(await rowsN() === 7 && await p.locator('#fl-reset').isDisabled(), 'clear brings all back');
await setDate('fl-from', '2026-10-01'); await p.waitForTimeout(500);
ok(await p.locator('#fl-from').evaluate(e => e.parentNode.querySelector('.show').textContent) === '1. 10. 2026' && await rowsN() === 2, 'from 1 October: the box shows the date in Czech, 2 rentals left');
await tap('.ctl.date .x >> nth=0'); await p.waitForTimeout(500);
ok(await p.locator('#fl-from').inputValue() === '' && await rowsN() === 7, 'the × clears the date');
await p.locator('#fl-place').selectOption('Praha, letiště'); await p.waitForTimeout(500);
ok(await rowsN() === 2, 'place filter: Praha, letiště has 2');
await tap('#fl-reset'); await p.waitForTimeout(400);
await tap('#fl-state label >> nth=1'); await p.waitForTimeout(500);
ok(await rowsN() === 1 && await p.locator('.g-item').count() === 1 && await p.locator('#fl-reset').isEnabled() && /Octavia/.test(await p.locator('.rent').first().innerText()),
  'status filter: only the car still out, in the list and on the strip', (await p.locator('.rent').first().innerText()).replace(/\s+/g, ' ').slice(0, 60));
await tap('#fl-state label >> nth=2'); await p.waitForTimeout(500);
ok(await rowsN() === 6 && await p.locator('.rent .st.out, .rent .st.late').count() === 0 && await p.locator('.g-item').count() === 3 && await p.locator('.g-item .g-out').count() === 0 && await p.locator('#g-all').textContent() === 'Zobrazit všech 6 půjček', 'status filter: only the cars that are back');
await audit('overview, filtered by status');
await tap('#fl-reset'); await p.waitForTimeout(400);
ok(await rowsN() === 7 && await p.locator('input[name=fl-state]:checked').inputValue() === '', 'clear brings every rental back, whatever its status');

// ---- new rental ----
await tap('#new-rental'); await p.waitForTimeout(900);
ok(await p.evaluate(() => location.hash) === '#nova-pujcka' && await p.locator('#intake').isVisible() && await p.locator('#overview').isHidden() && await p.locator('#sheet').count() === 0,
  'new rental is its own screen with its own address; the 3D stage is shut down meanwhile');
ok(await p.locator('#in-id').inputValue() === 'PV-2026-0419' && /^\d+\. \d+\. \d{4}$/.test(await p.locator('#in-date').evaluate(e => e.parentNode.querySelector('.show').textContent)), 'number and date are prefilled');
await audit('new rental'); await hostile('new rental');
ok(await p.locator('#in-scan-btn').isHidden() && await p.locator('#in-dmg-btn').isHidden() && /Čtení fotek tu není dostupné/.test(await p.locator('#in-form .cam-off').innerText()),
  'without Claude the form has no photo buttons and says why');
await shot('intake');
await tap('#in-form button[type=submit]');
ok(await p.locator('#in-err').textContent() === 'Doplňte značku vozu.' && await p.evaluate(() => document.activeElement.id) === 'in-make', 'saving empty names the missing field and focuses it');
ok(await p.evaluate(() => [...document.querySelectorAll('#in-form .req')].map(l => l.htmlFor.slice(3)).join(',') === 'body,make,company,id' && getComputedStyle(document.querySelector('#in-form .req'), '::after').content.includes('*'))
  && /jsou povinná/.test(await p.locator('#in-form').innerText()), 'the form stars its four required fields and says what the star means');
ok(await p.evaluate(() => document.getElementById('in-make').parentNode.classList.contains('bad') && document.getElementById('in-make').getAttribute('aria-invalid') === 'true'), 'the field the save stopped at is ringed');
await p.locator('#in-make').fill('Škoda');
ok(await p.evaluate(() => !document.querySelector('#in-form .bad, #in-form [aria-invalid]')), 'and the ring goes once the field is filled');
await p.locator('#in-model').fill('Fabia'); await p.locator('#in-plate').fill('1AB 2345'); await p.locator('#in-company').fill('Hertz');
await p.locator('#in-location').fill('Brno, hlavní nádraží'); await p.locator('#in-km').fill('15 230'); await p.locator('#in-id').fill('PV-2026-0412');
await tap('#in-form button[type=submit]');
ok(/už v katalogu je/.test(await p.locator('#in-err').textContent()), 'a number already in the catalog is refused');
await setDate('in-due', plus(3));
await p.locator('#in-id').fill('PV-2026-0500'); await tap('#in-form button[type=submit]'); await p.waitForTimeout(4200);

// ---- protocol ----
ok(await p.evaluate(() => location.hash) === '#p-PV-2026-0500' && await p.locator('#model').textContent() === 'Škoda Fabia' && await p.locator('#intake').isHidden(), 'saved: the protocol opens at its own address');
ok(/15[\s ]230 km/.test(await p.locator('#facts').textContent()), 'mileage typed with a space is kept as a number', (await p.locator('#facts').textContent()).slice(-40));
ok(await p.locator('#state').isVisible() && await p.locator('input[name=st]:checked').inputValue() === 'out' && await p.locator('#st-date-field').isHidden() && await p.locator('#st-tag').isHidden(),
  'a new rental is on rental: the switch in the header says so');
ok(await p.locator('#st-due-field').isVisible() && await p.locator('#st-due').inputValue() === plus(3) && await p.locator('#st-left').textContent() === 'zbývají 3 dny', 'due back in three days: the header says how long the car is still ours', await p.locator('#st-left').textContent());
await audit('protocol');
await p.waitForTimeout(1800);
ok(await draws(900) === 0, 'a still car draws nothing');
await tap('#views button >> nth=1');
ok(await draws(900) > 0, 'a view button moves the camera');
await p.waitForTimeout(800);
await p.locator('#view').scrollIntoViewIfNeeded();
const bb = await p.locator('#view').boundingBox();
let dot = false;
for (const [fx, fy] of [[0.5, 0.52], [0.42, 0.58], [0.58, 0.5], [0.5, 0.44], [0.36, 0.56]]) {
  if (touch) await p.touchscreen.tap(bb.x + bb.width * fx, bb.y + bb.height * fy); else await p.mouse.click(bb.x + bb.width * fx, bb.y + bb.height * fy);
  await p.waitForTimeout(400);
  if (dot = await p.locator('#add-here').isVisible()) break;
}
ok(dot, 'a tap on the car shows the dot and offers to mark the spot', await p.locator('#probe').textContent());
await shot('protocol');
await tap('#add-here'); await p.waitForTimeout(500);
ok(await p.locator('#items .item').count() === 1 && await p.locator('#add-here').isHidden(), 'the marker is in the list and the offer is gone');
await tap('.rowact .link >> nth=0'); await p.waitForTimeout(700);
ok(await p.evaluate(() => { const f = document.getElementById('add-form'); return f.parentNode.tagName === 'LI' && f.getBoundingClientRect().height > 100; }), 'the editor opens right under its record');
await audit('editor');
await shot('editor');
await p.locator('#f-type').selectOption('scratch'); await tap('#f-sev label >> nth=1'); await p.locator('#f-size').fill('12,5');
await tap('#add-form button[type=submit]');
ok(/kdy bylo poškození zjištěno/.test(await p.locator('#f-err').textContent()) && await p.evaluate(() => document.getElementById('f-status').classList.contains('bad')), 'whether it is new must be chosen, never assumed; the switch that is missing is ringed');
ok(await p.evaluate(() => [...document.querySelectorAll('#add-form .req')].filter(l => l.getClientRects().length).map(l => l.textContent).join(',')) === 'Druh poškození,Závažnost,Zjištěno', 'the editor stars kind, severity and when; size and note are optional');
await tap('#f-status label >> nth=0');
ok(await p.evaluate(() => !document.querySelector('#add-form .bad')), 'choosing clears the ring');
await tap('#add-form button[type=submit]'); await p.waitForTimeout(600);
const row = (await p.locator('#items li').first().innerText()).replace(/\s+/g, ' ');
ok(/Škrábanec 12.5 cm/.test(row) && /střední/.test(row) && /nové při vrácení/.test(row) && await p.evaluate(() => document.getElementById('add-form').parentNode.id) === 'editor-home', 'saved; size typed with a comma is understood', row.slice(0, 70));

// ---- interior: no pin on the car, the place comes from a list ----
await tap('#add-cabin'); await p.waitForTimeout(600);
ok(await p.evaluate(() => document.getElementById('add-form').parentNode.id === 'cabin-new' && !document.getElementById('f-in-field').hidden && document.getElementById('f-place').hidden),
  'interior: "Přidat záznam" opens the editor with a list of places instead of a spot on the car');
await audit('interior editor');
await p.locator('#f-type').selectOption('stain'); await tap('#f-sev label >> nth=0'); await tap('#f-status label >> nth=1');
await tap('#add-form button[type=submit]');
ok(/místo v interiéru/.test(await p.locator('#f-err').textContent()), 'interior: the place must be chosen');
await p.locator('#f-in').selectOption('seat_driver'); await p.locator('#f-note').fill('Skvrna od kávy'); await tap('#add-form button[type=submit]'); await p.waitForTimeout(700);
const cab = (await p.locator('#items-in li').first().innerText()).replace(/\s+/g, ' ');
ok(/^A /.test(cab) && /Skvrna nebo znečištění/.test(cab) && /Sedadlo řidiče/.test(cab) && /při převzetí/.test(cab) && await p.locator('#items .item').count() === 1 && await p.evaluate(() => document.getElementById('add-form').parentNode.id) === 'editor-home',
  'interior: saved under a letter in its own group; the numbered records on the car are untouched', cab.slice(0, 70));
await p.locator('#items-in').scrollIntoViewIfNeeded(); await shot('interior');
await tap('#items-in .rowact .link >> nth=1'); await p.waitForTimeout(300);
ok((await p.locator('#items-in .rowact .link:visible').allInnerTexts()).join('|') === 'Opravdu odebrat|Ponechat', 'removing asks once, with two answers side by side');
await audit('remove question');
await tap('#items-in .rowact .link:visible >> nth=1'); await p.waitForTimeout(300);
ok((await p.locator('#items-in .rowact .link:visible').allInnerTexts()).join('|') === 'Upravit|Odebrat' && await p.locator('#items-in .item').count() === 1, '"Ponechat" keeps the record');

// ---- photos: added and gone through by hand (no Claude here); a mark on a photo is a record, and the record calls the photo back ----
ok(await p.locator('#photo-btn').isVisible() && /Rozpoznávání škod tu není dostupné/.test(await p.locator('.ledger').innerText()), 'without Claude the protocol still takes photos and says they are marked by hand');
await p.locator('#photo-file').setInputFiles([PHOTO, PHOTO]); await p.waitForTimeout(1500);
ok(await p.locator('#shots .shot').count() === 2 && /Fotek přidáno: 2/.test(await p.locator('#photo-note').textContent()) && (await p.locator('#shots .cap').allInnerTexts()).join('|') === 'Neurčeno|Neurčeno', 'two photos are in the protocol, neither says yet what it shows');
await p.locator('#shots').scrollIntoViewIfNeeded(); await audit('photos'); await shot('photos');
await tap('#shots .shot'); await p.waitForTimeout(700);
ok(await p.evaluate(() => document.getElementById('shot').open) && await p.locator('#shot-title').textContent() === 'Fotka 1 z 2', 'a photo opens large');
await audit('photo viewer');
const onPhoto = async (fx, fy) => { await p.locator('#shot-frame').scrollIntoViewIfNeeded(); const r = await p.locator('#shot-frame').boundingBox(); await (touch ? p.touchscreen.tap(r.x + r.width * fx, r.y + r.height * fy) : p.mouse.click(r.x + r.width * fx, r.y + r.height * fy)); await p.waitForTimeout(250); };
const below = () => p.evaluate(() => Math.round(document.getElementById('shot-add').getBoundingClientRect().top - document.getElementById('shot-frame').getBoundingClientRect().bottom));
const gap = await below();
await onPhoto(0.45, 0.6);
ok(await p.locator('#shot-drop').isVisible() && await p.locator('#shot-add').isEnabled() && await below() === gap, 'a tap on the photo stands the pointer there, and nothing under the photo moves', gap + ' -> ' + await below());
ok(await p.locator('#shot-car #stage').count() === 1 && /Ťukněte na vůz/.test(await p.locator('#shot-place').textContent()), 'the car has come into the viewer and asks to be tapped');
let part = '';
for (const [fx, fy] of [[0.5, 0.6], [0.42, 0.62], [0.58, 0.58], [0.5, 0.5], [0.36, 0.6]]) {
  await p.locator('#shot-car canvas').scrollIntoViewIfNeeded(); const c = await p.locator('#shot-car canvas').boundingBox();
  await (touch ? p.touchscreen.tap(c.x + c.width * fx, c.y + c.height * fy) : p.mouse.click(c.x + c.width * fx, c.y + c.height * fy)); await p.waitForTimeout(400);
  if (!(await p.locator('#shot-place').evaluate(e => e.classList.contains('hint')))) { part = await p.locator('#shot-place').textContent(); break; }
}
ok(!!part && (await p.locator('#shots .cap').allInnerTexts())[0] === part, 'a tap on the car says what the photo shows', part);
await audit('photo viewer, part picked');
await tap('#shot-add'); await p.waitForTimeout(500);
ok(await p.locator('#shot-marks .mark').count() === 1 && (await p.locator('#shot-items').innerText()).includes(part) && await p.locator('#items .item').count() === 2, 'told what it shows, the photo takes a mark and the protocol a record');
await audit('photo viewer with a mark'); await shot('photo');
await tap('#shot-close'); await p.waitForTimeout(400);
ok(await p.evaluate(() => !document.getElementById('shot').open) && await p.locator('#items .thumb').count() === 1 && (await p.locator('#shots .cap').allInnerTexts())[0] === part && await p.locator('.stage-wrap > #stage').count() === 1, 'closed: the record carries the thumbnail of its photo, and the car is back in its place');
await p.locator('#items .thumb').scrollIntoViewIfNeeded(); await audit('a record with a photo');
await tap('#items .thumb'); await p.waitForTimeout(500);
ok(await p.locator('#shot-marks .mark[aria-current=true]').count() === 1, 'and a tap on it calls the photo back with the mark lit');
await tap('#shot-close'); await p.waitForTimeout(300);

// ---- touch on the 3D stage (Chromium can synthesise real gestures) ----
if (engine === 'chromium' && touch) {
  const cdp = await ctx.newCDPSession(p);
  // start where the car is on screen and the page still has room to scroll down
  await p.evaluate(() => { window.scrollTo(0, 0); const r = document.getElementById('stage').getBoundingClientRect(); if (r.top + 120 > innerHeight) window.scrollTo(0, r.top - 20); }); await p.waitForTimeout(400);
  const c = await p.locator('#view').boundingBox(), x = Math.round(c.x + c.width / 2), y = Math.round(c.y + Math.min(c.height, await p.evaluate(() => innerHeight) - c.y) * 0.5);
  const before = await p.locator('#view').screenshot();
  const y0 = await p.evaluate(() => scrollY);
  await cdp.send('Input.synthesizeScrollGesture', { x, y, yDistance: -160, speed: 900, gestureSourceType: 'touch' }); await p.waitForTimeout(700);
  const y1 = await p.evaluate(() => scrollY);
  const room = await p.evaluate(y => document.documentElement.scrollHeight - innerHeight - y, y0);
  if (room < 90) console.log('  skip  the page has only ' + Math.round(room) + ' px left to scroll here');
  else ok(y1 - y0 > 80, 'a vertical swipe over the car scrolls the page', 'scrolled ' + (y1 - y0));
  await p.evaluate(y => window.scrollTo(0, y), y0); await p.waitForTimeout(900);
  const after = await p.locator('#view').screenshot();
  ok(Buffer.compare(before, after) === 0, 'and the car did not turn with it');
  const pt = (px, py) => [{ x: px, y: py, id: 1 }];
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: pt(x - 70, y) });
  for (let i = 1; i <= 10; i++) { await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: pt(x - 70 + i * 14, y) }); await p.waitForTimeout(16); }
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] }); await p.waitForTimeout(900);
  const turned = await p.locator('#view').screenshot();
  ok(Buffer.compare(before, turned) !== 0, 'a sideways swipe turns the car');
}

// ---- the car comes back: one tap on the switch, and the day of return is today ----
await p.evaluate(() => window.scrollTo(0, 0)); await p.waitForTimeout(300);
await tap('#st-seg label >> nth=1'); await p.waitForTimeout(400);
ok(await p.locator('#st-date-field').isVisible() && /^\d+\. \d+\. \d{4}$/.test(await p.locator('#st-date').evaluate(e => e.parentNode.querySelector('.show').textContent)),
  'marked as returned: the day of return shows, set to today', await p.locator('#st-date').evaluate(e => e.parentNode.querySelector('.show').textContent));
ok(await p.locator('#st-due-field').isHidden() && await p.locator('#st-left').textContent() === '', 'a car that is back no longer counts down');
await audit('protocol, returned'); await shot('returned');

// ---- back to the overview, and the browser's own Back ----
await p.evaluate(() => window.scrollTo(0, 0));
await tap('#back'); await p.waitForTimeout(3200);
ok(await p.evaluate(() => location.hash.replace('#', '')) === '' && await p.locator('#overview').isVisible() && await rowsN() === 8 && await kpi() === '8/26/16/1', 'back: the overview counts the new rental, its damage and the marker left on a photo', await kpi());
ok(/^vráceno \d/.test(await p.locator('.rent .st').first().textContent()) && await p.locator('.rent .st.out, .rent .st.late').count() === 1 && await p.locator('.g-item').count() === 3 && await p.locator('.g-item .g-done').count() === 2 && await p.locator('#g-all').textContent() === 'Zobrazit všech 8 půjček' && await p.locator('#k-rent-note').textContent() === 've výběru, 1 nevrácená' && /vráceno/.test(await p.locator('#hero-meta').textContent()),
  'the overview tags every rental as returned or on rental and counts those still out', await p.locator('#k-rent-note').textContent());
await audit('overview with return tags');
ok(await p.locator('#hero-name').textContent() === 'Škoda Fabia' && await p.locator('#hero-stage #sheet canvas').count() === 1, 'the stage is back, now with the newest rental', await p.locator('#hero-name').textContent());
await p.goBack(); await p.waitForTimeout(3500);
ok(await p.locator('#model').count() === 1 && await p.locator('#model').textContent() === 'Škoda Fabia' && await p.locator('#overview').isHidden(), 'the browser\'s Back returns to the protocol', await p.evaluate(() => location.hash));
const q = await ctx.newPage(); q.on('pageerror', e => errs.push(String(e)));
await q.goto(URL + '#p-PV-2026-0414'); await q.waitForTimeout(4200);
ok(await q.locator('#model').count() === 1 && await q.locator('#model').textContent() === 'Škoda Karoq', 'a link straight to one protocol opens it');
ok(await q.locator('#st-tag').textContent() === 'vráceno 10. 9. 2026' && await q.locator('#state').isHidden(), 'a rental the page cannot change shows its return as a tag, not a switch', await q.locator('#st-tag').textContent());
await q.goto('about:blank'); await q.goto(URL + '#p-neexistuje'); await q.waitForTimeout(2500);
ok(await q.locator('#overview').isVisible() && /v katalogu není/.test(await q.locator('#cat-note').textContent()), 'a link to a protocol that is not there lands on the overview and says so', await q.locator('#cat-note').textContent());
await q.goto('about:blank'); await q.goto(URL + '#nova-pujcka'); await q.waitForTimeout(2500);
ok(await q.locator('#intake').isVisible() && await q.locator('#in-id').inputValue() === 'PV-2026-0501', 'a link to the form opens it once the list is known, with the next free number', await q.locator('#in-id').inputValue());
ok(!errs.length, 'no script errors', errs.join(' | '));
console.log(failed ? '== ' + profile + ': ' + failed + ' FAILED' : '== ' + profile + ': all passed');
await b.close();
process.exit(failed ? 1 : 0);
