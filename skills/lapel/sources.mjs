// Source reads only. The version keys bind the exact words, audience and source revision.
import { readFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';

export const fingerprint = value => createHash('sha256').update(JSON.stringify(value)).digest('base64url');
const present = value => typeof value === 'string' && value.trim().length > 0;

// Raw UTF-8 mcom drafts. Reject MIME, attachments and inline mmime directives.
async function mcom(file, { venue, context }) {
  const raw = new TextDecoder('utf-8', { fatal: true }).decode(await readFile(file));
  const boundary = raw.indexOf('\n\n');
  const body = raw.slice(boundary + 2);
  if (boundary < 1 || /[\r\0]/.test(raw) || /^#\S*\/\S*\s/m.test(body)) throw Error('Check draft format in mcom.');
  const headers = new Map();
  for (const line of raw.slice(0, boundary).split('\n')) {
    const match = /^(date|from|to|cc|bcc|subject|message-id|user-agent): (.+)$/i.exec(line);
    const name = match?.[1].toLowerCase();
    if (!match || headers.has(name)) throw Error('Unsupported or repeated draft header.');
    headers.set(name, match[2]);
  }
  const subject = headers.get('subject'), id = headers.get('message-id');
  if (![venue, context, body, subject, id, headers.get('from')].every(present) ||
      !['to', 'cc', 'bcc'].some(k => present(headers.get(k))) || subject.includes('=?')) {
    throw Error('Expected a plain email and a current audience.');
  }
  // Neither the addresses nor the raw Message-ID go to Lapel.
  const envelope = fingerprint([id, ...['from', 'to', 'cc', 'bcc'].map(k => headers.get(k))]);
  return {
    text: { source: 'mblaze', sourceId: fingerprint(id), channel: 'email', venue, context, subject, body },
    version: fingerprint(raw), envelope,
  };
}

// The item can still say "draft" while Compose holds it. The last request
// must cover these exact words, except while it still names an older revision.
function editorial(draft) {
  const { revision, tone_status: status, tone_reviews: reviews } = draft;
  if (!status && !reviews?.length) return { review: 'none' };
  const hold = Array.isArray(reviews) && reviews.at(-1);
  if (!hold?.id || !Number.isSafeInteger(hold.revision)) throw Error('Read the full Stump review.');
  const recorded = hold.released_at ? 'released' : hold.decision ?? 'pending';
  if (status === 'stale' ? hold.revision >= revision :
      hold.revision !== revision || hold.text !== draft.text || status !== recorded) {
    throw Error('Check the held revision in Compose.');
  }
  return { review: status, reviewId: hold.id, heldRevision: hold.revision };
}

// The hand-off states Stump counts as reserving a saved post, as in its own variantReservation.
const RESERVED = ['open', 'join_first', 'held', 'posted'];
const holds = (handoff, id) => RESERVED.includes(handoff.state) && (handoff.item_id === id ||
  handoff.history?.some(entry => entry.action === 'prepared' && entry.detail?.source_item_id === id));

// One standalone, unconnected venue post. An open hand-off has its own adapter.
async function stump(read, id) {
  const desk = (action, args = {}) => read('stump.desk.read', { action, ...args });
  const draft = await desk('draft', { item_id: id });
  if (draft.id !== id || draft.format !== 'post' || !['draft', 'held'].includes(draft.state) ||
      !draft.venue_id || !draft.product_id || !draft.person_id || !draft.network || !present(draft.text) ||
      draft.master_id || draft.account_id || draft.parts || draft.media?.length !== 0 || draft.scheduled_at ||
      draft.network_id || draft.url || draft.handoff || draft.source_changed || draft.recipient || draft.reply_to || draft.subject) {
    throw Error('Reopen this post in Compose.');
  }
  const hold = editorial(draft);
  if (Object.hasOwn(draft, 'delivery_reserved')) {
    if (draft.delivery_reserved === true) {
      throw Error('Stump has reserved this post for delivery. Use existing.md if you can read its hand-off.');
    }
    if (draft.delivery_reserved !== false) throw Error('Recheck the delivery reservation in Stump.');
  } else {
    // Older Stump reads require the manager's hand-off list.
    const handoffs = await desk('handoffs');
    if (!Array.isArray(handoffs.items) || handoffs.items.some(handoff => holds(handoff, id))) {
      throw Error('A hand-off holds this post. Use existing.md with that hand-off.');
    }
  }
  const place = await desk('venue', { venue_id: draft.venue_id });
  const product = (await desk('products')).items.find(p => p.id === draft.product_id);
  const preview = await read('stump.drafts.preview', { action: 'item', item_id: id });
  const pause = await desk('paused');
  if (place.id !== draft.venue_id || ![product?.name, place.name, place.audience].every(present) ||
      ![draft.revision, place.revision, product.revision].every(Number.isSafeInteger) ||
      preview.item_id !== id || preview.items.length !== 1 || preview.items[0].network !== draft.network ||
      preview.items[0].text !== draft.text || preview.tagged_text !== draft.text || preview.link_card || preview.sent_text) {
    throw Error('Check the audience and final preview in Compose.');
  }
  // Only the manager sees flags, rules and evidence. Keep routing details out of the review.
  const rules = Object.fromEntries(Object.entries(place.rules).filter(([, rule]) => rule)
    .map(([key, { value, read_at }]) => [key, { value, read_at }]));
  return {
    text: { source: 'Stump', sourceId: id, channel: 'post', venue: product.name + ' · ' + draft.network,
      context: place.audience, body: draft.text },
    version: fingerprint([draft.revision, product.id, product.revision, place.id, place.revision, draft.person_id]),
    stump: { revision: draft.revision, state: draft.state, ...hold,
      paused: pause.paused.some(p => p.scope === 'all'), flagged: draft.flags.some(f => f.blocking) },
    checks: { product_id: product.id, venue_id: place.id, rules, claims: draft.claims_used, flags: draft.flags.map(f => f.code) },
  };
}

export async function readCurrent(record, read) {
  const { item, file, venue, context, link } = await record();
  if ((item === undefined) === (file === undefined) || !present(item ?? file) || (link !== undefined && !present(link?.id))) {
    throw Error('Identify one source and check the linked review ID.');
  }
  const snapshot = item ? await stump(read, item) : await mcom(file, { venue, context });
  return { snapshot, link };
}
