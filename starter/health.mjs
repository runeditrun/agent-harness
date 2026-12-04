import { lookup } from 'node:dns/promises';
import { request } from 'node:https';
import { BlockList, isIP } from 'node:net';

const privateV4 = new BlockList();
/** @type {[string, number][]} */
const privateSubnetsV4 = [
 ['0.0.0.0', 8], ['10.0.0.0', 8], ['100.64.0.0', 10], ['127.0.0.0', 8], ['169.254.0.0', 16], ['172.16.0.0', 12],
 ['192.0.0.0', 24], ['192.0.2.0', 24], ['192.88.99.0', 24], ['192.168.0.0', 16], ['198.18.0.0', 15],
 ['198.51.100.0', 24], ['203.0.113.0', 24], ['224.0.0.0', 3],
];
for (const [address, bits] of privateSubnetsV4) privateV4.addSubnet(address, bits);

const globalV6 = new BlockList(), privateV6 = new BlockList();
globalV6.addSubnet('2000::', 3, 'ipv6');
/** @type {[string, number][]} */
const privateSubnetsV6 = [['2001::', 23], ['2001:db8::', 32], ['2002::', 16], ['3fff::', 20]];
for (const [address, bits] of privateSubnetsV6) {
 privateV6.addSubnet(address, bits, 'ipv6');
}

export function publicAddress(address) {
 const family = isIP(address);
 if (family === 4) return !privateV4.check(address);
 return family === 6 && globalV6.check(address, 'ipv6') && !privateV6.check(address, 'ipv6');
}

function publicToolUrl(value) {
 if (typeof value !== 'string' || value.length > 300) return null;
 try {
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.port || url.username || url.password) return null;
  url.hash = '';
  url.search = '';
  return url;
 } catch { return null; }
}

async function probe(url) {
 const signal = AbortSignal.timeout(5_000);
 // Resolve inside the HTTP client's connection step and return only validated
 // addresses. The client never performs a second lookup or follows redirects.
 const healthy = await new Promise(resolve => {
  const req = request(url, {
   signal, agent: false, headers: { 'user-agent': 'Run Edit Run tool health' },
   lookup: (host, options, done) => {
    lookup(host, { all: true, family: options.family }).then(rows => {
     const addresses = rows.filter(row => publicAddress(row.address));
     if (!addresses.length) return done(Error('No public address'), []);
     if (options.all) return done(null, addresses);
     done(null, addresses[0].address, addresses[0].family);
    }, error => done(error, []));
   },
  }, response => {
   resolve(response.statusCode >= 200 && response.statusCode < 400);
   response.destroy();
  });
  req.on('error', () => resolve(false));
  req.end();
 });
 return healthy;
}

export async function watchTools(apps, check = probe) {
 const urls = new Map();
 for (const app of apps) {
  const url = publicToolUrl(app.reported?.address ?? app.address ?? app.open_url ?? app.app_url);
  if (!url) continue;
  const literal = url.hostname.replace(/^\[|\]$/g, '');
  if (isIP(literal) && !publicAddress(literal)) continue;
  urls.set(url.href, url);
  if (urls.size === 32) break;
 }
 return Object.fromEntries(await Promise.all([...urls].map(async ([key, url]) => [key, await check(url)])));
}
