// Advance lease time independently of the subprocesses' wall clock and yield between handover checks.
import { readFileSync } from 'node:fs';
import { syncBuiltinESMExports } from 'node:module';
import timers from 'node:timers/promises';
const delay = timers.setTimeout;
timers.setTimeout = (ms, ...args) => delay(Math.min(ms, 25), ...args);
syncBuiltinESMExports();
Date.now = () => Number(readFileSync('clock', 'utf8'));
