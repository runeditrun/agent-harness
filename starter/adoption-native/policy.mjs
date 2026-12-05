import { createHash, createPublicKey, verify } from 'node:crypto';

export class AdoptionHold extends Error {}
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const nativeId = value => typeof value === 'string' && /^[!-~]{1,128}$/.test(value);
const signingKey = key => object(key) && key.kty === 'EC' && key.crv === 'P-256' && !Object.hasOwn(key, 'd');

// The Business issuer and Base receiver use the same canonical policy document.
function canonical(value) {
 if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']';
 if (object(value)) return '{' + Object.entries(value).sort(([a], [b]) => a.localeCompare(b))
  .map(([key, item]) => JSON.stringify(key) + ':' + canonical(item)).join(',') + '}';
 return JSON.stringify(value);
}

function signedRevision(envelope, context) {
 const { document, revision_signature: signature } = envelope;
 if (!object(document) || !Array.isArray(document.rules) || document.catalogue !== envelope.catalogue ||
     typeof signature !== 'string' || signature.length > 8192) return false;
 const parts = signature.split('.');
 if (parts.length !== 3 || !parts.every(part => /^[A-Za-z0-9_-]+$/.test(part))) return false;
 const [head, body, signed] = parts;
 const parse = data => JSON.parse(Buffer.from(data, 'base64url').toString('utf8'));
 const header = parse(head), claims = parse(body);
 if (header?.alg !== 'ES256' || header.typ !== 'rer-agent-policy-revision+jwt' ||
     typeof header.kid !== 'string' || !Object.hasOwn(context.keys, header.kid) ||
     !claims || claims.v !== 1 || claims.iss !== context.issuer || claims.business !== context.businessId ||
     claims.revision !== 1 || claims.document_sha256 !== '2c182bc60e6647f6286fbaf898633f3759454229634a1b1e10b58cada9e92fd0' ||
     claims.catalogue !== document.catalogue ||
     claims.document_sha256 !== createHash('sha256').update(canonical(document)).digest('hex') ||
     typeof claims.confirmed_by !== 'string' || !claims.confirmed_by || !Number.isSafeInteger(claims.iat) ||
     typeof claims.confirmed_at !== 'string' || claims.iat !== Math.floor(Date.parse(claims.confirmed_at) / 1000) ||
     claims.iat > envelope.iat) return false;
 const key = context.keys[header.kid], bytes = Buffer.from(signed, 'base64url');
 if (!signingKey(key) || bytes.length !== 64) return false;
 return verify('sha256', Buffer.from(head + '.' + body),
  { key: createPublicKey({ key, format: 'jwk' }), dsaEncoding: 'ieee-p1363' }, bytes);
}

export function adoptedSeat(row, context, start, end) {
 const policy = JSON.parse(row?.envelope ?? 'null');
 if (!policy) throw new AdoptionHold('revision 1 adoption pending');
 if (policy.paused === true || row.local_pause === 1) throw new AdoptionHold('native policy paused');
 if (row.settings_stop === 1) throw new AdoptionHold('native Stop set');
 if (row.settings_stop !== 0) throw new AdoptionHold('native Stop unknown');
 if (policy.v !== 1 || policy.revision !== 1 || !Number.isSafeInteger(policy.seq) || policy.seq < 0 ||
     policy.iss !== context.issuer || policy.aud !== context.origin || policy.sub !== context.installationId ||
     policy.business !== context.businessId || policy.paused !== false || row.local_pause !== 0 || row.settings_stop !== 0 ||
     row.sponsor_matches !== 1 || !nativeId(row.workspace) || !nativeId(row.sponsor) ||
     !Number.isSafeInteger(row.observed_at) || !Number.isSafeInteger(policy.iat) || !Number.isSafeInteger(policy.exp * 1000) ||
     typeof policy.exp !== 'number' || !Number.isSafeInteger(policy.exp) || policy.exp <= policy.iat ||
     policy.iat * 1000 > row.observed_at || row.observed_at < start || row.observed_at > end || end >= policy.exp * 1000 ||
     !signedRevision(policy, context)) throw Error('Current native authority unavailable');
 return { accountId: row.workspace, principalId: row.sponsor, expiresAt: policy.exp * 1000 };
}
