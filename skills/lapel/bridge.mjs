#!/usr/bin/env node
import { readFile, writeFile } from 'node:fs/promises';
import { applyStatus, composeSubmission } from './adapter.mjs';

const read = async path => JSON.parse(await readFile(path, 'utf8'));
const readStdin = async () => {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  return JSON.parse(Buffer.concat(chunks).toString('utf8'));
};
const print = value => console.log(JSON.stringify(value));

function unwrap(value) {
  const result = value?.jsonrpc ? value.result : value;
  if (!result || value.error || result.isError || result.resultType === 'input_required') {
    throw Error('The tool did not return a completed read.');
  }
  const payload = result.structuredContent ?? result;
  if (!payload || typeof payload !== 'object' || payload.error) {
    throw Error('The tool did not return a completed read.');
  }
  return payload;
}

// A held read is collected with the state the door gave for it, never by asking again. That answer leaves out what
// was added after the owner's yes, and the door puts a notice on it.
function readStatus(value) {
  const result = value?.jsonrpc ? value.result : value;
  const state = result?.requestState;
  if (typeof state === 'string') throw Error('The status read waits for the owner. After their yes, run this again with read_state=' + state);
  const refusal = result?.isError && result._meta?.['com.runeditrun/error']?.code;
  if (refusal) throw Error('Lapel gave no review: ' + refusal);
  return { review: unwrap(value), limited: Boolean(result._meta?.['com.runeditrun/notice']) };
}

// Stump goes on saying may_post while its publishing is paused, so a check needs the pause read as well.
function isPaused(facts, native) {
  const read = facts.split('\n').filter(line => line.startsWith('{')).map(line => JSON.parse(line)).find(row => Array.isArray(row.paused));
  if (!read) throw Error('The Stump facts do not say whether publishing is paused.');
  return read.paused.some(pause => pause.scope !== 'account' || pause.account_id === native.delivery?.requested_account_id);
}

// The door closes a key for good once its held call was declined, lapsed or refused. A later attempt is the same review.
function submitKey(revision, { attempt = 1 }) {
  if (!Number.isSafeInteger(attempt) || attempt < 1) throw Error('attempt is a whole number: 2 for the second ask.');
  return 'lapel-submit-' + revision + (attempt > 1 ? '-' + attempt : '');
}

async function retain(path, binding) {
  const content = JSON.stringify(binding, null, 2) + '\n';
  try {
    await writeFile(path, content, { mode: 0o600, flag: 'wx' });
  } catch (error) {
    if (error.code !== 'EEXIST') throw error;
    if (await readFile(path, 'utf8') !== content) {
      throw Error('Use a new binding path for a different source revision.');
    }
  }
}

try {
  const [command, ...args] = process.argv.slice(2);
  if (command === 'project' && args.length === 3) {
    const [source, requestPath, bindingPath] = args;
    const request = await read(requestPath);
    const binding = composeSubmission(source, unwrap(await readStdin()), request);
    const idempotency_key = submitKey(binding.input.revision, request);
    await retain(bindingPath, binding);
    print({ ...binding.input, idempotency_key });
  } else if (command === 'check' && args.length >= 4) {
    const sourceMayProceed = args.at(-1) === '--source-may-proceed';
    const [bindingPath, requestPath, reviewId, nativePath, factsPath, ...extra] = sourceMayProceed ? args.slice(0, -1) : args;
    const submitted = await read(bindingPath);
    if (extra.length || (submitted.input.source === 'stump') !== Boolean(factsPath)) throw Error('A Stump check takes its facts file. The other sources take none.');
    const native = unwrap(await read(nativePath));
    const current = composeSubmission(submitted.input.source, native, await read(requestPath));
    const sourcePaused = factsPath ? isPaused(await readFile(factsPath, 'utf8'), native) : false;
    const { review, limited } = readStatus(await readStdin());
    const check = applyStatus({ reviewId, submitted, current, review, limited, sourcePaused, sourceMayProceed });
    print(check);
  } else {
    throw Error('Usage: project SOURCE REQUEST BINDING < NATIVE or check BINDING REQUEST REVIEW_ID NATIVE [STUMP_FACTS] [--source-may-proceed] < STATUS');
  }
} catch (error) {
  const detail = error instanceof SyntaxError ? 'Expected JSON from the completed tool call or private file.' : error.message;
  console.error('Lapel source held: ' + detail);
  process.exitCode = 1;
}
