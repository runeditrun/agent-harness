// The shared walk (skills/prove-it): a fresh headless browser, signed in through a link read from its 0600 file (or
// signed out), visits each listed page at each width, presses the controls its line names, and prints only paths,
// statuses, titles, counts, 429/5xx tallies and each control as opened or not found (with the names of the controls or
// regions the page has, when one is not found). Never the link: a failed sign-in prints only the error's name.
// usage: node walk.mjs --preflight [--from DIR]   (with no --from, from the folder it is run in, else the first seed folder under it that holds Playwright; prints the Playwright it resolves and whether its chromium build is there; starts no browser)
//        node walk.mjs --pages FILE [--link-file FILE | --state FILE] [--netrc-file FILE] [--base ORIGIN] [--from DIR]
//          [--widths 1440,390] [--time-zone IANA] [--per-minute N] [--timeout SECONDS] [--out DIR [--shots]] [--save-state FILE]
// A fresh deployment that sends the sign-in or a page asked for to its one-time setup route (/setup, "Finish setup";
// first-run.mjs beside it) is the owner's: the walk never ticks its confirm or presses it, prints `first-run setup on /setup
// is the owner's: not pressed ...` once and counts it a fail.
// --time-zone (the hand-over's, America/New_York) is the browser's time zone, so dates and times read as the owner reads
// them; without it the computer's.
// --netrc-file FILE (0600, the file curl reads with the same flag) signs in to pages behind HTTP basic auth (a mail
// catcher's inbox): its `machine <host> login <user> password <password>` entry for the base's host, else its
// `default` entry, goes to the base's origin only, when a page there asks for it, and is never printed.
// FILE: one page per line, `<path or address> | <text the page must show> | …`; lines starting with # are skipped.
// `absent "<text>"` checks visible text and requires text that identifies the ready view on the same line.
// `link "<name>" to "<destination>"` checks each visible link with that exact accessible name without following it.
// Both use the current region. `in element "footer"` scopes all checks and presses to a visible HTML tag.
// A relative destination resolves against the page address.
// An item `press <role> "<name>"` (button "Menu", link "Team", tab "Members") presses the visible control with that
// role and exact accessible name once the page has settled; presses go in the line's order, before its texts are read.
// `press summary "<name>"` opens every visible <details> whose <summary> reads exactly <name> (one already open stays
// open), once one shows (waited for up to --timeout, as a role press waits for its control): a summary has no role the
// other presses can name. `press text "<name>"` presses the first visible element whose
// text is exactly <name>, for a control with no role at all (an <a> with no href, a clickable <div>). A control not found
// is printed with the roles its name has on the page, if any, with the visible controls and form fields (a dropdown is a
// combobox) whose accessible name starts with it, in any case, each as its role and full name, and with a note when the
// page shows <name> as text that is no control, so the line can name the right one. A press after an `in <role>` item
// (below) is looked for only in the visible regions that item names (a person's card: in article "Rowan Example" |
// press summary "Contact methods"), and one ending ` #<n>` takes the nth visible match, in the page's order (two
// controls both named "Edit Checkout errors"); a summary press with ` #<n>` opens that panel alone.
// An item `in <role>` or `in <role> "<name>"` (in banner, in navigation "Main") scopes the texts after it, up to the
// next such item, to the visible regions with that role (and that exact accessible name): a text passes when one of
// them shows it. Texts before the first one are looked for on the whole page. A region not on the page fails its line
// and is printed with the regions the page has, and each text missing in its region that the page shows elsewhere is
// printed with the regions that show it (`in banner: "Main-only text" shown in main`, or `shown on the whole page
// only`), so an exploration line naming a region the page lacks (in tooltip) finds where each text is.
// An item `in order` makes the texts after it, up to the next `in` item, pass only together and in that order, in the
// page or in the region the last `in <role>` named: a list's order, or a figure bound to its row by naming the rows in
// turn, label then figure. A group not in that order fails all its texts and prints the first one out of place.
// Each group is read from the top of its page or region, apart from any other group, each text after the end of the
// one before it: a text the page shows once is named once in a group.
// A line's texts are looked for in what a person sees: the page's text, the text of every open shadow root (a chat
// widget renders in one), the values shown in visible fields, the chosen option of a dropdown (its other options
// are not seen) and each visible checkbox's, radio's or switch's state as its name and ": on" or ": off" (a box hidden
// behind its visible label counts). Never a password field's value.
// --out DIR keeps each page's text (and with --shots its screenshot) 0600 in DIR, named by the width and the pages file's
// line, `1440-L7.txt`, never by a path or pressed text, which can carry a record's name; a value of a link's shape (a URL
// carrying a value in its query or fragment: an invitation link a page shows in a field) is saved as [LINK].
// The waits are functions: Playwright evaluates a string predicate again on every poll, which a page whose
// Content-Security-Policy has no 'unsafe-eval' refuses (EvalError), so a string wait would end at once.
// A change to this file passes fixtures/try.mjs, at 1440 and 390, before the pack takes it.
// Run it from your own folder, where `npm install playwright` put Playwright, or give --from the folder of the seed's own test package (its pinned @playwright/test or playwright). Exits 1 when a page misses a text, or a
// control or region it names is not found.
import { createRequire } from 'node:module';
import { chmodSync, existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { firstRun } from './first-run.mjs';
import { throughProxy } from './proof-step.mjs';

const a = {}; const argv = process.argv.slice(2);
for (let i = 0; i < argv.length; i++) a[argv[i].replace(/^--/, '')] = argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[++i] : true;
const pw = (() => {   // Playwright as --from's folder holds it: playwright, else the seed's own @playwright/test. With no --from: this folder, else the first seed folder (or its test package folder) the company set up that holds it
  const find = from => { const req = createRequire(join(from, 'walk.cjs'));
    for (const n of ['playwright', '@playwright/test']) try { return { ...req(n), name: n, from, version: req(`${n}/package.json`).version }; } catch {} };
  const kids = d => { try { return readdirSync(d, { withFileTypes: true }).filter(e => e.isDirectory() && e.name !== 'node_modules' && !e.name.startsWith('.')).map(e => join(d, e.name)); } catch { return []; } };
  const cwd = process.cwd(), roots = [...new Set([cwd, resolve(import.meta.dirname, '..', '..')])];
  const seeds = a.from ? [] : roots.flatMap(kids).flatMap(d => [d, ...kids(d).filter(k => existsSync(join(k, 'package.json')))]);
  const from = resolve(a.from || cwd), got = [from, ...seeds].map(find).find(Boolean);
  if (got) return got;
  console.error(`no playwright or @playwright/test resolves from ${from}${a.from ? '' : ' or any seed folder under it'}: run \`node ${process.argv[1]} ${argv.join(' ')} --from <the folder of the seed's test package>\`, or install its pinned version in ${from}`); process.exit(2); })();
const { chromium } = pw;
if (a.preflight) {   // the browser preflight: no browser starts, so it runs inside any sandbox; the same resolution as the walk
  const exe = chromium.executablePath(), ok = existsSync(exe);
  console.log(`${pw.name} ${pw.version} from ${pw.from}; chromium ${exe.split('/').slice(-3).join('/')} ${ok ? 'present' : 'missing'}`);
  process.exit(ok ? 0 : 2); }
if (process.env.CODEX_SANDBOX === 'seatbelt') { console.error(`no browser started: inside the Codex sandbox it dies at start-up; run this same command as its escalated command (check-access, "Asking through your agent")`); process.exit(3); }
const locked = f => { if (statSync(f).mode & 0o077) { console.error(`${f} must be 0600`); process.exit(2); } return readFileSync(f, 'utf8'); };
const link = a['link-file'] ? locked(a['link-file']).split(/\s+/).find(w => /^https?:\/\//.test(w)) : null;
const base = a.base || (link && new URL(link).origin);
if (!a.pages || !base || (a['link-file'] && !link)) { console.error('usage: walk.mjs --pages FILE [--link-file FILE | --state FILE] [--netrc-file FILE] [--base ORIGIN] (no link found, or no origin)'); process.exit(2); }
const netrc = (text, host) => {   // its entry for host, else `default`: words split on white space, as curl reads them
  const w = text.split(/\s+/), all = [];
  for (let i = 0; i < w.length; i++)
    if (w[i] === 'machine' || w[i] === 'default') all.push({ host: w[i] === 'default' ? null : w[++i] });
    else if ((w[i] === 'login' || w[i] === 'password') && all.length) all[all.length - 1][w[i]] = w[++i];
  const e = all.find(e => e.host === host) || all.find(e => e.host === null);
  return e?.login && e.password ? { username: e.login, password: e.password } : null; };
const basic = a['netrc-file'] ? netrc(locked(a['netrc-file']), new URL(base).hostname) : null;
if (a['netrc-file'] && !basic) { console.error(`${a['netrc-file']}: no login and password for ${new URL(base).hostname}`); process.exit(2); }
const press = /^press ([a-z]+) "(.+)"(?: #([1-9][0-9]*))?$/, roles = ['button', 'link', 'tab', 'menuitem', 'option', 'checkbox', 'radio', 'switch', 'treeitem', 'summary',
  'combobox', 'listbox', 'textbox', 'searchbox', 'spinbutton', 'slider'];   // the hint's roles: controls, then form fields
const within = new RegExp(`^in (${['alert', 'alertdialog', 'application', 'article', 'banner', 'cell', 'complementary', 'contentinfo', 'dialog',
  'document', 'feed', 'figure', 'form', 'grid', 'gridcell', 'group', 'heading', 'list', 'listbox', 'listitem', 'log', 'main', 'marquee', 'menu',
  'menubar', 'navigation', 'note', 'region', 'row', 'rowgroup', 'search', 'status', 'table', 'tablist', 'tabpanel', 'timer', 'toolbar', 'tooltip',
  'tree', 'treegrid'].join('|')})(?: "(.+)")?$`);   // the roles a region can be named by
const pages = readFileSync(a.pages, 'utf8').split('\n').map((l, i) => [i + 1, l.trim()]).filter(([, l]) => l && !l.startsWith('#'))
  .map(([line, l]) => { const [path, ...items] = l.split('|').map(s => s.trim()); const controls = [], want = [], regions = [], orders = [], absences = [], links = [];
    let into = want, scope = null, group = null;
    for (const t of items.filter(Boolean)) {   // a text goes to the page, or to the region of the last `in` item before it
      const absence = t.match(/^absent "(.+)"$/);
      const linkCheck = t.match(/^link "(.+)" to "(.+)"$/);
      const element = t.match(/^in element "([a-z][a-z0-9-]*)"$/);
      if (press.test(t)) { const [, role, name, n] = t.match(press); controls.push([role, name, Number(n || 0), scope]); }   // scope: the last `in` item before it
      else if (absence) absences.push({ text: absence[1], scope });
      else if (linkCheck) links.push({ name: linkCheck[1], destination: linkCheck[2], scope });
      else if (t === 'in order') orders.push({ scope, texts: group = [] });   // its texts also count where they are
      else if (element || within.test(t)) {
        const [, role, name] = t.match(within) ?? [];
        regions.push(scope = { role, name, tag: element?.[1], label: t.slice(3), want: into = [] });
        group = null;
      }
      else { into.push(t); if (group) group.push(t); }
    }
    return { line, path, controls, want, regions, orders, absences, links }; });
const keep = (file, data) => { writeFileSync(file, data, { mode: 0o600 }); chmodSync(file, 0o600); };
const unlinked = s => s.replace(/https?:\/\/\S*?[?#&][^\s=&#]+=[^\s[&#]\S*/g, '[LINK]');   // a link carrying a value, never [REDACTED]
const at = u => { const x = new URL(u); return !/^https?:$/.test(x.protocol) ? '(no page)' : (x.origin === new URL(base).origin ? '' : x.origin) + x.pathname; };
const hide = s => link ? s.split(link).join('(the link)') : s;   // a name printed from the page never carries the link
// What a person sees in els (the whole page when null), run in the page; given texts, whether it shows every one.
// Self-contained: Playwright sends its source.
const seen = ({ els, want }) => {
  const shown = e => e.checkVisibility({ visibilityProperty: true }), parts = [];
  const matching = (root, selector) => [
    ...(root.matches?.(selector) ? [root] : []),
    ...root.querySelectorAll(selector),
  ];
  for (const top of els || [document]) {
    const roots = top.shadowRoot ? [top, top.shadowRoot] : [top];
    for (let i = 0; i < roots.length; i++) for (const e of roots[i].querySelectorAll('*')) if (e.shadowRoot) roots.push(e.shadowRoot);
    for (const root of roots) {
      if (root instanceof ShadowRoot && !shown(root.host)) continue;
      let text = root === document ? document.body?.innerText ?? '' : !(root instanceof ShadowRoot) ? root.innerText
        : [...root.childNodes].map(n => n.nodeType === 3 ? n.textContent : n.nodeType === 1 && getComputedStyle(n).display !== 'none' ? n.innerText : '').join('\n');
      let from = 0;
      for (const s of matching(root, 'select')) {   // a dropdown shows its chosen option; innerText lists them all
        if (s.multiple || s.size > 1 || !shown(s)) continue;
        const list = s.innerText, chosen = [...s.selectedOptions].map(o => o.text).join('\n'), i = list ? text.indexOf(list, from) : -1;
        if (i < 0) { parts.push(chosen); continue; }
        text = text.slice(0, i) + chosen + text.slice(i + list.length); from = i + chosen.length;
      }
      parts.push(text);
      for (const f of matching(root, 'input, textarea'))   // never a password: its type is not on this list
        if (f.value && shown(f) && (f.tagName === 'TEXTAREA' || ['text', 'email', 'tel', 'url', 'number', 'search', 'date', 'time', 'datetime-local', 'month', 'week', 'submit', 'button', 'reset'].includes(f.type))) parts.push(f.value);
      for (const c of matching(root, 'input[type=checkbox], input[type=radio], [role=checkbox], [role=radio], [role=switch]')) {   // its state, never its value
        const box = c.tagName === 'INPUT', labels = box ? [...(c.labels || [])] : [], byId = id => ((root.getElementById ? root : document).getElementById(id)?.innerText ?? '');
        const name = (c.getAttribute('aria-label') || (c.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean).map(byId).join(' ')
          || (box ? labels.map(l => l.innerText).join(' ') : c.innerText) || c.title || '').replace(/\s+/g, ' ').trim();
        if (name && (shown(c) || labels.some(shown))) parts.push(`${name}: ${(box ? c.checked : c.getAttribute('aria-checked') === 'true') ? 'on' : 'off'}`);
      }
    }
  }
  const text = parts.join('\n');
  return want ? want.every(t => text.includes(t)) : text;
};

const net = throughProxy();   // the computer's HTTPS_PROXY, which Chromium does not read by itself (proof-step.mjs)
const browser = await chromium.launch({ headless: true, args: ['--use-mock-keychain', '--password-store=basic'], ...net.launch });
const ctx = await browser.newContext({ ...net.context, ...(a.state ? { storageState: JSON.parse(locked(a.state)) } : {}),
  ...(a['time-zone'] ? { timezoneId: a['time-zone'] } : {}),
  ...(basic ? { httpCredentials: { ...basic, origin: new URL(base).origin } } : {}) });   // basic auth: the base's origin only
const page = await ctx.newPage();
let minute = 0, used = 0, n429 = 0, n5xx = 0, failed = 0;
page.on('request', () => { const m = Math.floor(Date.now() / 60000); if (m !== minute) { minute = m; used = 0; } used++; });
page.on('response', r => { if (r.status() === 429) n429++; else if (r.status() >= 500) n5xx++; });
const pace = async () => { const cap = Number(a['per-minute'] || 0); if (cap && used >= cap && Math.floor(Date.now() / 60000) === minute) await page.waitForTimeout(60500 - (Date.now() % 60000)); };
let reportedSetup = false;
const timeout = 1000 * Number(a.timeout || 15), widths = String(a.widths || '1440,390').split(',').map(Number);
const firstRunHere = asked => {
  const r = firstRun(page, { asked });
  if (r && !reportedSetup) { reportedSetup = true; console.log(r.said); failed++; }
  return Boolean(r);
};
const open = async path => { try { return (await page.goto(new URL(path, base).href, { waitUntil: 'load', timeout: 60000 }))?.status() ?? '-'; } catch (e) { return `error(${e.name})`; } };
const named = (r, name, root = page) => root.getByRole(r, { name, exact: true }).filter({ visible: true });
const region = scope => {
  if (!scope) return page;
  const matches = scope.tag ? page.locator(scope.tag) : page.getByRole(scope.role, scope.name ? { name: scope.name, exact: true } : {});
  return matches.filter({ visible: true });
};
const summaries = async (name, root = page) => { const out = [];   // the visible disclosure summaries that read exactly name
  for (const s of await root.locator('details > summary').filter({ visible: true }).elementHandles())
    if (await s.evaluate((e, n) => e === e.parentElement.querySelector(':scope > summary') && e.innerText.replace(/\s+/g, ' ').trim() === n, name)) out.push(s);
    else await s.dispose();
  return out; };
const isOpen = s => s.evaluate(e => e.parentElement.open).catch(() => false);
const roleless = name => page.evaluate(n => [...document.body.querySelectorAll('*')].some(e => e.checkVisibility({ visibilityProperty: true })
  && e.innerText?.replace(/\s+/g, ' ').trim() === n && ![...e.children].some(c => c.innerText?.replace(/\s+/g, ' ').trim() === n)
  && !e.closest('a[href], button, input, select, textarea, summary, label, [role], [contenteditable]')), name).catch(() => false);   // shown as text that is no control
const nameOf = async l => {   // a control's or region's role and accessible name as Playwright computes them: its aria snapshot's first line
  const m = (await l.ariaSnapshot({ timeout: 5000 }).catch(() => '')).match(/^- ([a-z]+)(?: "((?:[^"\\]|\\.)*)")?/);
  if (!m) return '';
  let n = m[2]; try { if (n !== undefined) n = JSON.parse(`"${n}"`); } catch {}
  return hide(n === undefined ? m[1] : `${m[1]} "${n}"`); };
const starting = async (role, name) => {   // the visible controls whose accessible name starts with name, in any case
  const re = new RegExp('^' + name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'i'), out = []; let more = 0;
  const add = n => { if (!n) return; if (out.length < 10) out.push(n); else more++; };
  for (const r of new Set([role, ...roles]))
    if (r === 'summary') {
      for (const s of await page.locator('details > summary').filter({ visible: true }).all().catch(() => [])) {
        const t = await s.evaluate(e => e === e.parentElement.querySelector(':scope > summary') ? e.innerText.replace(/\s+/g, ' ').trim() : '').catch(() => '');
        if (t && re.test(t)) add(hide(`summary "${t}"`));
      }
    } else for (const h of await page.getByRole(r, { name: re }).filter({ visible: true }).all().catch(() => [])) add(await nameOf(h));
  return out.length ? `; names starting with it: ${out.join(', ')}${more ? `, and ${more} more` : ''}` : ''; };
const landmarks = ['banner', 'navigation', 'main', 'contentinfo', 'complementary', 'region', 'search', 'form', 'dialog'];
const present = async role => {   // the visible regions with that role, else the landmark roles the page has
  const here = await page.getByRole(role).filter({ visible: true }).all().catch(() => []);
  if (here.length) return ` (on the page: ${(await Promise.all(here.slice(0, 10).map(nameOf))).filter(Boolean).join(', ')}${here.length > 10 ? `, and ${here.length - 10} more` : ''})`;
  const has = [];
  for (const r of landmarks)
    if (await page.getByRole(r).filter({ visible: true }).count().catch(() => 0)) has.push(r);
  return has.length ? ` (regions on the page: ${has.join(', ')})` : ''; };
const holding = async t => { const out = [];   // the landmark roles whose visible regions show t
  for (const r of landmarks) {
    const els = await page.getByRole(r).filter({ visible: true }).elementHandles().catch(() => []);
    if (els.length && await page.evaluate(seen, { els, want: [t] }).catch(() => false)) out.push(r);
  }
  return out; };
try {
  if (link) {
    try {
      const linkPath = new URL(link).pathname;
      await pace(); await page.goto(link, { waitUntil: 'load', timeout: 60000 });
      await page.waitForLoadState('networkidle', { timeout }).catch(() => {});
      const form = page.locator('form[method="post" i]');   // still on the link's page: a confirm step, press its one button
      if (!firstRunHere(null) && new URL(page.url()).pathname === linkPath && await form.count() === 1) {
        const confirm = await form.locator('button, input[type="submit"]').first().elementHandle({ timeout });
        try {
          if (!firstRunHere(null)) {
            await confirm.click({ trial: true, timeout });
            if (!firstRunHere(null)) {
              await Promise.all([page.waitForURL(u => u.pathname !== linkPath, { timeout: 60000 }), confirm.click({ timeout })]);
              await page.waitForLoadState('networkidle', { timeout }).catch(() => {});
            }
          }
        } finally {
          await confirm.dispose();
        }
      }
      if (!firstRunHere(null)) {
        console.log(`signed in: landed ${at(page.url())} "${await page.title().catch(() => '')}"`);
        if (a['save-state']) keep(a['save-state'], JSON.stringify(await ctx.storageState()));
      }
    } catch (e) { console.log(`sign-in failed (${e.name}) on ${at(page.url())} "${await page.title().catch(() => '')}"`); failed++; }
  }
  if (a.out) mkdirSync(a.out, { recursive: true, mode: 0o700 });
  for (const width of widths) {
    await page.setViewportSize({ width, height: width < 600 ? 844 : 900 });
    walkLines: for (const { line, path, controls, want, regions, orders, absences, links } of pages) {
      await pace(); const b429 = n429, b5xx = n5xx; let status, unopened = 0;
      status = await open(path);
      const asked = new URL(path, base).pathname;
      if (firstRunHere(controls.length ? null : asked)) continue;
      if (controls.length) await page.waitForLoadState('networkidle', { timeout: 5000 }).catch(() => {});   // a control pressed before the page's script wires it does nothing
      for (const [role, name, nth, scope] of controls) {
        await pace();
        if (firstRunHere(null)) continue walkLines;
        let opened, panels = '', count = 0; const root = region(scope);
        if (role === 'summary') {   // open each closed one (or the nth alone), once one shows (up to --timeout); pass only when every one pressed is open
          const until = Date.now() + timeout;
          let found;
          do {
            if (firstRunHere(null)) continue walkLines;
            found = await summaries(name, root).catch(() => []);
            const remaining = until - Date.now();
            if (found.length || remaining <= 0) break;
            await new Promise(resolve => setTimeout(resolve, Math.min(100, remaining)));
          } while (true);
          const pick = nth ? found.slice(nth - 1, nth) : found; count = found.length;
          for (const s of pick) if (!await isOpen(s)) await s.click({ timeout }).catch(() => {});
          const open = (await Promise.all(pick.map(isOpen))).filter(Boolean).length;
          opened = pick.length > 0 && open === pick.length;
          if (!nth && (found.length > 1 || (found.length && !opened))) panels = ` (${open} of ${found.length} panels open)`;
        } else {
          const all = role === 'text' ? root.getByText(name, { exact: true }).filter({ visible: true }) : named(role, name, root);
          const control = all.nth(Math.max(nth, 1) - 1);
          const until = Date.now() + timeout;
          opened = false;
          do {
            // Pin the click to this element. Retry only when the same document replaced it.
            const target = await control.elementHandle({ timeout: Math.max(1, until - Date.now()) }).catch(() => null);
            try {
              if (firstRunHere(null)) continue walkLines;
              if (!target) break;
              const ready = await target.click({ trial: true, timeout: Math.max(1, until - Date.now()) }).then(() => true, () => false);
              if (firstRunHere(null)) continue walkLines;
              if (ready) {
                opened = await target.click({ timeout: Math.max(1, until - Date.now()) }).then(() => true, () => false);
                break;
              }
              if (!await target.evaluate(el => !el.isConnected).catch(() => false)) break;
            } finally {
              await target?.dispose();
            }
          } while (Date.now() < until);
          if (!opened) count = await all.count().catch(() => 0);
        }
        const beyond = !opened && nth > 0 && count > 0 && nth > count;   // the control is there, fewer times than #<n>
        const as = opened || beyond ? [] : (await Promise.all(roles.filter(r => r !== role).map(async r =>
          (r === 'summary' ? (await summaries(name).catch(() => [])).length : await named(r, name).count().catch(() => 0)) ? r : ''))).filter(Boolean);
        if (!opened) unopened++;
        const plain = opened || beyond || role === 'text' ? '' : await roleless(name) ? `; shown as text with no role: press text "${name}"` : '';
        console.log(`${width} ${path} press ${role} "${name}"${nth ? ` #${nth}` : ''}${scope ? ` in ${scope.label}` : ''}: ${opened ? 'opened'
          : beyond ? `not found (${count} visible)` : `not found${as.length ? ` (on the page as ${as.join(', ')})` : ''}`}${panels}${opened || beyond ? '' : await starting(role, name)}${plain}`);
      }
      const all = [...want, ...regions.flatMap(r => r.want)];
      await page.waitForFunction(seen, { els: null, want: all }, { timeout }).catch(() => {});
      await page.waitForLoadState('networkidle', { timeout: 5000 }).catch(() => {});
      const linkChecks = links.map(check => {
        const { name, scope } = check;
        const namedLinks = named('link', name);
        const root = region(scope);
        const matches = scope ? named('link', name, root).or(root.and(namedLinks)) : namedLinks;
        return { ...check, matches };
      });
      await Promise.all(linkChecks.map(({ matches }) => matches.first().waitFor({ state: 'visible', timeout }).catch(() => {})));
      if (firstRunHere(asked)) continue;
      if ((links.length || absences.length) && typeof status === 'number') {
        // A click or a delayed navigation can replace the page while the walker waits for its checks.
        status = await page.evaluate(() => performance.getEntriesByType('navigation')[0]?.responseStatus ?? 0).catch(() => 0);
      }
      const okStatus = typeof status === 'number' && status >= 200 && status < 300;
      let unmet = 0;
      for (const { name, destination, scope, matches } of linkChecks) {
        const correct = okStatus && await matches.evaluateAll((elements, expected) => {
          const target = new URL(expected, location.href).href;
          return elements.length > 0 && elements.every(el => el.matches('a[href], area[href]') &&
            new URL(el.getAttribute('href'), el.baseURI).href === target);
        }, destination).catch(() => false);
        if (!correct) {
          unmet++;
          console.log(`${width} ${path} link "${unlinked(hide(name))}"${scope ? ` in ${scope.label}` : ''}: expected destination not found`);
        }
      }
      const text = await page.evaluate(seen, { els: null, want: null }).catch(() => '');
      const missing = want.filter(t => !text.includes(t));
      let inside = '', absent = 0;   // inside: each region's text, kept with the page's by --out
      for (const r of regions) {
        const els = await region(r).elementHandles().catch(() => []);
        r.shows = els.length ? await page.evaluate(seen, { els, want: null }).catch(() => null) : null;
        const shows = r.shows ?? '';
        r.missing = r.want.filter(t => !shows.includes(t)); inside += `\n\n# in ${r.label}\n${shows}`;
        if (!els.length) { absent++; console.log(`${width} ${path} in ${r.label}: none visible${r.role ? await present(r.role) : ''}`); }
      }
      const lost = regions.reduce((n, r) => n + r.missing.length, 0);
      for (const { text: unwanted, scope } of absences) {
        const visible = scope ? scope.shows : text;
        const reason = !okStatus || !text.trim() || visible === null ? 'page or region unreadable'
          : visible.includes(unwanted) ? 'text shown'
          : !all.length ? 'ready-view text required'
          : missing.length || lost ? 'ready-view text missing' : '';
        if (!reason) continue;
        unmet++;
        console.log(`${width} ${path} absent "${unlinked(hide(unwanted))}"${scope ? ` in ${scope.label}` : ''}: ${reason}`);
      }
      for (const r of regions) for (const t of r.missing) if (text.includes(t)) {   // missing there, shown elsewhere: where
        const where = await holding(t);
        console.log(`${width} ${path} in ${r.label}: ${JSON.stringify(t)} shown ${where.length ? `in ${where.join(', ')}` : 'on the whole page only'}`);
      }
      let jumbled = 0;   // texts found, in a group not shown in its order
      for (const o of orders) {
        const where = o.scope ? o.scope.shows || '' : text; let from = 0, out = null;
        for (const t of o.texts) { const i = where.indexOf(t, from); if (i < 0) { out = t; break; } from = i + t.length; }
        if (out === null) continue;
        jumbled += o.texts.filter(t => where.includes(t)).length;
        if (o.texts.every(t => where.includes(t))) console.log(`${width} ${path} in order${o.scope ? ` in ${o.scope.label}` : ''}: not in that order (first out of place: ${JSON.stringify(out)})`);
      }
      const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth).catch(() => false);
      const total = all.length + links.length + absences.length;
      if (missing.length || lost || jumbled || absent || unopened || unmet || String(status).startsWith('error')) failed++;
      console.log(`${width} ${path} -> ${status} ${at(page.url())} "${await page.title().catch(() => '')}" chars=${text.length} found=${total - missing.length - lost - jumbled - unmet}/${total}${missing.length ? ` missing=${JSON.stringify(missing)}` : ''}${regions.map(r => r.missing.length ? ` missing in ${r.label}=${JSON.stringify(r.missing)}` : '').join('')} sideways=${wide ? 'yes' : 'no'} 429=${n429 - b429} 5xx=${n5xx - b5xx}`);
      if (a.out) {
        const name = join(a.out, `${width}-L${line}`);
        keep(`${name}.txt`, unlinked(text + inside));
        if (a.shots) { await page.screenshot({ path: `${name}.png`, fullPage: true }); chmodSync(`${name}.png`, 0o600); }
      }
    }
  }
} catch (e) { const w = String(e.message).match(/waiting for ([^\n]+)/)?.[1]; console.log(`walk stopped (${e.name}) at width ${page.viewportSize()?.width} on ${at(page.url())} "${await page.title().catch(() => '')}"${w ? ` awaited ${w.replace(/https?:\/\/[^\s'")]+/g, u => u.split(/[?#]/)[0]).slice(0, 200)}` : ''}`); failed++; } finally { await browser.close(); }
console.log(`pages ${pages.length} at ${widths.join(' and ')}, failed ${failed}, 429 ${n429}, 5xx ${n5xx}`);
process.exitCode = failed ? 1 : 0;
