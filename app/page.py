"""The web page: one HTML file, one stylesheet and one script, each served on its own so the page's security policy needs no
inline script or style. The script builds everything with textContent: nothing from a tariff is ever put in as markup."""

from __future__ import annotations

HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Tariff Compare</title>
<link rel="icon" type="image/svg+xml" href="/static/icon.svg">
<link rel="stylesheet" href="/static/app.css">
</head><body>
<header class="bar"><img src="/static/icon.svg" alt="" width="28" height="28"><strong>Tariff Compare</strong><span class="tag">Don't pay an Axolotl</span>
<nav id="tabs"><button data-t="compare" class="on">Compare</button><button data-t="tariffs">Tariffs</button>
<button data-t="add">Add tariffs</button><button data-t="settings">Settings</button></nav>
<form id="auth" class="inline"><input id="token" type="password" placeholder="Token" autocomplete="current-password" aria-label="Token">
<button class="primary">Use</button><button type="button" id="newtok">Make a token</button></form></header>
<main>
<p id="msg" role="status" class="msg" hidden></p>

<section id="compare">
  <div class="card"><h2>Your home</h2>
    <div class="row">
      <label>Region <select id="region"></select></label>
      <label>Payment <select id="payment"><option value="direct_debit">Direct debit</option><option value="standard_credit">Pay on receipt</option><option value="prepayment">Prepayment</option></select></label>
      <label class="tick"><input type="checkbox" id="smart" checked> Smart meter (half-hourly readings)</label>
      <label class="tick"><input type="checkbox" id="e7"> Economy 7 meter</label>
    </div></div>
  <div class="card"><h2>Your use</h2>
    <details open><summary>From your bill</summary>
      <p class="dim">Give the bill's PDF: its comparison QR codes give your yearly use, region and supplier, and its "About your tariff" boxes the prices you pay, to compare against. Or paste the QR codes' text (your phone's camera shows it), one a line. Nothing from the bill is kept, and its tariffs do not join your list (it may be another house's).</p>
      <div class="row"><label>Bill (PDF) <input id="billFile" type="file" accept="application/pdf"></label>
      <label>Or the codes' text <textarea id="billText" rows="2"></textarea></label>
      <button id="readBill" type="button">Read the bill</button></div>
      <div id="billOut"></div></details>
    <details><summary>From an Octopus account</summary>
      <p class="dim">The key is used once to read your meters and a year of readings, then forgotten. The readings stay in memory for a short while and are never saved.</p>
      <div class="row"><label>Account number <input id="acct" placeholder="A-1234ABCD" autocomplete="off"></label>
      <label>API key <input id="akey" type="password" autocomplete="off"></label>
      <button id="fetch" type="button">Read my use</button><button id="forget" type="button" hidden>Forget it</button></div>
      <p id="fetched" class="dim"></p></details>
    <details><summary>Or type a yearly total</summary>
      <div class="row"><label>Electricity kWh a year <input id="ekwh" type="number" min="0" step="1"></label>
      <label>Share at night (0 to 1, for Economy 7) <input id="eshare" type="number" min="0" max="1" step="0.05"></label>
      <label>Gas kWh a year <input id="gkwh" type="number" min="0" step="1"></label></div></details>
  </div>
  <div class="card"><h2>What you are on now</h2>
    <div class="row"><label>Electricity <select id="curE"></select></label><label>Gas <select id="curG"></select></label></div>
    <p class="dim">Pick the tariffs you are on to see what switching would save. Leave blank to just rank everything.</p>
    <button id="go" class="primary" type="button">Compare</button></div>
  <div id="results"></div>
</section>

<section id="tariffs" hidden>
  <div class="card"><div class="row">
    <label>Supplier <select id="fSupplier"><option value="">All</option></select></label>
    <label>Fuel <select id="fFuel"><option value="">Both</option><option value="electricity">Electricity</option><option value="gas">Gas</option></select></label>
    <label>Region <select id="fRegion"><option value="">All</option></select></label>
    <button id="reload" type="button">Show</button></div></div>
  <div class="card"><div class="scroll"><table id="tlist"></table></div><p id="tcount" class="dim"></p></div>
  <div class="card"><h2>Octopus products</h2>
    <p class="dim">Reads every domestic Octopus product on sale for a region, electricity and gas, and saves them here.</p>
    <div class="row"><label>Region <select id="oRegion"></select></label><button id="oImport" type="button">Import from Octopus</button></div></div>
  <div class="card"><h2>Back up or move</h2>
    <div class="row"><button id="export" type="button">Download all tariffs</button>
    <label>Load a file <input id="importFile" type="file" accept="application/json,.json"></label></div></div>
