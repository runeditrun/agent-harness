---
name: address-and-mail
description: Put each app on the company's domain with TLS, set up its sending domain (SPF, DKIM, DMARC) by API, and prove mail with a message sent from the app's own page. Use when the hand-over gives a domain or a sender.
---

# address-and-mail

Role: business process. Any app, any DNS and mail provider the company granted.

## When

Read the company's domain and sender from the hand-over or the Business's domain and mail tools. Test staging names before switching a live name or MX record. A new name goes through `cloudflare_dns_create` (his Cloudflare consent includes DNS Edit); where the company has no zone in that account, stay on workers.dev. A name or MX record already in use is his to switch (`cut-over`).

## Steps

1. **Plan the name** in `shared.md`: tool, name, record type, target, staging or live, under the owner's rule.
2. **Attach the name**, the app's own way first: the app's host setting (set it, redeploy with `put-it-live`); else `cloudflare_dns_create` for a new name, or the zone's API with a routed key where the DNS is not Cloudflare's. The Cloudflare consent grants the zone; only which name goes live is his decision.
3. **Check** over public DNS and HTTPS: `dig +short <name> @1.1.1.1`, `curl -sSI https://<name>/` (valid certificate), `/health` on the new name; then the owner's way in again on the new name (a session on the old host may not carry over).
4. **Mail sender**: create the sending domain at the provider by API; write the records it returns into the zone by API; then **DMARC**: read `_dmarc.<domain>` over public DNS first (`dig +short TXT _dmarc.<domain> @1.1.1.1`), and for a subdomain sender the organisational domain's too. Any existing `v=DMARC1` record stays exactly as it is: never write, loosen or replace it; check the new sender aligns with it (DKIM `d=` on the domain) so mail passes under that policy. Only with no record at all, add `_dmarc` (`v=DMARC1; p=none; rua=mailto:<owner>`, never weaker than the owner asked, and `p=none` only for a brand-new domain); ask the provider to verify.
5. **Prove mail** from the app's own page (an invitation, a test notice the owner could send himself) to the test inbox, and check its headers for `dkim=pass` and `spf=pass`.
6. **Record** in `shared.md` every record you wrote (name, type, value without secrets, why), the old values, and the proof.
7. **Log** each step.

## Example commands

```bash
rer business call cloudflare_dns_create --grant-id "$G" --session "$S" --worker status-staging-production --name status-staging.acme.example --type CNAME --content status-staging-production.acme.workers.dev --json
creds run T=RESEND_API_KEY -- sh -c 'printf "Authorization: Bearer %s\nContent-Type: application/json\n" "$T" | curl -sS -H @- \
  -X POST https://api.resend.com/domains -d "{\"name\":\"$0\"}"' mail.acme.example     # returns the records to add
dig +short TXT _dmarc.acme.example @1.1.1.1; curl -sSI https://status-staging.acme.example/ | head -1
```

## Traps

- **Many deploys give only a `workers.dev` address**; attach the company's name to the Worker yourself.
- **The zone must be active in the same account** as the Worker for its name; a name in another account needs that account's grant.
- **Mail domain verification looks like a browser step**; common providers do it by API with the key.
- **Locally, apps suppress mail**: proof of mail is only on a live sender.
- **DNS propagation**: poll a public resolver for a few minutes, not a fixed sleep.
- **Never write `_dmarc` over an existing policy.** An agent writing `p=none` over the owner's `p=quarantine` or `p=reject` opens the domain to spoofing.
- Keep the old MX and live DNS records for `cut-over`'s undo.

## Done when

In a fresh browser at the company's name: valid TLS, the customers' page signed out, the owner's way in signed in under the company's name; a message sent from the app's own page arrives in the test inbox with `dkim=pass`; `shared.md` lists every record with its old value.
