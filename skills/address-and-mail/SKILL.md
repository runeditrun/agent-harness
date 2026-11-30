---
name: address-and-mail
description: Put each app on the company's domain with TLS, set up its sending domain (SPF, DKIM, DMARC) by API, and prove mail with a message sent from the app's own page. Use when the hand-over gives a domain or a sender.
---

# address-and-mail

Role: business process. Any app, any DNS and mail provider the company granted.

## When

A tool is live on its host's default address and the hand-over gives the company a domain; or its mail sender is not proved. With no domain or no mail in the hand-over, write that in `shared.md` and skip. Names customers use today (the live zone's records, MX) change only after the owner's yes: until then use staging names in the granted zone (for example `status-staging.acme.example`). Under a cloud grant (`check-access`, "A cloud grant") its tools stay on the host's default address (`workers.dev`): no grant carries a zone permission, and never attach a Workers custom domain under one. A name on the company's domain waits for the owner's later decision; write that in `shared.md` and skip.

## Steps

1. **Plan the name** in `shared.md`: tool, name, record type, target, staging or live, under the owner's rule.
2. **Attach the name**, only once the owner has decided it and granted the zone, the app's own way first: the app's host setting (set it, redeploy with `put-it-live`); a Worker custom domain (`routes` with `custom_domain = true`, or `PUT /accounts/:id/workers/domains`); else a `CNAME` or `A` record through the zone's API.
3. **Check** over public DNS and HTTPS: `dig +short <name> @1.1.1.1`, `curl -sSI https://<name>/` (valid certificate), `/health` on the new name; then the owner's way in again on the new name (a session on the old host may not carry over).
4. **Mail sender**: create the sending domain at the provider by API; write the records it returns into the zone by API; then **DMARC**: read `_dmarc.<domain>` over public DNS first (`dig +short TXT _dmarc.<domain> @1.1.1.1`), and for a subdomain sender the organisational domain's too. Any existing `v=DMARC1` record stays exactly as it is: never write, loosen or replace it; check the new sender aligns with it (DKIM `d=` on the domain) so mail passes under that policy. Only with no record at all, add `_dmarc` (`v=DMARC1; p=none; rua=mailto:<owner>`, never weaker than the owner asked, and `p=none` only for a brand-new domain); ask the provider to verify.
5. **Prove mail** from the app's own page (an invitation, a test notice the owner could send himself) to the test inbox, and check its headers for `dkim=pass` and `spf=pass`.
6. **Record** in `shared.md` every record you wrote (name, type, value without secrets, why), the old values, and the proof.
7. **Log** each step.

## Example commands

```bash
creds run T=CLOUDFLARE_API_TOKEN -- sh -c 'printf "Authorization: Bearer %s\n" "$T" | curl -sS -H @- \
  "https://api.cloudflare.com/client/v4/zones?name=$0"' acme.example                 # zone id
creds run T=CLOUDFLARE_API_TOKEN -- sh -c 'printf "Authorization: Bearer %s\nContent-Type: application/json\n" "$T" | curl -sS -H @- \
  -X POST "https://api.cloudflare.com/client/v4/zones/$0/dns_records" -d "$1"' "$ZONE" '{"type":"CNAME","name":"status-staging","content":"lamp.acme.workers.dev","proxied":true}'
creds run T=RESEND_API_KEY -- sh -c 'printf "Authorization: Bearer %s\nContent-Type: application/json\n" "$T" | curl -sS -H @- \
  -X POST https://api.resend.com/domains -d "{\"name\":\"$0\"}"' mail.acme.example     # returns the records to add
dig +short TXT _dmarc.acme.example @1.1.1.1; curl -sSI https://status-staging.acme.example/ | head -1
```

## Traps

- **Many deploys give only a `workers.dev` address**; attach the company's name to the Worker yourself.
- **The zone must be active in the same account** as the Worker for a custom domain; a name in another account needs that account's grant, which is a question.
- **Mail domain verification looks like a browser step**; common providers do it by API with the key. Only an account the company does not have is the owner's.
- **Locally, apps suppress mail**: proof of mail is only on a live sender.
- **DNS propagation**: poll a public resolver for a few minutes, not a fixed sleep.
- **Never write `_dmarc` over an existing policy.** An agent writing `p=none` over the owner's `p=quarantine` or `p=reject` opens the domain to spoofing.
- Never change MX or a live record customers use without the owner's yes; keep the old values for `cut-over`'s undo.

## Done when

In a fresh browser at the company's name: valid TLS, the customers' page signed out, the owner's way in signed in under the company's name; a message sent from the app's own page arrives in the test inbox with `dkim=pass`; `shared.md` lists every record with its old value.
