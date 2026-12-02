// Try a change to the shared walk, or to the test form, on these fixture pages before the pack takes it (skills/prove-it,
// "The walk script").
// usage: node try.mjs [WALK [FORM]]   run from the folder where Playwright is installed, as for walk.mjs; WALK is the walk
//        to try (default: ../walk.mjs, the pack's own) and FORM the test form (default: test-form.mjs beside WALK).
// It serves the pages in this folder on 127.0.0.1, on a free port, under a strict Content-Security-Policy (scripts
// only from the page's own origin, no 'unsafe-eval'), runs WALK on must-find.txt and must-miss.txt at 1440 and 390,
// both at once (a text is waited for up to 5 s in must-find.txt, whose late texts come 1.5 s after load or after a press
// and whose late disclosure 2 s after load, and 3 s in must-miss.txt, whose pages never change), prints everything the
// walk printed, and ends PASS (exit 0) only when:
// - must-find.txt: the walk exits 0, with every line walked at every width;
// - must-miss.txt: every line fails at every width and finds none of its texts (found=0), and the text of each
//   `# prints:` line ends a line the walk prints at every width;
// - neither walk prints the password of its basic-auth sign-in;
// - neither walk requests /help, and the unrelated walks leave setup untouched at either width;
// - must-find.txt's walk, run with --out, saves one text per line and width, each named `<width>-L<line>.txt` alone
//   (never by a path or a pressed control's name, which can carry a record's name), and invite.html's link, a value in
//   a field, only as [LINK], never its token.
// - FORM on form-steps.txt (reveal.html: a key shown beside its own Copy, a test form that takes it by paste; paste.html:
//   the checker's TEST page, opened on a second origin, localhost, given as --page; rows.html: rows whose own controls
//   share one name) exits 0, every item passing at every width, the pasted field holding a value, the form and the TEST
//   page accepting the key and the row's own panel opening; on form-miss.txt it exits 1 and prints each `# prints:` text
//   at every width; neither run prints the fixture's key.
// Both walks run with --time-zone America/New_York (zone.html prints the browser's zone).
// Pages named basic* sit behind HTTP basic auth: basic.html answers only a sign-in this run makes up and writes into
// a 0600 netrc file, given to both walks as --netrc-file; any other basic* page refuses every sign-in, with a 401
// page reading "Unauthorized.". It reads and writes nothing else; at the end it deletes the file and stops the server.
import { execFile } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { basename, dirname, extname, join, normalize, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url)), walk = resolve(process.argv[2] || join(here, '..', 'walk.mjs'));
const form = resolve(process.argv[3] || join(dirname(walk), 'test-form.mjs')), key = 'synthetic-walk-key-0001';   // reveal.js's key
const widths = [1440, 390], types = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8' };
const login = 'synthetic-walk-user', password = `synthetic-walk-${randomBytes(12).toString('hex')}`;
const signedIn = `Basic ${Buffer.from(`${login}:${password}`).toString('base64')}`;
const netrcDir = mkdtempSync(join(tmpdir(), 'try-walk-')), netrc = join(netrcDir, 'netrc'), outDir = join(netrcDir, 'out');
writeFileSync(netrc, `machine 127.0.0.1 login ${login} password ${password}\n`, { mode: 0o600 });
let helpRequests = 0, setupVisits = 0, setupSubmissions = 0;
const unexpectedWrites = {};
const server = createServer(async (req, res) => {
  let file = '', path = '', body = null;
  try { path = decodeURIComponent(new URL(req.url, 'http://127.0.0.1').pathname); } catch {}
  if (path === '/help') helpRequests++;
  if (path === '/other-installation' || path === '/setup/already-moved') {
    const host = path === '/other-installation' ? 'localhost' : '127.0.0.1';
    res.writeHead(302, { Location: `http://${host}:${server.address().port}/wrong-form` });
    return res.end();
  }
  if (path === '/no-document') {
    res.writeHead(204);
    return res.end();
  }
  if (['/wrong-form', '/denied-form', '/foreign-confirm', '/form-before-abort'].includes(path)) {
    if (req.method === 'POST') {
      const destination = path === '/wrong-form' && req.headers.host.startsWith('localhost') ? '/other-installation' : path;
      unexpectedWrites[destination] = (unexpectedWrites[destination] ?? 0) + 1;
      res.writeHead(303, { Location: '/blank.html' });
      return res.end();
    }
    const action = path === '/foreign-confirm' ? ` action="http://localhost:${server.address().port}/foreign-confirm"` : '';
    res.writeHead(path === '/denied-form' ? 403 : 200, { 'Content-Type': 'text/html' });
    return res.end(`<form method="post"${action}><button>Continue</button></form>`);
  }
  if (path === '/setup/moved') {
    res.writeHead(302, { Location: `http://localhost:${server.address().port}/account` });
    return res.end();
  }
  if (path === '/account') {
    res.writeHead(200, { 'Content-Type': 'text/html' });
    return res.end('<form method="post" action="/setup"><button>Finish setup</button></form>');
  }
  // Each bootstrap starts a fresh fixture installation. Reopening setup on a
  // finished installation must show its workspace without another submission.
  const setupState = req.headers.cookie;
  if (path === '/bootstrap') {
    if (req.method === 'POST') {
      res.writeHead(303, { Location: '/setup', 'Set-Cookie': 'install=new; Path=/; HttpOnly' });
      return res.end();
    }
    res.writeHead(200, { 'Content-Type': 'text/html' });
    return res.end('<form method="post"><button>Sign in</button></form>');
  }
  if (path === '/workspace') {
    res.writeHead(setupState === 'install=ready' ? 200 : 403, { 'Content-Type': 'text/html' });
    return res.end(setupState === 'install=ready' ? '<main>Company workspace</main>' : 'Setup incomplete');
  }
  if (path === '/setup' && req.method === 'GET' && setupState === 'install=ready') {
    res.writeHead(303, { Location: '/workspace' });
    return res.end();
  }
  if (path === '/setup' && req.method === 'GET') setupVisits++;
  if (path === '/setup' && req.method === 'POST') {
    setupSubmissions++;
    let body = '';
    for await (const chunk of req) body += chunk;
    if (setupState !== 'install=new' || new URLSearchParams(body).get('ready') !== 'on') {
      res.writeHead(400);
      return res.end('Confirmation missing');
    }
    res.writeHead(303, { Location: '/workspace', 'Set-Cookie': 'install=ready; Path=/; HttpOnly' });
    return res.end();
  }
  file = normalize(join(here, path === '/setup' ? 'setup.html' : path));
  if (basename(file).startsWith('basic') && (basename(file) !== 'basic.html' || req.headers.authorization !== signedIn)) {
    res.writeHead(401, { 'Content-Type': 'text/plain; charset=utf-8', 'WWW-Authenticate': 'Basic realm="fixtures"', 'Cache-Control': 'no-store' });
    return res.end('Unauthorized.');
  }
  if (file.startsWith(here + sep) && types[extname(file)]) try { body = readFileSync(file); } catch {}
  res.writeHead(body && path !== '/unavailable.html' ? 200 : 404, { 'Content-Type': types[extname(file)] || 'text/plain', 'Cache-Control': 'no-store',
    'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'" });
  res.end(body ?? 'not found');
});
await new Promise(ok => server.listen(0, '127.0.0.1', ok));
const base = `http://127.0.0.1:${server.address().port}`;
const setupLink = join(netrcDir, 'setup-link');
const bootstrap = join(netrcDir, 'bootstrap');
writeFileSync(bootstrap, `${base}/bootstrap\n`, { mode: 0o600 });
const sameDocumentSetupLink = join(netrcDir, 'same-document-setup-link');
const foreignConfirmLink = join(netrcDir, 'foreign-confirm-link');
writeFileSync(foreignConfirmLink, `${base}/foreign-confirm\n`, { mode: 0o600 });
writeFileSync(setupLink, `${base}/setup\n`, { mode: 0o600 });
writeFileSync(sameDocumentSetupLink, `${base}/same-document-setup.html\n`, { mode: 0o600 });
const walkOn = (file, seconds, more = []) => new Promise(done => execFile(process.execPath,
  [walk, '--base', base, '--pages', resolve(here, file), '--widths', widths.join(','), '--timeout', String(seconds), '--netrc-file', netrc, '--time-zone', 'America/New_York', ...more],
  { maxBuffer: 1 << 24 }, (e, out, err) => done({ code: e ? (typeof e.code === 'number' ? e.code : 1) : 0, out: out + err })));
const formOn = (file, seconds, more = []) => new Promise(done => execFile(process.execPath,
  [form, '--base', base, '--steps', resolve(here, file), '--widths', widths.join(','), '--timeout', String(seconds), '--page', base.replace('127.0.0.1', 'localhost'), ...more],
  { maxBuffer: 1 << 24 }, (e, out, err) => done({ code: e ? (typeof e.code === 'number' ? e.code : 1) : 0, out: out + err })));
const [find, miss, formFind, formMiss, unexpectedSetup, setupSignIn, sameDocumentSignIn] = await Promise.all([walkOn('must-find.txt', 5, ['--out', outDir]),
  walkOn('must-miss.txt', 3), formOn('form-steps.txt', 5), formOn('form-miss.txt', 3), walkOn('unexpected-setup.txt', 3),
  walkOn('setup-signin.txt', 3, ['--link-file', setupLink]),
  walkOn('setup-signin.txt', 3, ['--link-file', sameDocumentSetupLink])]);
const unexpectedVisits = setupVisits;
const unexpectedForm = await formOn('unexpected-setup.txt', 3);
const delayedForm = await formOn('unexpected-form.txt', 5);
const movedSetup = await Promise.all([walkOn('moved-setup.txt', 3), formOn('moved-setup.txt', 3)]);
const unexpectedSubmissions = setupSubmissions;
const completeSetup = (run, file) => Promise.all(widths.map(width =>
  run(file, 5, ['--link-file', bootstrap, '--widths', String(width)])));
const proofState = widths.map(width => join(netrcDir, `proof-state-${width}.json`));
const finish = await Promise.all(widths.map((width, i) =>
  walkOn('finish-setup.txt', 5, ['--link-file', bootstrap, '--widths', String(width), '--save-state', proofState[i]])));
const walkSubmissions = setupSubmissions - unexpectedSubmissions;
const workspaceProof = join(netrcDir, 'workspace-proof.txt');
writeFileSync(workspaceProof, '/workspace | Company workspace\n');
const savedSessions = await Promise.all(proofState.map(state => walkOn(workspaceProof, 3, ['--state', state])));
const finishForm = await completeSetup(formOn, 'finish-setup-form.txt');
const formSubmissions = setupSubmissions - unexpectedSubmissions - walkSubmissions;
const refusedAction = file => Promise.all([walkOn(file, 3), formOn(file, 3)]);
const otherInstallation = await refusedAction('other-installation.txt');
const movedWithinInstallation = await refusedAction('moved-within-installation.txt');
const movedWithinWrites = unexpectedWrites['/wrong-form'] ?? 0;
const deniedForm = await refusedAction('denied-form.txt');
const foreignConfirm = await Promise.all([
  walkOn('setup-signin.txt', 3, ['--link-file', foreignConfirmLink]),
  formOn('setup-signin.txt', 3, ['--link-file', foreignConfirmLink]),
]);
const escapedTestPage = join(netrcDir, 'escaped-test-page.txt');
writeFileSync(escapedTestPage, `/blank.html | open "//127.0.0.1:${server.address().port}/wrong-form" | press button "Continue"\n`);
const escapedPage = await formOn(escapedTestPage, 3);
const escapedWrites = (unexpectedWrites['/wrong-form'] ?? 0) - movedWithinWrites;
const abortedOpen = await formOn('open-abort.txt', 3, ['--page', base]);
let saved = [];
try { saved = readdirSync(outDir).map(name => ({ name, text: readFileSync(join(outDir, name), 'utf8') })); } catch {}
server.close(); rmSync(netrcDir, { recursive: true, force: true });

let playwright = '?';
try { playwright = createRequire(join(process.cwd(), 'try.cjs'))('playwright-core/package.json').version; } catch {}
const lines = file => readFileSync(join(here, file), 'utf8').split('\n').map(l => l.trim());
const pageLines = file => lines(file).filter(l => l && !l.startsWith('#')).length;
const results = out => out.split('\n').filter(l => / -> .* found=\d+\/\d+ /.test(l));   // one per line per width
const failedCount = out => Number((out.match(/^pages \d+ at .*, failed (\d+),/m) || [])[1]);
const verdict = [], check = (ok, what) => { verdict.push(`${ok ? 'ok  ' : 'FAIL'} ${what}`); return ok; };
const nFind = pageLines('must-find.txt') * widths.length, nMiss = pageLines('must-miss.txt') * widths.length;
const prints = lines('must-miss.txt').filter(l => l.startsWith('# prints: ')).map(l => l.slice('# prints: '.length));
const printed = (text, width, out = miss.out) => out.split('\n').some(l => l.startsWith(`${width} `) && l.endsWith(text));
const tested = out => out.split('\n').filter(l => / -> .* items=\d+ failed=\d+$/.test(l));   // one per test line per width
const nForm = pageLines('form-steps.txt') * widths.length, nFormMiss = pageLines('form-miss.txt') * widths.length;
const formPrints = lines('form-miss.txt').filter(l => l.startsWith('# prints: ')).map(l => l.slice('# prints: '.length));
const ok = [
  check(find.code === 0, `must-find.txt: the walk exits ${find.code} (0 wanted)`),
  check(results(find.out).length === nFind, `must-find.txt: ${results(find.out).length} of ${nFind} line-widths walked`),
  check(results(miss.out).length === nMiss, `must-miss.txt: ${results(miss.out).length} of ${nMiss} line-widths walked`),
  check(failedCount(miss.out) === nMiss, `must-miss.txt: ${failedCount(miss.out)} of ${nMiss} line-widths failed (all wanted)`),
  check(results(miss.out).every(l => / found=0\//.test(l)), `must-miss.txt: ${results(miss.out).filter(l => !/ found=0\//.test(l)).length} line-widths found a text (0 wanted)`),
  ...prints.flatMap(text => widths.map(w => check(printed(text, w), `must-miss.txt at ${w} prints …${text.slice(-70)}`))),
  check(helpRequests === 0, `inspected help link: ${helpRequests} requests (0 wanted)`),
  check(unexpectedSetup.code === 1 && unexpectedSetup.out.includes("unexpected setup page /setup") &&
    widths.every(w => printed('press link "Review account": opened', w, unexpectedSetup.out)), `unexpected-setup.txt: exit ${unexpectedSetup.code}, setup refused after navigation (wanted)`),
  check(setupSignIn.code === 1 && setupSignIn.out.includes("unexpected setup page /setup"),
    `setup-signin.txt: exit ${setupSignIn.code}, setup refused during sign-in (wanted)`),
  check(sameDocumentSignIn.code === 1 && sameDocumentSignIn.out.includes("unexpected setup page /setup"),
    `setup-signin.txt: exit ${sameDocumentSignIn.code}, setup refused when the sign-in page changes route in place (wanted)`),
  check(unexpectedForm.code === 1 && widths.every(w =>
    printed('press link "Review account": opened', w, unexpectedForm.out)) &&
    unexpectedForm.out.includes("unexpected setup page /setup"), 'test form rejects unplanned setup navigation'),
  check(unexpectedVisits === widths.length * 2 + 1, `unexpected setup: ${unexpectedVisits} visits (${widths.length * 2 + 1} wanted)`),
  check(delayedForm.code === 1 && widths.every(w =>
    printed('press button "Finish setup": unexpected setup page /setup; complete setup there and repeat this proof', w, delayedForm.out)),
    'test form rejects a delayed setup redirect at both widths'),
  check(widths.every(w => printed('fill "Company name": unexpected setup page /setup; complete setup there and repeat this proof', w, delayedForm.out)),
    'test form leaves fields untouched when the page becomes setup during the wait'),
  check(movedSetup.every(r => r.code === 1 && r.out.includes('setup redirected outside the requested installation')),
    'walk and form reject a setup track redirected to another installation'),
  check(unexpectedSubmissions === 0, `unexpected setup: ${unexpectedSubmissions} submissions (0 wanted)`),
  check(otherInstallation.every(r => r.code === 1) && !unexpectedWrites['/other-installation'],
    'walk and form send no POST after a cross-origin redirect'),
  check(movedWithinInstallation.every(r => r.code === 1) && movedWithinWrites === 0,
    'walk and form send no POST when setup redirects to an ordinary form'),
  check(deniedForm.every(r => r.code === 1) && !unexpectedWrites['/denied-form'],
    'walk and form send no POST from an HTTP error page'),
  check(foreignConfirm.every(r => r.code === 1) && !unexpectedWrites['/foreign-confirm'],
    'walk and form send no sign-in confirmation to another origin'),
  check(escapedPage.code === 1 && escapedWrites === 0,
    'test form rejects a network-path reference that escapes the declared test origin'),
  check(abortedOpen.code === 1 && !unexpectedWrites['/form-before-abort'],
    'test form sends no POST from the previous page after a navigation aborts'),
  check(finish.every(r => r.code === 0 && results(r.out).length === 2) && walkSubmissions === widths.length,
    `walk completed setup at both widths: ${walkSubmissions} setup POSTs`),
  check(savedSessions.every(r => r.code === 0 && results(r.out).length === widths.length),
    'setup proof saves the completed session for both widths'),
  check(finishForm.every((r, i) => r.code === 0 && tested(r.out).length === 2 &&
    printed('shows "Company workspace": shown', widths[i], r.out)) && formSubmissions === widths.length,
    `test form completed setup at both widths: ${formSubmissions} setup POSTs`),
  check(![find.out, miss.out].some(o => o.includes(password)), `the netrc file's password: in the walks' output ${(find.out + miss.out).split(password).length - 1} times (0 wanted)`),
  check(saved.length === nFind && saved.every(s => /^(1440|390)-L\d+\.txt$/.test(s.name)), `--out: ${saved.length} texts saved (${nFind} wanted), ${saved.filter(s => !/^(1440|390)-L\d+\.txt$/.test(s.name)).length} named by more than width and line (0 wanted)`),
  check(saved.length > 0 && !saved.some(s => s.text.includes('synthetic-walk-invite-0001')) && saved.some(s => s.text.includes('[LINK]')), `--out: invite.html's link token in ${saved.filter(s => s.text.includes('synthetic-walk-invite-0001')).length} saved texts (0 wanted), [LINK] in ${saved.filter(s => s.text.includes('[LINK]')).length} (some wanted)`),
  check(formFind.code === 0, `form-steps.txt: the test form exits ${formFind.code} (0 wanted)`),
  check(tested(formFind.out).length === nForm && tested(formFind.out).every(l => / failed=0$/.test(l)), `form-steps.txt: ${tested(formFind.out).filter(l => / failed=0$/.test(l)).length} of ${nForm} line-widths passed every item`),
  ...widths.flatMap(w => ['holds "Private key": yes', 'shows "Test event accepted": shown', 'holds "DSN": yes', 'shows "Test error accepted": shown', 'shows "Revoked TEST key B": shown'].map(text => check(printed(text, w, formFind.out), `form-steps.txt at ${w} prints …${text}`))),
  check(formMiss.code === 1 && tested(formMiss.out).length === nFormMiss && tested(formMiss.out).every(l => !/ failed=0$/.test(l)), `form-miss.txt: the test form exits ${formMiss.code} (1 wanted), ${tested(formMiss.out).filter(l => !/ failed=0$/.test(l)).length} of ${nFormMiss} line-widths failed (all wanted)`),
  ...formPrints.flatMap(text => widths.map(w => check(printed(text, w, formMiss.out), `form-miss.txt at ${w} prints …${text.slice(-70)}`))),
  check(![find.out, miss.out, formFind.out, formMiss.out].some(o => o.includes(key)), `reveal.js's key: in the output ${[find.out, miss.out, formFind.out, formMiss.out].join('').split(key).length - 1} times (0 wanted)`),
].every(Boolean);
console.log(`== must-find.txt (walk ${walk}, Playwright ${playwright}, ${base})\n${find.out.trimEnd()}\n== must-miss.txt\n${miss.out.trimEnd()}\n== form-steps.txt (test form ${form})\n${formFind.out.trimEnd()}\n== form-miss.txt\n${formMiss.out.trimEnd()}\n== unexpected-setup.txt\n${unexpectedSetup.out.trimEnd()}\n== finish setup\n${[...finish, ...finishForm].map(r => r.out.trimEnd()).join('\n')}\n== verdict\n${verdict.join('\n')}\n${ok ? 'PASS' : 'FAIL'}`);
process.exitCode = ok ? 0 : 1;
