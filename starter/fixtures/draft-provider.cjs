// A replacement for the paid provider. Both roles use the same inputs and local
// commands as a signed-in provider under the starter's ordinary pass lock.
const { execFile } = require('node:child_process');
const { appendFileSync, existsSync, readFileSync, statSync, writeFileSync } = require('node:fs');
const { promisify } = require('node:util');

async function run() {
 const prompt = readFileSync(0, 'utf8');
 const at = process.hrtime.bigint().toString();
 const locked = statSync('passes/.lock').isDirectory();
 const wake = /Business handover wake: (\{[^}]+\})/.exec(prompt);
 const event = wake && JSON.parse(wake[1]);
 if (event?.reason === 'new_work' && existsSync('support-queue.json')) {
  const signal = JSON.parse(readFileSync('support-queue.json', 'utf8'));
  if (signal.tool === 'happytohelp' && signal.open_count > 0 && signal.source_utc === event.at) {
   const args = ['pack/starter/specialist-work.mjs', 'queue', signal.tool, signal.source_utc];
   const queue = () => promisify(execFile)(process.execPath, args);
   await Promise.all([queue(), queue()]);
  }
 }
 const pass = /passes\/(specialist-\d{8}T\d{6}Z)\.account\.json/.exec(prompt);
 if (pass) {
  const receipt = prompt.split('\n').filter(line => line.startsWith('{')).map(line => JSON.parse(line))
   .find(row => Object.hasOwn(row, 'persisted_draft_delta'));
  const words = `Prepared ${receipt.persisted_draft_delta} support drafts with ${receipt.delivery_delta} deliveries.`;
  writeFileSync('passes/' + pass[1] + '.account.json', JSON.stringify({ items: [{ kind: 'outcome', words }] }));
 }
 appendFileSync('provider.jsonl', JSON.stringify({ at, prompt, locked, argv: process.argv.slice(2), env: process.env }) + '\n');
}

run().catch(error => { console.error(error.message); process.exitCode = 1; });
