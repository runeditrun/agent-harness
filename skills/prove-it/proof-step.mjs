// The step wrapper for a browser script of your own (only where no walk fits: a sign-in read from mail, a local view of a
// form the seed's own test harness or `rer dev` serves). Copy it to .rer/walk/ beside walk.mjs and import it:
// `import { proofSteps } from './proof-step.mjs'` (`'../walk/proof-step.mjs'` from a local script at .rer/local/<name>.mjs).
//
//   const step = proofSteps(page);                           // after the page exists; screenshots go to .rer/fail/
//   await step('owner workspace', page.getByRole('heading', { name: 'Workspace' }),
//     () => page.getByRole('heading', { name: 'Workspace' }).waitFor({ timeout: 15000 }));
//
// step(what, awaited, fn): fn is the step; awaited is the locator (or the text or url, as a string) it waits for, so
// the failure line can name it; leave awaited out (step(what, fn)) to take the locator from the error's own call log.
// A step that passes prints `ok <what>`. One that fails prints one line and exits 1:
//   FAILED <what> at width <w> (<ErrorName>): <the assertion, trimmed and redacted> | on <origin><path> "<title>"
//   headings [...] awaited <locator> screenshot <absolute path of a 0600 png>
// so a screen that was renamed (the page is where it should be, the heading differs) reads differently at a glance from
// a redirect that never landed (the path is another page). The address is its origin and path only, never its query or
// fragment (a sign-in link lives there); headings are page chrome, never record names; the shot is 0600 and is kept
// only of pages that hold no customer's data. A step that opens a sign-in link or reveals a key should not echo the
// error's message: pass `{ quiet: true }` as the fourth argument and only its name is printed (`AGENTS.md`, "Locked files"),
// with Playwright's own kind where it is one ("strict mode violation: <your locator> resolved to 2 elements", "Timeout
// 8000ms exceeded"), which names your script's locator and never the page's text. Mail read from a recorder is two steps,
// its row and then its message view (prove-it, "a browser script of your own"), so a mail that never came reads apart
// from one that came and was read wrong.
// A local form view is the same: after the harness or `rer dev` is up, `step('turnovers open', () => page.goto(origin + '/app/turnovers'))`,
// `step('TEST Cabin opens', () => summary.click())`, then `step('turnover form shows Check-out', checkOut, () => checkOut.waitFor())`,
// never one `try`/`catch` around the lot that prints `error.name`. A failed step exits the process, so a server of your own
// is not stopped by a `finally` after it: an in-process harness dies with the script, `rer dev --stop` goes after the command.
// Call `assert` without a message of your own: a custom message replaces the two values it would show.
//
// A step that waits for a response the action triggers (a form's POST, a request the click makes) uses afterResponse, never
// a `const r = page.waitForResponse(..)` held across the click: if the click throws, that wait is left pending and, when the
// page or browser closes, rejects with nobody listening and ends the script ("Target page, context or browser has been closed").
//   const sent = await step('sign-in mail requested', 'response to POST /auth/magic-link',
//     () => afterResponse(page, r => r.url().endsWith('/auth/magic-link'), () => button.click({ timeout: 5000 })));
// The wait is created before the action and both are awaited together (Promise.all), so a failure of either is caught by
// the step and the other is never left unobserved; pass the pattern as `awaited` so the failure line names it.
//
// A form submit that navigates must settle before the next page.goto in the same page: submit.click() resolves while the
// POST and redirect are still in flight, so an immediate page.goto(...) aborts with net::ERR_ABORTED. Await the click and
// navigation together, then wait for the load state, before opening the next path:
//   await Promise.all([page.waitForURL(u => u.pathname !== fromPath, { timeout: 15000 }), submit.click()]);
//   await page.waitForLoadState('load');   // when a submit reloads/redirects to the same path, use page.waitForEvent('load', { timeout: 15000 }) instead of waitForURL
import { chmodSync, mkdirSync } from 'node:fs';
import { join, resolve } from 'node:path';

const say = m => String(m).split(/\n\s*Call log:/)[0].split('\n').map(l => l.trim()).filter(Boolean).slice(0, 4).join(' / ')
  .replace(/https?:\/\/[^\s'")]+/g, u => u.split(/[?#]/)[0]).replace(/[\w.+-]+@[\w-]+\.[\w.-]+/g, '[email]')
  .replace(/\b[\w-]{24,}\b/g, '[token]').replace(/(cookie|authorization)[:=]\s*\S.*/gi, '$1 [redacted]').slice(0, 300);

export const afterResponse = (page, match, action, { timeout = 15000 } = {}) =>
  Promise.all([page.waitForResponse(match, { timeout }), action()]).then(([response]) => response);

export const proofSteps = (page, { dir = '.rer/fail' } = {}) => async (what, awaited, fn, { quiet = false } = {}) => {
  if (typeof awaited === 'function') { fn = awaited; awaited = undefined; }
  try { const result = await fn(); console.log(`ok ${what}`); return result; }
  catch (e) {
    const width = page.viewportSize()?.width ?? 'unknown', url = (() => { try { const u = new URL(page.url()); return u.origin === 'null' ? u.protocol : u.origin + u.pathname; } catch { return '(no page)'; } })();
    const title = await page.title().catch(() => ''), headings = await page.locator('h1, h2').evaluateAll(a => a.slice(0, 3).map(x => x.innerText.trim().slice(0, 60))).catch(() => []);
    const call = String(e.message).match(/waiting for ([^\n]+)/)?.[1] ?? String(e.message).match(/^\s*Locator:\s*([^\n]+)/m)?.[1];
    const waited = say(awaited !== undefined ? String(awaited) : call ?? 'nothing named');
    let shot = 'none';
    try { mkdirSync(dir, { recursive: true, mode: 0o700 }); shot = resolve(join(dir, `${what.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) || 'step'}-${width}.png`)); await page.screenshot({ path: shot }); chmodSync(shot, 0o600); } catch { shot = 'not saved'; }
    const kind = String(e.message).match(/^[\w.]+: (?:Error: )?(strict mode violation: .*? resolved to \d+ elements|Timeout \d+ms exceeded)/)?.[1];
    console.log(`FAILED ${what} at width ${width} (${e.name})${quiet ? (kind ? `: ${say(kind)}` : '') : `: ${say(e.message)}`} | on ${url} "${title}" headings ${JSON.stringify(headings)} awaited ${waited} screenshot ${shot}`);
    process.exit(1);
  }
};
