import { createHash } from 'node:crypto';

const day = 24 * 3600_000;
const fingerprint = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const list = value => Array.isArray(value) ? value : [];

export function nextWork(handover, health, previous, now = Date.now()) {
 const wake = [...new Set(list(handover.wake)
  .filter(entry => typeof entry?.reason === 'string' && entry.reason.length <= 500 && typeof entry.at === 'string'
   && Number.isFinite(Date.parse(entry.at)) && Date.parse(entry.at) <= now)
  .sort((a, b) => Date.parse(b.at) - Date.parse(a.at))
  .slice(0, 256)
  .map(entry => fingerprint([entry.reason, Date.parse(entry.at)])))];
 const access = fingerprint(list(handover.hand_off).map(row => [row.grant_id, row.state]).sort());
 const releases = fingerprint(list(handover.wanted).filter(row => row?.listing && row.version && row.source_revision)
  .map(row => [row.listing, row.version, row.source_revision]).sort());
 const intent = fingerprint(list(handover.wanted).map(({ version, source_revision, ...wanted }) => wanted));
 const changedHealth = Object.keys(health).filter(address =>
  previous?.health?.[address] === undefined ? !health[address] : previous.health[address] !== health[address]);
 // A seeded or older snapshot without dailyAt is due at once.
 const daily = !previous || !(now - previous.dailyAt < day);
 const reasons = [];
 if (!previous) reasons.push('First connection');
 if (previous?.paused) reasons.push('Business resumed');
 const handled = new Set(list(previous?.wake));
 if (wake.some(key => !handled.has(key))) reasons.push('New work in the Business handover');
 if (previous && access !== previous.access) reasons.push('Business access changed');
 if (previous && intent !== previous.intent) reasons.push('The Business’s tool choices changed');
 if (previous && releases !== previous.releases) reasons.push('A tool’s published release changed');
 if (changedHealth.length) reasons.push('Tool health changed at ' + [...new Set(changedHealth.map(url => new URL(url).hostname))].join(', '));
 if (daily && previous) reasons.push('Daily management pass');
 return { reasons, next: { wake, access, releases, intent, health, dailyAt: daily ? now : previous.dailyAt, paused: false } };
}
