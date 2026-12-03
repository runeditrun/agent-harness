// The test form (skills/prove-it, "Things that act"): a key the tool reveals on its own page goes by the page's own Copy
// into a form's field inside one headless browser context with clipboard permission, never through this script.
// usage: node test-form.mjs --steps FILE --base ORIGIN [--link-file FILE | --state FILE] [--page ORIGIN] [--widths 1440]
//          [--time-zone IANA] [--timeout SECONDS]
// To fill and submit setup, name the setup page as the path in the steps file.
// --page: the origin of the checker's own TEST page, a loopback address on its port in shared.md; the browser's
// clipboard is granted there too, as on the base.
// FILE: one test per line, `<path> | <item> | …`, run in the line's order; lines starting with # are skipped. Items:
//   press <role> "<name>" [#<n>], press summary "<text>", press text "<text>": as walk.mjs presses them
//   press <role> "<name>" [#<n>] after "<text>": the first (or nth) such control after the first visible element that
//     shows <text>, in the page's order: a row's own control, named like every other row's (a TEST key's)
//   open "<path>": the same tab goes to that path on --page's origin (the base's without it), so what a Copy on the
//     tool put on the clipboard is pasted there, on the TEST page, in the same context (a DSN)
//   in <role> or in <role> "<name>": the items after it look only inside the visible regions with that role (and name)
//   paste "<label>": the field with that exact label is focused and the browser's clipboard pasted into it
//   fill "<label>" "<text>": types a text of this file's own (a TEST title, an alert key)
//   choose "<label>" "<option>": picks a dropdown's option by its text
//   holds "<label>": whether the field holds a value, yes or no (no fails the line)
//   clear "<label>": empties the field (a form that keeps the pasted key)
//   shows "<text>": a visible text, waited for up to --timeout: shown, or not shown (a fail)
// A field is named by its own label, which cannot match the element that shows the revealed key. It prints per item only
// its outcome, never a field's value, a page's text or an address beyond its path, and an error by its name alone (a
// locator error carries what it matched). Exits 1 when an item fails. Run it from your Playwright folder, as walk.mjs;
// a change to it passes fixtures/try.mjs before the pack takes it.
import { createRequire } from 'node:module';
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { beforeAction, confirmSignIn, firstRun } from './first-run.mjs';
import { throughProxy } from './proof-step.mjs';

