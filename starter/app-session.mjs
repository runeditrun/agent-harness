import { once } from 'node:events';
import { createInterface } from 'node:readline';
import { setTimeout as delay } from 'node:timers/promises';

// Where a broker-served read stopped and the refusal code the broker or the app named, never its message.
export function brokerReason(stage, message) {
 const code = /\((?:HTTP (\d{3})|([a-z][a-z0-9_]{2,63}))\)/.exec(message ?? '');
 return `${stage}:${code ? code[1] ? `http-${code[1]}` : code[2] : 'refused'}`;
}

// One stdio MCP session with `rer business app mcp`: newline-delimited JSON-RPC, one request at a time.
// The computer's isolated broker holds the app bearer and its proof; this process sees only tool results.
export async function appSession(child, signal) {
 const closed = once(child, 'close').catch(() => {});
 child.once('error', () => {});
 child.stdin.on('error', () => {});
 const lines = createInterface({ input: child.stdout, crlfDelay: Infinity })[Symbol.asyncIterator]();
 let sequence = 0;
 const fail = reason => Object.assign(Error('The paired app session could not answer.'), { reason });
 async function request(stage, method, params) {
  const id = ++sequence;
  child.stdin.write(JSON.stringify({ jsonrpc: '2.0', id, method, params }) + '\n');
  for (;;) {
   const { value, done } = await lines.next();
   if (done) throw fail(signal.aborted ? 'timeout' : `${stage}:unavailable`);
   let message;
   try { message = JSON.parse(value); } catch { throw fail(`${stage}:not-json`); }
   if (message?.id !== id) continue;
   if (message.error) throw fail(brokerReason(stage, message.error.message));
   return message.result;
  }
 }
 const close = async () => {
  child.stdin.end();
  if (await Promise.race([closed.then(() => true), delay(5_000, false)])) return;
  child.kill('SIGKILL');
  await closed;
 };
 try {
  await request('broker', 'initialize', { protocolVersion: '2025-11-25', capabilities: {}, clientInfo: { name: 'business-starter', version: '1.0.0' } });
  child.stdin.write(JSON.stringify({ jsonrpc: '2.0', method: 'notifications/initialized' }) + '\n');
 } catch (error) { await close(); throw error; }
 return {
  async call(name, args) {
   const result = await request(name, 'tools/call', { name, arguments: args });
   if (!result?.structuredContent || result.isError) throw fail(`${name}:refused`);
   return result.structuredContent;
  },
  close,
 };
}