</section>

<section id="add" hidden>
  <div class="card"><h2>Read a tariff</h2>
    <p class="dim">Upload a screenshot or PDF of a supplier's tariff information label or price sheet, or paste its text. You check what was read before anything is saved.</p>
    <div class="row"><label>Screenshot or PDF <input id="file" type="file" accept="image/png,image/jpeg,image/webp,image/gif,application/pdf"></label></div>
    <label class="block">Or paste text <textarea id="paste" rows="4"></textarea></label>
    <label class="block">Anything to tell it (for example "region C, direct debit") <input id="hint" maxlength="300"></label>
    <button id="read" class="primary" type="button">Read it</button> <span id="readerOff" class="dim" hidden>The reader needs TC_ANTHROPIC_API_KEY.</span></div>
  <div id="drafts"></div>
</section>

<section id="settings" hidden>
  <div class="card"><h2>Token</h2>
    <p class="dim">One token guards this page and its API. Make one here (it is made in your browser and never sent), then
    put it in the container's <b>TC_API_TOKEN</b> (on Unraid: Docker, TariffCompare, Edit, <b>Access token</b>) and apply. Give
    the same token to anything that uses Tariff Compare (World Assistant: Settings, Modules, Tariff comparison,
    tariffcompare_token), and type it in the Token box above. A new token replaces the old one everywhere.</p>
    <div class="inline"><input id="tokout" readonly size="40" aria-label="New token" placeholder="Press Make a token">
    <button type="button" id="tokmake">Make a token</button><button type="button" id="tokcopy" disabled>Copy</button></div>
    <p id="tokmsg" class="dim" role="status"></p></div>
  <div class="card"><h2>This copy</h2><div id="about"></div></div>
  <div class="card"><h2>Regions</h2><div id="regions" class="dim"></div></div>
