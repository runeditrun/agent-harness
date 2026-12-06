import assert from 'node:assert/strict';
import { chmod, mkdir, mkdtemp, realpath, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { servingDeployment } from './serving-deployment.mjs';

const commit = 'a'.repeat(40), carrier = 'c'.repeat(40), fingerprint = 'f'.repeat(64);
const origin = 'https://uptime.example';

test('a deployment is identified by its settled owner record and the Worker that answers', async t => {
 const root = await realpath(await mkdtemp(join(tmpdir(), 'serving-')));
 t.after(() => rm(root, {recursive:true, force:true}));
 const directory = join(root, '.rer', 'deploy'), file = join(directory, 'production.json');
 await mkdir(directory, {recursive:true, mode:0o700});
 const record = async (change = {}) => {
  await writeFile(file, JSON.stringify({kind:'rer-deploy-owner-state', environment:'production', accountId:'account',
   worker:'uptime-production', ownerClaim:{outcome:'claimed'},
   receipt:{origin, provider:{versionId:'version-2'}, source:{sha:commit, tree:'b'.repeat(40)}, fingerprint}, ...change}));
  await chmod(file, 0o600);
 };
 let health = {status:'ok', buildVersion:'0.5.59', deployment:{sourceSha:commit, versionId:'version-2', fingerprint}};
 const worker = async url => {
  assert.equal(url, origin + '/health');
  return new Response(JSON.stringify(health), {headers:{'content-type':'application/json'}});
 };
 const held = code => error => error.held === code;

 await record();
 const deployment = {origin, sourceSha:commit, versionId:'version-2', fingerprint};
 assert.deepEqual(await servingDeployment(file, worker),
  {version:'0.5.59', sourceCommit:commit, declared:false, sourceTree:'b'.repeat(40), ...deployment});

 // A build that embeds its publisher's release serves that release from the company's own revision.
 await record({receipt:{origin, provider:{versionId:'version-2'}, source:{sha:carrier}, fingerprint}});
 health = {status:'ok', release:{version:'0.4.68', sourceCommit:commit}, deployment:{sourceSha:carrier, versionId:'version-2', fingerprint}};
 assert.deepEqual(await servingDeployment(file, worker),
  {version:'0.4.68', sourceCommit:commit, declared:true, sourceTree:null, ...deployment, sourceSha:carrier});

 // Another Worker version answers than the one the deploy record names.
 health = {...health, deployment:{...health.deployment, versionId:'version-3'}};
 await assert.rejects(servingDeployment(file, worker), held('deployment'));
 await assert.rejects(servingDeployment(file, async () => new Response('down', {status:503})), held('health'));
 // An upload still pending, or a record others can read, is not a settled deployment.
 await record({pendingUpload:{}});
 await assert.rejects(servingDeployment(file, worker), held('record'));
 await record();
 await chmod(file, 0o644);
 await assert.rejects(servingDeployment(file, worker), held('record'));
});
