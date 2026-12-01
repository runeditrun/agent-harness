// A fresh deployment sends the first page a proof asks for to its one-time setup route (/setup, "Finish setup"), and every
// page after it too, until the owner posts his setup form. That form's confirm ("I confirm this owner account is ready to
// use") and its Finish setup are the owner's own first act on his account: no walk or script of an agent's ticks or presses
// them, with his link or a proof one (Claude Code's auto mode refuses such a script as "Destructive or Unwanted Actions").
// walk.mjs and test-form.mjs import this beside them (copied to .rer/walk/ with them): when the page reached is such a route
// and is not the one asked for (or, after a sign-in, with `asked` null), it returns { ok: false, said } for the caller to
// print once and count as a fail: the owner's pages wait on his first sign-in at the tool's /signin with his email.
const route = /^\/(setup|onboarding|welcome|first-run|get-started)(\/|$)/;
export const firstRun = (page, { asked = null } = {}) => {
  const path = new URL(page.url()).pathname;
  if (!route.test(path) || path === asked) return null;
  return { ok: false, said: `first-run setup on ${path} is the owner's: not pressed; the owner's pages wait on his first sign-in` };
};
