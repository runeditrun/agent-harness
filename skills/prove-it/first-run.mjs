// An unexpected setup page cannot prove a different workspace or customer page.
const route = /^\/(setup|onboarding|welcome|first-run|get-started)(\/|$)/;
export const isSetup = url => route.test(new URL(url).pathname);
export const firstRun = (page, { asked = null, action = false } = {}) => {
  const url = new URL(page.url());
  const expected = asked && new URL(asked, url);
  if (expected && expected.origin !== url.origin) {
    return { ok: false, said: `${isSetup(expected) ? 'setup' : 'proof'} redirected outside the requested installation` };
  }
  if (url.pathname === expected?.pathname) return null;
  if (isSetup(url)) {
    return { ok: false, said: `unexpected setup page ${url.pathname}; complete setup there and repeat this proof` };
  }
  if (action && expected && isSetup(expected)) {
    return { ok: false, said: 'setup controls require the requested setup page' };
  }
  return null;
};

export const beforeAction = async (page, target, asked, { confirmation = false } = {}) => {
  const redirect = () => firstRun(page, { asked, action: true });
  const blocked = redirect();
  if (blocked) return blocked;
  const { status, submitsElsewhere } = await target.evaluate((element, checkForm) => {
    const status = performance.getEntriesByType('navigation')[0]?.responseStatus;
    const submit = checkForm && element.closest('button, input');
    const action = submit?.form && ['submit', 'image'].includes(submit.type)
      && (submit.hasAttribute('formaction') ? submit.formAction : submit.form.action);
    return { status, submitsElsewhere: action && new URL(action).origin !== location.origin };
  }, confirmation || isSetup(asked));
  return redirect()
    ?? (status >= 200 && status < 300 ? null : { ok: false, said: 'action requires a successful page response' })
    ?? (submitsElsewhere ? { ok: false, said: 'form submits outside the requested installation' } : null);
};

// A sign-in link may have its own POST confirmation. Leave the setup form to
// the named setup steps, including when the app changes route in place.
export async function confirmSignIn(page, link, timeout) {
  const entry = new URL(link);
  const onEntry = () => {
    const url = new URL(page.url());
    return url.origin === entry.origin && url.pathname === entry.pathname && !route.test(url.pathname);
  };
  const form = page.locator('form[method="post" i]');
  if (!onEntry() || await form.count() !== 1) return;
  const button = await form.locator('button, input[type="submit"]').first().elementHandle({ timeout });
  try {
    await button.click({ trial: true, timeout });
    if (!onEntry()) return;
    const blocked = await beforeAction(page, button, entry, { confirmation: true });
    if (blocked) return blocked;
    if (!onEntry()) return;
    await Promise.all([
      page.waitForURL(u => u.pathname !== entry.pathname || u.origin !== entry.origin, { timeout: 60000 }),
      button.click({ timeout }),
    ]);
    await page.waitForLoadState('networkidle', { timeout }).catch(() => {});
  } finally {
    await button.dispose();
  }
}
