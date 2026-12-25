// The starter's own clock and waits run sixty times as fast (or FAST_CLOCK times): one of its minutes is a second. Its children keep the real clock.
// STAND_IN names a file with a stand-in tool's failures, [[look, seconds], ...]. From that look at its address on, it answers
// nobody for so many of the starter's seconds. Its looks go to <file>.looks as [starter's milliseconds since the start, answered].
// `missing` gives the name missing on each look, '*' for all and null for none.
import dns from 'node:dns/promises';
import { EventEmitter } from 'node:events';
import { appendFileSync, readFileSync, writeFileSync } from 'node:fs';
import https from 'node:https';
import { syncBuiltinESMExports } from 'node:module';
import timers from 'node:timers/promises';

const speed = Number(process.env.FAST_CLOCK ?? 60), began = Date.now(), realNow = Date.now, wait = timers.setTimeout, RealDate = Date;
globalThis.Date = class extends RealDate {
 constructor(...args) { super(...args.length ? args : [Date.now()]); }
 static now() { return began + (realNow() - began) * speed; }
};
timers.setTimeout = (ms, ...args) => wait(ms / speed, ...args);
const file = process.env.STAND_IN;
if (file) {
 const { failures, missing } = JSON.parse(readFileSync(file, 'utf8')), lookups = new Map();
 let looks = 0, until = 0;
 writeFileSync(file + '.began', String(began));
 dns.lookup = async host => {
  const look = lookups.get(host) ?? 0;
  lookups.set(host, look + 1);
  if (missing[look] === '*' || missing[look] === host) throw Error('getaddrinfo ENOTFOUND');
  return [{ address: '1.1.1.1', family: 4 }];
 };
 https.request = (url, options, answer) => {
  const req = new EventEmitter();
  req.end = () => options.lookup(url.hostname, { all: true }, error => {
   if (error) return req.emit('error', error);
   const now = Date.now(), failure = failures.find(([look]) => look === looks);
   looks++;
   if (failure) until = now + failure[1] * 1000;
   appendFileSync(file + '.looks', JSON.stringify([now - began, now >= until]) + '\n');
   answer({ statusCode: now >= until ? 200 : 503, destroy() {} });
  });
  return req;
 };
}
syncBuiltinESMExports();
