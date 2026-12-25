// Shorten only the starter's handover poll, also one that comes early for a look at the customers. Worker grace, CLI timeouts and the fixture's clock stay real.
import { readFile } from 'node:fs/promises';
import { syncBuiltinESMExports } from 'node:module';
import { dirname, join } from 'node:path';
import timers from 'node:timers/promises';
import { urgentUrl } from '../urgent.mjs';

const delay = timers.setTimeout;
timers.setTimeout = (ms, ...args) => delay(ms > 15_000 && ms <= 30_000 ? 150 : ms, ...args);
syncBuiltinESMExports();

// The public file of faults that matter is urgent-faults.json beside the settings; without one the site cannot be reached.
const { fetch } = globalThis;
globalThis.fetch = async (url, init) => String(url) === urgentUrl
 ? new Response(await readFile(join(dirname(process.argv[2]), 'urgent-faults.json'))) : fetch(url, init);
