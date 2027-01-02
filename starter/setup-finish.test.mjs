import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { test } from 'node:test';
import { setupRace, summary } from './fixtures/setup-race.mjs';

// After a restart (or the five-minute retry), does the starter start setup again?
const restarted = async race => {
 await race.stop();
 await race.setMode('idle');
 race.start();
 await race.settle();
 return summary(race);
};

test('a setup that finishes during a starter poll stays finished: the starter adds nothing after it, saves setup, and takes a waiting request next', { timeout: 60_000 }, async t => {
 const request = { id: '0b4f8a52-5c1e-4b8e-9a3d-2f6c7e1d9a40', asked_at: new Date().toISOString(), state: 'open' };
 const race = await setupRace({ mode: 'during-poll', requests: [request] });
 t.after(() => race.close());
 race.start();
 await race.until(() => race.exists('agent-running'), 'the setup agent');
 // The starter's poll takes its view of the sessions; then the agent reports finished, is answered and exits.
 await race.hold();
 await race.agentGo();
 await race.agentGone();
 await race.release();
 await race.settle();
 const seen = await summary(race);
 t.diagnostic('after the poll: ' + JSON.stringify(seen));
 assert.deepEqual(seen.reports, ['started by starter', 'finished by agent']);
 assert.equal(seen.snapshot, 'saved');
 assert.ok(seen.passes[0]?.includes(request.id), 'the first session after setup takes the waiting request');
 const again = await restarted(race);
 t.diagnostic('after a restart: ' + JSON.stringify(again));
 assert.equal(again.setups, 1);
});

test('a final report that lands after the starter read the sessions, as it closes that setup, is not obscured and setup is not started again', { timeout: 60_000 }, async t => {
 const race = await setupRace({ mode: 'late' });
 t.after(() => race.close());
 race.start();
 await race.agentGone();
 await race.settle();
 const seen = await summary(race);
 t.diagnostic('after the late arrival: ' + JSON.stringify(seen));
 assert.deepEqual(seen.reports, ['started by starter', 'finished by agent, late']);
 const again = await restarted(race);
 t.diagnostic('after a restart: ' + JSON.stringify(again));
 assert.equal(again.setups, 1);
 assert.ok(again.passes.some(line => /First management after setup/.test(line)));
});

test('a setup that ends before it reported anything reads stopped at once, and is started again as before, in its place', { timeout: 60_000 }, async t => {
 const race = await setupRace({ mode: 'lost' });
 t.after(() => race.close());
 race.start();
 await race.agentGone();
 await race.settle();
 const seen = await summary(race);
 t.diagnostic('after the agent ended unreported: ' + JSON.stringify(seen));
 assert.deepEqual(seen.reports, ['started by starter', 'stopped by starter']);
 assert.equal(seen.snapshot, 'none');
 assert.equal(seen.setups, 1);
 const again = await restarted(race);
 t.diagnostic('after a restart: ' + JSON.stringify(again));
 assert.equal(again.setups, 2);
 assert.deepEqual(again.newest, ['stopped', 'started']);
 const [first, second] = (await race.reports()).filter(row => row.state === 'started');
 assert.equal(second.supersedes, first.session);
});

test('a setup that ends with no final report gets no such word where the Business gave its start no id, and is started again', { timeout: 60_000 }, async t => {
 const race = await setupRace({ mode: 'lost', receipt: false });
 t.after(() => race.close());
 race.start();
 await race.agentGone();
 await race.settle();
 assert.deepEqual((await summary(race)).reports, ['started by starter']);
 const again = await restarted(race);
 assert.equal(again.setups, 2);
 assert.deepEqual(again.newest, ['started', 'started']);
});

test('a setup whose starter is lost is started again by the next starter only once its group has ended, naming the earlier attempt', { timeout: 60_000 }, async t => {
 const race = await setupRace({ mode: 'idle' });
 t.after(() => race.close());
 race.start();
 await race.until(async () => (await race.setups()).length === 1, 'the setup agent');
 await race.crash();
 race.start();
 await race.settle();
 assert.equal((await summary(race)).setups, 1, 'no second setup while the first one\'s group lives');
 // The computer loses that group without a finished report.
 const group = Number(await readFile(join(race.root, 'company', 'passes', '.lock-owner'), 'utf8'));
 assert.ok(group > 1);
 process.kill(-group, 'SIGKILL');
 await race.until(async () => (await race.setups()).length === 2, 'the next setup agent');
 const starts = (await race.reports()).filter(row => row.state === 'started');
 assert.deepEqual(starts.map(row => row.supersedes), ['', starts[0].session]);
});

test('a setup the plan\'s limit cuts short reads waiting on Setup, not working, until it can go on', { timeout: 60_000 }, async t => {
 const race = await setupRace({ mode: 'limited' });
 t.after(() => race.close());
 race.start();
 await race.agentGone();
 await race.settle();
 const seen = await summary(race);
 t.diagnostic('after the limit: ' + JSON.stringify(seen));
 assert.deepEqual(seen.reports, ['started by starter', 'working by agent', 'waiting by starter']);
 assert.equal(seen.setups, 1);
});
