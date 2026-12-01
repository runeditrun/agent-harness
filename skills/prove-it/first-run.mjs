// A fresh deployment sends the first page a proof asks for to its one-time setup route (/setup, "Finish setup"), and every
// page after it too, until the owner's setup form is posted. walk.mjs and test-form.mjs import this beside them (copied to
// .rer/walk/ with them): when the page reached is such a route and is not the one asked for (or, after a sign-in, with
// `asked` null), it finishes the setup as the signed-in owner and returns { ok, said } for the caller to print and to
// reopen the page asked for. Required checkboxes (the confirm) are ticked, a field the form already holds is left as it is,
// an empty field takes the value --setup names for its label, case aside (--setup '{"Company name":"Acme"}': the company's own
// name, the owner's own address, never an invented secret, never a customer's), and the form's one submit button is
// pressed. A required field with no value is not guessed: the line names its label and the run fails. Values are never printed.
const route = /^\/(setup|onboarding|welcome|first-run|get-started)(\/|$)/;
export const firstRun = async (page, { asked = null, values = {}, timeout = 15000 } = {}) => {
  const path = new URL(page.url()).pathname;
  if (!route.test(path) || path === asked) return null;
  const stop = why => ({ ok: false, said: `first-run setup NOT finished on ${path}: ${why}` });
  const forms = page.locator('form[method="post" i]');
  if (await forms.count() !== 1) return stop(`${await forms.count()} post forms on it, one expected`);
  const form = forms.first(), fields = form.locator('input:not([type=hidden]):not([type=submit]):not([type=button]), select, textarea');
  const info = await fields.evaluateAll(els => els.map(e => ({ tag: e.tagName, type: e.type, required: e.required, shown: e.checkVisibility(),
    empty: e.type === 'checkbox' || e.type === 'radio' ? !e.checked : !e.value,
    label: (e.labels?.[0]?.innerText || e.getAttribute('aria-label') || e.name || '').replace(/\s+/g, ' ').trim() })));
  let ticked = 0, filled = 0; const need = [];
  try {
    for (const [i, f] of info.entries()) {
      if (!f.shown || !f.empty) continue;
      const field = fields.nth(i), given = Object.entries(values).find(([k]) => k.toLowerCase() === f.label.toLowerCase())?.[1];
      if (f.type === 'checkbox') { if (f.required) { await field.check({ timeout }); ticked++; } }
      else if (given !== undefined && f.type !== 'radio') { if (f.tag === 'SELECT') await field.selectOption({ label: String(given) }, { timeout }); else await field.fill(String(given), { timeout }); filled++; }
      else if (f.required) need.push(JSON.stringify(f.label || f.type));
    }
  } catch (e) { return stop(`a field would not take its value (${e.name})`); }
  if (need.length) return stop(`needs a value for ${need.join(', ')}: give the company's own with --setup '{"<label>":"<value>"}'`);
  try {
    await Promise.all([page.waitForURL(u => u.pathname !== path, { timeout: 60000 }), form.locator('button, input[type="submit"]').first().click({ timeout })]);
    await page.waitForLoadState('networkidle', { timeout }).catch(() => {});
  } catch (e) { return stop(`the form was posted and the page stayed there (${e.name})`); }
  return { ok: true, said: `first-run setup done on ${path} (ticked ${ticked}, filled ${filled})` };
};
