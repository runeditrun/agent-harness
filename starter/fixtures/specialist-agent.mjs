#!/usr/bin/env node
import { appendFile, readFile, stat, writeFile } from 'node:fs/promises';
import { setTimeout as delay } from 'node:timers/promises';

const prompt = process.argv[3];
if (prompt.includes('Run one scheduled specialist pass')) {
 const event = JSON.parse(prompt.split('\n').at(-1));
 await stat('passes/.lock');
 await appendFile('handled', JSON.stringify(event) + '\n');
 const path = prompt.match(/write JSON to (.*) with one field/)[1];
 if (event.source === 'uptime') {
  while (!await stat('finish').catch(() => null)) await delay(20);
 }
 await writeFile(path, await readFile(event.source + '-result'));
}
