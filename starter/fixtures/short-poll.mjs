// Shorten only the starter's handover poll. Worker grace, CLI timeouts and the fixture's clock stay real.
import timers from 'node:timers/promises';
import { syncBuiltinESMExports } from 'node:module';

const delay = timers.setTimeout;
timers.setTimeout = (ms, ...args) => delay(ms === 30_000 ? 150 : ms, ...args);
syncBuiltinESMExports();