const a = {}; const argv = process.argv.slice(2);
for (let i = 0; i < argv.length; i++) a[argv[i].replace(/^--/, '')] = argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[++i] : true;
const locked = f => { if (statSync(f).mode & 0o077) { console.error(`${f} must be 0600`); process.exit(2); } return readFileSync(f, 'utf8'); };
const link = a['link-file'] ? locked(a['link-file']).split(/\s+/).find(w => /^https?:\/\//.test(w)) : null;
const base = a.base || (link && new URL(link).origin);
if (!a.steps || !base || (a['link-file'] && !link)) { console.error('usage: test-form.mjs --steps FILE --base ORIGIN [--link-file FILE | --state FILE] (no link found, or no origin)'); process.exit(2); }
const other = a.page ? new URL(a.page) : null;
if (other && !['127.0.0.1', 'localhost', '[::1]'].includes(other.hostname)) { console.error('--page must be a loopback origin: the checker\'s own TEST page'); process.exit(2); }
const forms = {
  press: /^press ([a-z]+) "(.+?)"(?: #([1-9][0-9]*))?(?: after "(.+)")?$/, in: /^in ([a-z]+)(?: "(.+)")?$/, field: /^(paste|holds|clear) "(.+)"$/,
  value: /^(fill|choose) "(.+?)" "(.*)"$/, shows: /^shows "(.+)"$/, open: /^open "(\/[^"]*)"$/ };
const tests = readFileSync(a.steps, 'utf8').split('\n').map(l => l.trim()).filter(l => l && !l.startsWith('#'))
  .map(l => { const [path, ...items] = l.split('|').map(s => s.trim()); return { path, items: items.filter(Boolean) }; });
const { chromium } = (() => {   // Playwright as --from's folder holds it: playwright, else the seed's own @playwright/test. With no --from: this folder, else the first seed folder (or its test package folder) the company set up that holds it
  const find = from => { const req = createRequire(join(from, 'walk.cjs'));
    for (const n of ['playwright', '@playwright/test']) try { return req(n); } catch {} };
  const kids = d => { try { return readdirSync(d, { withFileTypes: true }).filter(e => e.isDirectory() && e.name !== 'node_modules' && !e.name.startsWith('.')).map(e => join(d, e.name)); } catch { return []; } };
  const cwd = process.cwd(), roots = [...new Set([cwd, join(cwd, '.rer'), resolve(import.meta.dirname, '..')])];
  const seeds = a.from ? [] : roots.flatMap(kids).flatMap(d => [d, ...kids(d).filter(k => existsSync(join(k, 'package.json')))]);
  const from = resolve(a.from || cwd), got = [from, ...seeds].map(find).find(Boolean);
  if (got) return got;
  console.error(`no playwright or @playwright/test resolves from ${from}${a.from ? '' : ' or any seed folder under it'}: run \`node ${process.argv[1]} ${argv.join(' ')} --from <the folder of the seed's test package>\`, or install its pinned version in ${from}`); process.exit(2); })();
const net = throughProxy();   // the computer's HTTPS_PROXY, which Chromium does not read by itself (proof-step.mjs)
const browser = await chromium.launch({ headless: true, ...net.launch }).catch(e => /Executable doesn't exist/.test(e.message)
  ? chromium.launch({ headless: true, ...net.launch, channel: 'chrome' }) : Promise.reject(e));   // no build yet: the machine's Chrome, never a wait
const ctx = await browser.newContext({ ...net.context, ...(a.state ? { storageState: JSON.parse(locked(a.state)) } : {}),
  ...(a['time-zone'] ? { timezoneId: a['time-zone'] } : {}) });
for (const origin of [new URL(base).origin, other?.origin].filter(Boolean)) await ctx.grantPermissions(['clipboard-read', 'clipboard-write'], { origin });
const page = await ctx.newPage();
const timeout = 1000 * Number(a.timeout || 15), widths = String(a.widths || '1440').split(',').map(Number);
const at = u => { const x = new URL(u); return !/^https?:$/.test(x.protocol) ? '(no page)' : (x.origin === new URL(base).origin ? '' : x.origin) + x.pathname; };
const field = (root, label) => root.getByLabel(label, { exact: true }).filter({ visible: true }).first();
const following = async (all, text, nth) => {   // the nth of all after the first visible element showing text, or why not
  const anchor = await page.evaluateHandle(t => { const n = s => (s ?? '').replace(/\s+/g, ' ').trim();
    return [...document.body.querySelectorAll('*')].find(e => e.checkVisibility({ visibilityProperty: true }) && n(e.innerText).includes(t)
      && ![...e.children].some(c => n(c.innerText).includes(t))) ?? null; }, text);
  if (!await anchor.evaluate(e => !!e)) return `not found (no "${text}" shown)`;
  let k = 0;
  for (const h of await all.elementHandles())
    if (await h.evaluate((e, x) => !!(x.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING), anchor) && ++k === Math.max(nth, 1)) return h;
  return 'not found after it'; };
const step = async (item, root, asked) => {   // { ok, said }; anything it cannot find within --timeout throws, printed by name
  let m;
  if ((m = item.match(forms.press))) {
    const [, role, name, n, after] = m, nth = Number(n || 0);
    if (role !== 'summary') {
      const all = (role === 'text' ? root.getByText(name, { exact: true }) : root.getByRole(role, { name, exact: true })).filter({ visible: true });
      if (after) await all.first().waitFor({ timeout });
      const button = after ? await following(all, after, nth) : await all.nth(Math.max(nth, 1) - 1).elementHandle({ timeout });
      if (typeof button === 'string') return { ok: false, said: button };
      try {
        await button.click({ trial: true, timeout });
        const blocked = await beforeAction(page, button, asked);
        if (blocked) return blocked;
        await button.click({ timeout });
      } finally {
        await button.dispose();
      }
      return { ok: true, said: 'opened' };
    }
    await page.waitForFunction(t => [...document.querySelectorAll('details > summary')].some(e => e.checkVisibility()
      && e.innerText.replace(/\s+/g, ' ').trim() === t), name, { timeout }).catch(() => {});
    const found = [];
    for (const s of await root.locator('details > summary').filter({ visible: true }).elementHandles())
      if (await s.evaluate((e, t) => e.innerText.replace(/\s+/g, ' ').trim() === t, name)) found.push(s);
    const pick = nth ? found.slice(nth - 1, nth) : found;
    for (const s of pick) if (!await s.evaluate(e => e.parentElement.open)) {
      const blocked = await beforeAction(page, s, asked);
      if (blocked) return blocked;
      await s.click({ timeout });
    }
    return pick.length ? { ok: true, said: 'opened' } : { ok: false, said: 'not found' };
  }
  if ((m = item.match(forms.field) || item.match(forms.value))) {
    const [, verb, label, text] = m;
    const input = await field(root, label).elementHandle({ timeout });
    try {
      if (verb !== 'holds') await input.click({ trial: true, timeout });
      const blocked = verb === 'holds' ? firstRun(page, { asked }) : await beforeAction(page, input, asked);
      if (blocked) return blocked;
      if (verb === 'holds') {
        const filled = await input.evaluate(e => typeof e.value === 'string' && e.value.length > 0);
        return { ok: filled, said: filled ? 'yes' : 'no' };
      }
      if (verb === 'paste') await input.press('ControlOrMeta+V', { timeout });
      else if (verb === 'choose') await input.selectOption({ label: text }, { timeout });
      else await input.fill(verb === 'clear' ? '' : text, { timeout });
      const said = { paste: 'pasted', choose: 'chosen', clear: 'cleared', fill: 'filled' };
      return { ok: true, said: said[verb] };
    } finally {
      await input.dispose();
    }
  }
  if ((m = item.match(forms.shows))) {
    const shown = await root.getByText(m[1]).filter({ visible: true }).first().waitFor({ timeout }).then(() => true, () => false);
    return { ok: shown, said: shown ? 'shown' : 'not shown' };
  }
  return { ok: false, said: 'not understood' };
};
let failed = 0, reportedSetup = false;
const open = async path => { try { return (await page.goto(new URL(path, base).href, { waitUntil: 'load', timeout: 60000 }))?.status() ?? '-'; } catch (e) { return `error(${e.name})`; } };
const firstRunHere = (asked, result = firstRun(page, { asked })) => {
  if (result && !reportedSetup) { reportedSetup = true; console.log(result.said); }
  return Boolean(result);
};
try {
  if (link) {
    try {
      await page.goto(link, { waitUntil: 'load', timeout: 60000 });
      await page.waitForLoadState('networkidle', { timeout }).catch(() => {});
      const blocked = await confirmSignIn(page, link, timeout);
      if (firstRunHere(new URL(tests[0]?.path || '/', base), blocked)) failed++;
      else console.log(`signed in: landed ${at(page.url())}`);
    } catch (e) { console.log(`sign-in failed (${e.name}) on ${at(page.url())} "${await page.title().catch(() => '')}"`); failed++; }
  }
  for (const width of link && failed ? [] : widths) {
    await page.setViewportSize({ width, height: width < 600 ? 844 : 900 });
    for (const { path, items } of tests) {
      let status, bad = 0, scope = null;
      let asked = new URL(path, base);
      if (asked.origin !== new URL(base).origin) {
        console.log(`${width} line refused: path is outside the base origin`);
        failed++;
        continue;
      }
      status = await open(path);
      await page.waitForLoadState('networkidle', { timeout: 5000 }).catch(() => {});   // a control pressed before the page's script wires it does nothing
      for (const item of String(status).startsWith('error') ? [] : items) {
        if (firstRunHere(asked)) { bad++; break; }
        const m = item.match(forms.in);
        if (m) { scope = { role: m[1], name: m[2] }; console.log(`${width} ${path} ${item}`); continue; }
        const o = item.match(forms.open);
        if (o) {   // another page in the same tab and context: the TEST page on --page's origin
          const origin = other?.origin ?? new URL(base).origin;
          const target = new URL(o[1], origin);
          if (target.origin !== origin) {
            console.log(`${width} ${path}: open path is outside the test origin`);
            bad++;
            break;
          }
          asked = target;
          const opened = await open(asked.href);
          if (typeof opened !== 'number' || opened >= 400) {
            console.log(`${width} ${path} ${item}: ${opened}`);
            bad++;
            break;
          }
          await page.waitForLoadState('networkidle', { timeout: 5000 }).catch(() => {});
          scope = null; console.log(`${width} ${path} ${item}: ${opened} ${at(page.url())}`); continue;
        }
        const root = scope ? page.getByRole(scope.role, scope.name ? { name: scope.name, exact: true } : {}).filter({ visible: true }) : page;
        let r;
        try { r = await step(item, root, asked); } catch (e) { r = { ok: false, said: e.name === 'TimeoutError' ? 'not found' : `error (${e.name})` }; }
        if (!r.ok) bad++;
        console.log(`${width} ${path} ${item.replace(forms.value, (s, verb, label) => verb === 'fill' ? `fill "${label}"` : s)}: ${r.said}`);
      }
      if (!bad && firstRunHere(asked)) bad++;
      if (bad || String(status).startsWith('error')) failed++;
      console.log(`${width} ${path} -> ${status} ${at(page.url())} items=${items.length} failed=${bad}`);
    }
  }
} catch (e) { const w = String(e.message).match(/waiting for ([^\n]+)/)?.[1]; console.log(`test stopped (${e.name}) at width ${page.viewportSize()?.width} on ${at(page.url())} "${await page.title().catch(() => '')}"${w ? ` awaited ${w.replace(/https?:\/\/[^\s'")]+/g, u => u.split(/[?#]/)[0]).slice(0, 200)}` : ''}`); failed++; } finally { await browser.close(); }
console.log(`tests ${tests.length} at ${widths.join(' and ')}, failed ${failed}`);
process.exitCode = failed ? 1 : 0;
