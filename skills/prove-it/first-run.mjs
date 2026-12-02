// A fresh deployment sends the first page a proof asks for to its one-time setup route (/setup) until its first run is
// finished. No walk presses it, with the owner's link or a proof one: the agent finishes a first run the software's own
// way (bring-it-up step 7), and on a rer deployment walks a change behind sign-in as the agents' operator (put-it-live
// step 9: rer signin --as operator, a member, lands past the first run). walk.mjs and test-form.mjs import this beside
// them (copied to .rer/walk/ with them): when the page reached is such a route and is not the one asked for (or, after a
// sign-in, with `asked` null), it returns { ok: false, said } for the caller to print once and count as a fail.
const route = /^\/(setup|onboarding|welcome|first-run|get-started)(\/|$)/;
export const firstRun = (page, { asked = null } = {}) => {
  const path = new URL(page.url()).pathname;
  if (!route.test(path) || path === asked) return null;
  return { ok: false, said: `first-run setup on ${path} not pressed; finish the first run the software's own way, and on a rer deployment walk a signed-in change as the operator (put-it-live step 9: rer signin --as operator)` };
};
