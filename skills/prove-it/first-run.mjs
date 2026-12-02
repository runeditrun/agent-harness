// An unexpected setup page cannot prove a different workspace or customer page.
const route = /^\/(setup|onboarding|welcome|first-run|get-started)(\/|$)/;
export const firstRun = (page, { asked = null } = {}) => {
  const url = new URL(page.url());
  const expected = asked && new URL(asked, url);
  if (expected && route.test(expected.pathname) && expected.origin !== url.origin) {
    return { ok: false, said: 'setup redirected outside the requested installation' };
  }
  if (!route.test(url.pathname) || (expected && url.origin === expected.origin && url.pathname === expected.pathname)) return null;
  return { ok: false, said: `unexpected setup page ${url.pathname}; complete setup there and repeat this proof` };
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
    await Promise.all([
      page.waitForURL(u => u.pathname !== entry.pathname || u.origin !== entry.origin, { timeout: 60000 }),
      button.click({ timeout }),
    ]);
    await page.waitForLoadState('networkidle', { timeout }).catch(() => {});
  } finally {
    await button.dispose();
  }
}