</section>
</main>
<script src="/static/app.js"></script>
</body></html>
"""

CSS = """
:root { --bg:#f5f6f8; --card:#fff; --ink:#15181d; --dim:#5b6470; --line:#d9dde3; --accent:#0b5fd1; --on:#fff; --good:#116b3a; --bad:#a3231c; --warn:#8a5a00; --chip:#eef0f4; }
@media (prefers-color-scheme: dark) { :root { --bg:#11151a; --card:#1a2028; --ink:#e8ebef; --dim:#9aa4b1; --line:#2c3541; --accent:#5aa2ff; --on:#08111f; --good:#5fd08a; --bad:#ff8a80; --warn:#f0c060; --chip:#242c37; } }
* { box-sizing: border-box; } [hidden] { display: none !important; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 15px/1.5 system-ui, sans-serif; }
.bar { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; padding: 8px 16px; background: var(--card); border-bottom: 1px solid var(--line); position: sticky; top: 0; z-index: 5; }
#tabs { display: flex; gap: 4px; flex: 1; } #tabs button { border: 0; background: none; padding: 6px 12px; border-radius: 99px; color: var(--dim); font-weight: 600; cursor: pointer; }
#tabs button.on { background: var(--chip); color: var(--ink); }
main { max-width: 1000px; margin: 0 auto; padding: 16px; }
.card { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; margin-bottom: 14px; }
h2 { font-size: 13px; text-transform: uppercase; letter-spacing: .05em; color: var(--dim); margin: 0 0 10px; } h3 { font-size: 15px; margin: 10px 0 4px; }
.row { display: flex; gap: 12px; flex-wrap: wrap; align-items: end; } .inline { display: flex; gap: 6px; margin: 0; }
label { display: grid; gap: 2px; font-size: 13px; color: var(--dim); font-weight: 600; } label.tick { display: flex; align-items: center; gap: 6px; padding-bottom: 6px; } label.block { margin: 8px 0; }
input, select, textarea, button { font: inherit; color: inherit; background: var(--bg); border: 1px solid var(--line); border-radius: 8px; padding: 6px 9px; }
textarea { width: 100%; } button { cursor: pointer; background: var(--card); } button.primary { background: var(--accent); border-color: var(--accent); color: var(--on); font-weight: 600; }
button.danger { color: var(--bad); } button:disabled { opacity: .5; cursor: default; }
.tag { font-style: italic; color: var(--dim); font-size: 13px; }
.stamp { float: right; margin: 0 0 8px 12px; transform: rotate(-9deg); opacity: .88; mix-blend-mode: multiply; pointer-events: none; }
@media (prefers-color-scheme: dark) { .stamp { mix-blend-mode: normal; opacity: .8; } }
.dim { color: var(--dim); font-size: 13px; } .msg { padding: 8px 12px; border-radius: 8px; background: var(--chip); } .msg.bad { color: var(--bad); }
table { width: 100%; border-collapse: collapse; } th { text-align: left; font-size: 12px; color: var(--dim); } th, td { padding: 6px; border-bottom: 1px solid var(--line); vertical-align: top; }
td.n, th.n { text-align: right; font-variant-numeric: tabular-nums; } .scroll { overflow-x: auto; }
.good { color: var(--good); font-weight: 600; } .bad { color: var(--bad); } .warn { color: var(--warn); }
.pill { display: inline-block; padding: 0 8px; border-radius: 99px; background: var(--chip); font-size: 12px; color: var(--dim); }
.draft { border-left: 4px solid var(--accent); } .draft.err { border-left-color: var(--bad); }
.fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; } .rates { margin: 8px 0; }
.rates .row { margin-bottom: 4px; } ul.flat { margin: 4px 0; padding-left: 18px; }
"""

JS = r"""
'use strict';
const $ = id => document.getElementById(id);
const h = (tag, attrs, ...kids) => { const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) { if (k === 'class') e.className = v; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else if (v !== false && v != null) e.setAttribute(k, v === true ? '' : v); }
  for (const c of kids.flat()) if (c != null) e.append(c.nodeType ? c : document.createTextNode(String(c))); return e; };
let TOKEN = ''; try { TOKEN = localStorage.getItem('tc_token') || ''; } catch (e) {}
let INFO = null, ALL = [], USAGE = null, BILL = null;
const gbp = n => (n < 0 ? '-£' : '£') + Math.abs(n).toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const say = (t, bad) => { const m = $('msg'); m.hidden = !t; m.textContent = t || ''; m.className = 'msg' + (bad ? ' bad' : ''); };

async function api(path, opts) {
  opts = opts || {}; const headers = Object.assign({ Authorization: 'Bearer ' + TOKEN }, opts.headers || {});
  if (opts.json !== undefined) { headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(opts.json); }
  const r = await fetch('/api/v1' + path, { method: opts.method || 'GET', headers, body: opts.body });
  let d = null; try { d = await r.json(); } catch (e) {}
  if (!r.ok) { const det = d && d.detail; throw new Error(typeof det === 'string' ? det : det ? det.map(x => (x.loc || []).slice(1).join('.') + ': ' + x.msg).join('; ') : 'HTTP ' + r.status); }
  return d;
}
const guard = fn => async (...a) => { say(''); try { await fn(...a); } catch (e) { say(e.message, true); } };

// ---- tabs --------------------------------------------------------------------------------------------------------
document.querySelectorAll('#tabs button').forEach(b => b.onclick = () => {
  document.querySelectorAll('#tabs button').forEach(x => x.classList.toggle('on', x === b));
  for (const s of ['compare', 'tariffs', 'add', 'settings']) $(s).hidden = s !== b.dataset.t;
  if (b.dataset.t === 'tariffs') guard(loadTariffs)();
});
$('auth').onsubmit = ev => { ev.preventDefault(); TOKEN = $('token').value.trim(); try { localStorage.setItem('tc_token', TOKEN); } catch (e) {} guard(start)(); };

// ---- one region for the whole page: set it anywhere, it is the default everywhere, and it is remembered -----------------
function setRegion(r) {
  for (const id of ['region', 'oRegion', 'fRegion']) $(id).value = r;
  try { localStorage.setItem('tc_region', r); } catch (e) {}
}
for (const id of ['region', 'oRegion', 'fRegion']) $(id).addEventListener('change', ev => { if (ev.target.value) setRegion(ev.target.value); });

// ---- start -------------------------------------------------------------------------------------------------------
function opt(sel, value, text) { sel.append(h('option', { value }, text)); }
async function start() {
  INFO = await api('/info');
  for (const id of ['region', 'oRegion', 'fRegion']) { const s = $(id); s.replaceChildren(); if (id === 'fRegion') opt(s, '', 'All');
    for (const [k, v] of Object.entries(INFO.regions)) opt(s, k, k + ' - ' + v); }
  $('readerOff').hidden = INFO.reader; $('read').disabled = !INFO.reader;
  $('regions').replaceChildren(...Object.entries(INFO.regions).map(([k, v]) => h('div', null, k + ': ' + v)));
  const u = INFO.update || {};
  $('about').replaceChildren(h('p', null, 'Version ' + INFO.version + ' (tariff format ' + INFO.schema_version + ').'),
    h('p', null, u.latest ? (u.newer ? 'A newer version is out: ' + u.latest + '. In Unraid open the Docker tab, choose "Check for updates", then "apply update" on Tariff Compare. Your tariffs are kept.'
      : 'This is the latest version (' + u.latest + ').') : 'Could not check for a newer version.'),
    h('p', { class: 'dim' }, 'The reader of screenshots is ' + (INFO.reader ? 'on.' : 'off: set TC_ANTHROPIC_API_KEY.')));
  let mine = ''; try { mine = localStorage.getItem('tc_region') || ''; } catch (e) {}
  setRegion(INFO.regions[mine] ? mine : 'C');
  await loadTariffs();
}
async function loadTariffs() {
  const q = new URLSearchParams(); for (const [k, id] of [['supplier', 'fSupplier'], ['fuel', 'fFuel'], ['region', 'fRegion']]) if ($(id).value) q.set(k, $(id).value);
  ALL = (await api('/tariffs')).tariffs;
  const shown = (await api('/tariffs?' + q)).tariffs;
  const sups = [...new Set(ALL.map(t => t.supplier))].sort(); const cur = $('fSupplier').value;
  $('fSupplier').replaceChildren(); opt($('fSupplier'), '', 'All'); sups.forEach(s => opt($('fSupplier'), s, s)); $('fSupplier').value = cur;
  for (const [id, fuel] of [['curE', 'electricity'], ['curG', 'gas']]) { const s = $(id), keep = s.value; s.replaceChildren(); opt(s, '', '(not set)');
    ALL.filter(t => t.fuel === fuel).forEach(t => opt(s, t.id, t.supplier + ' - ' + t.name + (t.region ? ' (' + t.region + ')' : ''))); s.value = keep; }
  drawTable(shown);
}
const ratesText = t => t.rates.map(r => (r.label ? r.label + ' ' : '') + r.pence_per_kwh + 'p' + (r.bands.length ? ' ' + r.bands.map(b => b.start + '-' + b.end).join(',') : '')).join(' / ');
function drawTable(list) {
  const t = $('tlist'); t.replaceChildren(h('tr', null, ...['Supplier', 'Tariff', 'Fuel', 'Region', 'Pay', 'Rates', 'Standing p/day', 'VAT', 'Exit £', 'Source', ''].map(x => h('th', null, x))));
  for (const x of list) t.append(h('tr', null, h('td', null, x.supplier), h('td', null, x.name), h('td', null, x.fuel), h('td', null, x.region || 'all'), h('td', null, x.payment.replace('_', ' ')),
    h('td', null, ratesText(x)), h('td', { class: 'n' }, x.standing_charge_p_day), h('td', null, x.includes_vat ? 'inc' : 'ex'), h('td', { class: 'n' }, x.exit_fee_gbp || ''), h('td', null, h('span', { class: 'pill' }, x.source.kind)),
    h('td', null, h('button', { onclick: guard(() => edit(x)) }, 'Edit'), ' ', h('button', { class: 'danger', onclick: guard(async () => { if (confirm('Delete ' + x.supplier + ' ' + x.name + '?')) { await api('/tariffs/' + x.id, { method: 'DELETE' }); await loadTariffs(); } }) }, 'Delete'))));
  $('tcount').textContent = list.length + ' shown, ' + ALL.length + ' in all.';
}
$('reload').onclick = guard(loadTariffs);
async function edit(x) {
  const body = Object.assign({}, x); delete body.id; delete body.created_at; delete body.updated_at;
  const ta = h('textarea', { rows: 22 }, JSON.stringify(body, null, 2)); const dlg = h('dialog', null, h('h2', null, 'Edit ' + x.name), ta,
    h('div', { class: 'row' }, h('button', { class: 'primary', onclick: guard(async () => { await api('/tariffs/' + x.id, { method: 'PUT', json: JSON.parse(ta.value) }); dlg.close(); dlg.remove(); await loadTariffs(); }) }, 'Save'),
      h('button', { onclick: () => { dlg.close(); dlg.remove(); } }, 'Cancel')));
  document.body.append(dlg); dlg.showModal();
}
$('oImport').onclick = guard(async () => { say('Reading Octopus: this takes a minute...'); const r = await api('/octopus/import', { method: 'POST', json: { region: $('oRegion').value } });
  say('Saved ' + r.saved + ' Octopus tariffs (' + r.new + ' new)' + (r.skipped.length ? '; ' + r.skipped.length + ' could not be read, for example: ' + r.skipped[0] : '') + '.'); await loadTariffs(); });
$('export').onclick = guard(async () => { const d = await api('/export'); const a = h('a', { href: URL.createObjectURL(new Blob([JSON.stringify(d, null, 2)], { type: 'application/json' })), download: 'tariffs.json' }); document.body.append(a); a.click(); a.remove(); });
$('importFile').onchange = guard(async ev => { const f = ev.target.files[0]; if (!f) return; const r = await api('/import', { method: 'POST', json: JSON.parse(await f.text()) });
  say('Imported ' + r.imported + (r.refused.length ? '; refused ' + r.refused.length + ': ' + r.refused[0].error : '') + '.'); ev.target.value = ''; await loadTariffs(); });

// ---- compare -----------------------------------------------------------------------------------------------------
$('fetch').onclick = guard(async () => {
  say('Reading your meters and a year of use: this can take a minute...');
  const r = await api('/octopus/account', { method: 'POST', json: { account: $('acct').value.trim(), api_key: $('akey').value.trim() } });
  $('akey').value = ''; USAGE = r.usage_id; if (r.region) setRegion(r.region); $('smart').checked = r.smart_meter; $('forget').hidden = false;
  const kwh = Object.entries(r.kwh_a_year).map(([f, v]) => f + ' about ' + v + ' kWh a year').join(', ');
  $('fetched').textContent = 'Read ' + kwh + ' (' + Object.entries(r.days).map(([f, d]) => d + ' days of ' + f).join(', ') + '). Tariff codes: ' + Object.values(r.tariff_codes).join(', ') + '.';
  for (const [f, id] of Object.entries(r.current_tariff_ids)) if (id) $(f === 'gas' ? 'curG' : 'curE').value = id;
  say(r.problems.length ? r.problems.join('; ') : ''); });
$('readBill').onclick = guard(async () => {
  const fd = new FormData(); if ($('billFile').files[0]) fd.append('file', $('billFile').files[0]); fd.append('text', $('billText').value);
  say('Reading the bill...');
  const r = await api('/bill', { method: 'POST', body: fd }); const b = r.bill; say('');
  if (b.region) setRegion(b.region);
  USAGE = null; $('forget').hidden = true; $('fetched').textContent = ''; $('smart').checked = false;
  const e = b.fuels.electricity || {}, g = b.fuels.gas || {};
  $('ekwh').value = e.kwh ? Math.round(e.kwh) : ''; $('gkwh').value = g.kwh ? Math.round(g.kwh) : '';
  $('e7').checked = e.meter === 'economy7'; if (e.meter === 'economy7' && $('eshare').value === '') $('eshare').value = 0.42;
  const pay = e.payment || g.payment; if (pay) $('payment').value = pay;
  const out = $('billOut'); out.replaceChildren();
  const line = (f, x) => x.tariff || x.kwh ? h('li', null, f + ': ' + (x.tariff || '') + (x.kwh ? ', ' + Math.round(x.kwh) + ' kWh a year' : '')
    + (x.unit_p ? ', ' + x.unit_p + 'p/kWh' : '') + (x.day_p ? ', ' + x.day_p + 'p day / ' + x.night_p + 'p night' : '') + (x.standing_p ? ', ' + x.standing_p + 'p a day' : '')
    + (x.unit_p || x.day_p ? (x.includes_vat ? ' (with VAT)' : ' (before VAT)') : '')) : null;
  out.append(h('p', null, (b.supplier || 'Your supplier') + (b.region ? ', region ' + b.region + ' (' + (INFO.regions[b.region] || '') + ')' : '') + '. Yearly use is filled in below, under Or type a yearly total.'),
    h('ul', { class: 'flat' }, line('Electricity', e), line('Gas', g)));
  for (const w of b.warnings) out.append(h('p', { class: 'bad' }, w));
  BILL = r.tariffs.length ? Object.fromEntries(r.tariffs.map(t => [t.fuel, t])) : null;
  if (BILL) { const off = h('button', { type: 'button' }, 'Stop comparing against this bill'); off.onclick = () => { BILL = null; out.replaceChildren(); };
    out.append(h('p', null, 'Compare now counts these as what you are on (they are not saved), unless you pick tariffs below.'), off); }
  $('ekwh').closest('details').open = true; });
$('forget').onclick = guard(async () => { if (USAGE) await api('/usage/' + USAGE, { method: 'DELETE' }); USAGE = null; $('forget').hidden = true; $('fetched').textContent = ''; });
$('go').onclick = guard(async () => {
  const body = { region: $('region').value, payment: $('payment').value, economy7: $('e7').checked, current: {} };
  if (USAGE) { body.usage_id = USAGE; body.smart_meter = $('smart').checked; }
  else { body.annual = {}; body.smart_meter = $('smart').checked;
    if ($('ekwh').value) body.annual.electricity = { kwh: +$('ekwh').value, off_peak_share: $('eshare').value === '' ? null : +$('eshare').value };
    if ($('gkwh').value) body.annual.gas = { kwh: +$('gkwh').value }; }
  if ($('curE').value) body.current.electricity = +$('curE').value; if ($('curG').value) body.current.gas = +$('curG').value;
  if (BILL) { body.current_tariffs = {}; for (const [f, t] of Object.entries(BILL)) if (!body.current[f]) body.current_tariffs[f] = t; }
  draw(await api('/compare', { method: 'POST', json: body })); });
const name = s => s ? s.supplier + ' - ' + s.name : '';
function savingCell(v) { return h('td', { class: 'n ' + (v == null ? '' : v > 0 ? 'good' : 'bad') }, v == null ? '' : (v > 0 ? 'save ' : 'costs ') + gbp(Math.abs(v))); }
function draw(r) {
  const out = $('results'); out.replaceChildren(h('img', { class: 'stamp', src: '/static/stamp.svg', alt: 'Goat Compared', width: 150, height: 150 }));
  if (r.assumptions.length) out.append(h('div', { class: 'card' }, h('h2', null, 'What this assumes'), h('ul', { class: 'flat' }, r.assumptions.map(a => h('li', null, a)))));
  if (r.current_pounds != null) out.append(h('div', { class: 'card' }, h('h2', null, 'What you pay now'), h('p', null, gbp(r.current_pounds) + ' a year at these prices, including VAT.')));
  const bt = h('table', null, h('tr', null, ...['Electricity', 'Gas', 'A year', 'Against now'].map(x => h('th', null, x))));
  for (const b of r.bundles) bt.append(h('tr', null, h('td', null, name(b.electricity)), h('td', null, name(b.gas) + (b.electricity && b.gas && !b.same_supplier ? ' (two suppliers)' : '')), h('td', { class: 'n' }, gbp(b.annual_pounds)), savingCell(b.saving_pounds)));
  out.append(h('div', { class: 'card' }, h('h2', null, 'Best together'), h('div', { class: 'scroll' }, bt)));
  for (const [fuel, f] of Object.entries(r.by_fuel)) {
    const t = h('table', null, h('tr', null, ...['Tariff', 'Pay', 'Term', 'Exit £', 'Energy', 'Standing', 'A year', 'Against now'].map(x => h('th', null, x))));
    for (const q of f.quotes) t.append(h('tr', null, h('td', null, name(q), q.eligibility ? h('div', { class: 'dim' }, q.eligibility) : null, q.assumptions.length ? h('div', { class: 'dim' }, q.assumptions.join('; ')) : null),
      h('td', null, q.payment.replace('_', ' ')), h('td', null, q.term_months ? q.term_months + ' m' : q.kind), h('td', { class: 'n' }, q.exit_fee_gbp || ''), h('td', { class: 'n' }, gbp(q.energy_pounds)), h('td', { class: 'n' }, gbp(q.standing_pounds)), h('td', { class: 'n' }, gbp(q.annual_pounds)), savingCell(q.saving_pounds === undefined ? null : q.saving_pounds)));
    const card = h('div', { class: 'card' }, h('h2', null, fuel), f.current ? h('p', null, 'Now: ' + name(f.current) + ', ' + gbp(f.current.annual_pounds) + ' a year.') : null, h('div', { class: 'scroll' }, t));
    if (f.skipped.length) card.append(h('details', null, h('summary', null, f.skipped.length + ' not counted'), h('ul', { class: 'flat' }, f.skipped.map(s => h('li', null, name(s) + ' (' + (s.region || 'all') + '): ' + s.reason)))));
    out.append(card);
  }
}

// ---- reading a tariff --------------------------------------------------------------------------------------------
$('read').onclick = guard(async () => {
  const fd = new FormData(); const f = $('file').files[0]; if (f) fd.append('file', f); fd.append('text', $('paste').value); fd.append('hint', $('hint').value);
  say('Reading: this takes up to a minute...'); $('read').disabled = true;
  try { const r = await api('/extract', { method: 'POST', body: fd }); say(''); drawDrafts(r.drafts, f); } finally { $('read').disabled = !INFO.reader; } });
function field(label, input) { return h('label', null, label, input); }
function drawDrafts(list, file) {
  const box = $('drafts'); box.replaceChildren();
  if (!list.length) { say('Nothing that looks like a tariff was found.', true); return; }
  box.append(h('p', { class: 'dim' }, list.length + ' found. Check each against the original, fix what is wrong, then save.'));
  if (file && file.type.startsWith('image/')) box.append(h('img', { src: URL.createObjectURL(file), alt: 'The picture that was read', style: 'max-width:100%;max-height:420px;border:1px solid var(--line);border-radius:8px;margin-bottom:10px' }));
  list.forEach(d => box.append(draftCard(d)));
  if (list.length > 1) box.append(h('button', { class: 'primary', onclick: guard(async () => { for (const c of box.querySelectorAll('.draft')) await c.save(); }) }, 'Save all that are ready'));
}
function draftCard(d) {
  const t = d.tariff, card = h('div', { class: 'card draft' + (d.errors.length ? ' err' : '') });
  if (d.errors.length) { card.append(h('h3', { class: 'bad' }, 'Could not be used as read'), h('ul', { class: 'flat bad' }, d.errors.map(e => h('li', null, e))), h('p', { class: 'dim' }, 'Edit the fields below to fix it.')); }
  const F = {}; const inp = (k, v, type) => (F[k] = h('input', { value: v ?? '', type: type || 'text' }));
  const sel = (k, opts, v) => { const s = h('select', null, opts.map(o => h('option', { value: o }, o))); s.value = v || opts[0]; return (F[k] = s); };
  const vat = h('input', { type: 'checkbox' }); vat.checked = !!t.includes_vat; F.includes_vat = vat;
  card.append(h('div', { class: 'fields' }, field('Supplier', inp('supplier', t.supplier)), field('Tariff name', inp('name', t.name)),
    field('Fuel', sel('fuel', ['electricity', 'gas'], t.fuel)), field('Kind', sel('kind', ['fixed', 'variable', 'tracker', 'time_of_use'], t.kind)),
    field('Meter', sel('meter', ['single', 'economy7', 'multi'], t.meter)), field('Payment', sel('payment', ['direct_debit', 'standard_credit', 'prepayment'], t.payment)),
    field('Region (letter or blank)', inp('region', t.region)), field('Standing charge p/day', inp('standing_charge_p_day', t.standing_charge_p_day, 'number')),
    h('label', { class: 'tick' }, vat, 'Prices include VAT'), field('Exit fee £', inp('exit_fee_gbp', t.exit_fee_gbp ?? 0, 'number')),
    field('Term (months)', inp('term_months', t.term_months, 'number')), field('Valid to', inp('valid_to', t.valid_to, 'date'))));
  const rates = h('div', { class: 'rates' }, h('h3', null, 'Rates (pence per kWh; hours as 00:30-07:30, blank for all other hours)'));
  const rows = []; const addRate = r => { const lab = h('input', { value: r.label || '', placeholder: 'label' }), p = h('input', { type: 'number', step: 'any', value: r.pence_per_kwh ?? '', placeholder: 'p/kWh' }),
    b = h('input', { value: (r.bands || []).map(x => x.start + '-' + x.end).join(', '), placeholder: 'hours' }); const row = h('div', { class: 'row' }, lab, p, b); row.get = () => ({ label: lab.value, pence_per_kwh: +p.value,
    bands: b.value.split(',').map(s => s.trim()).filter(Boolean).map(s => { const m = s.split('-'); return { start: m[0].trim(), end: (m[1] || '').trim() }; }) }); rows.push(row); rates.append(row); };
  (t.rates || []).forEach(addRate); rates.append(h('button', { type: 'button', onclick: () => addRate({}) }, 'Add a rate')); card.append(rates);
  if (d.evidence.length) card.append(h('details', null, h('summary', null, 'Where it was read from'), h('ul', { class: 'flat' }, d.evidence.map(e => h('li', null, h('strong', null, e.field + ': '), e.quote)))));
  const warn = h('div', null); const showWarn = ws => warn.replaceChildren(...ws.map(w => h('p', { class: w.level === 'check' ? 'bad' : 'warn' }, (w.level === 'check' ? 'Check: ' : 'Note: ') + w.message))); showWarn(d.warnings || []); card.append(warn);
  const build = () => { const o = { supplier: F.supplier.value, name: F.name.value, fuel: F.fuel.value, kind: F.kind.value, meter: F.meter.value, payment: F.payment.value, region: F.region.value.trim().toUpperCase(),
    rates: rows.map(r => r.get()), standing_charge_p_day: +F.standing_charge_p_day.value, includes_vat: F.includes_vat.checked, exit_fee_gbp: +F.exit_fee_gbp.value || 0,
    term_months: F.term_months.value ? +F.term_months.value : null, valid_to: F.valid_to.value || null, valid_from: t.valid_from || null, requires_dual_fuel: !!t.requires_dual_fuel, eligibility: t.eligibility || '', notes: t.notes || '', source: t.source || { kind: 'typed' } };
    o.rates.forEach(r => { if (!r.bands.length) delete r.bands; }); return o; };
  const status = h('span', { class: 'dim' });
  card.save = async () => { if (card.dataset.saved) return; const r = await api('/tariffs', { method: 'POST', json: build() }); card.dataset.saved = '1'; status.textContent = 'Saved' + (r.new ? '' : ' (replaced the same offer)') + '.'; showWarn(r.warnings); await loadTariffs(); };
  card.append(h('div', { class: 'row' }, h('button', { type: 'button', onclick: guard(async () => showWarn((await api('/extract/check', { method: 'POST', json: build() })).warnings)) }, 'Check again'),
    h('button', { class: 'primary', type: 'button', onclick: guard(() => card.save()) }, 'Save'), status));
  return card;
}
function makeToken() {  // 32 random bytes as hex, made here, never sent anywhere
  const b = new Uint8Array(32); crypto.getRandomValues(b);
  $('tokout').value = [...b].map(x => x.toString(16).padStart(2, '0')).join(''); $('tokcopy').disabled = false;
  $('tokmsg').textContent = 'Copy it into the Access token (TC_API_TOKEN) and apply, then into anything that uses Tariff Compare.'; }
$('tokmake').onclick = makeToken;
$('newtok').onclick = () => { document.querySelector('#tabs button[data-t="settings"]').click(); makeToken(); $('tokout').focus(); };
$('tokcopy').onclick = async () => { const v = $('tokout').value; if (!v) return;
  try { await navigator.clipboard.writeText(v); $('tokmsg').textContent = 'Copied.'; }
  catch (e) { $('tokout').select(); $('tokmsg').textContent = 'Copying is blocked here (it needs https): it is selected, press Ctrl+C.'; } };
if (TOKEN) { $('token').value = TOKEN; guard(start)(); } else say('Enter the token to begin.');
"""
