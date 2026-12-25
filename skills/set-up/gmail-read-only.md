# Read a Gmail mailbox beside HappyToHelp

For a company whose Gmail (Google Workspace) stays in charge: HappyToHelp reads it every five minutes with Google's own
view-only permission, shows who waits, and can send, star or archive nothing there. The steps below are from
HappyToHelp 0.4.130 and Google's own help pages; they need no reading of its source or docs. If a screen differs, trust the screen.
Not for a plain gmail.com address: Google ends such an app's sign-in after seven days. There, the app password in
`docs/moving-in.md`, "Work beside a mailbox that is still in use", is the way.

`<A>` is HappyToHelp's own address.

## Before you answer the owner

Connecting asks the owner to confirm it is them with a sign-in link by mail. If `curl -sS <A>/api/identity/sign-in-options`
says `remote`, it can. If it says `unavailable`, turn on that one mail, which goes to the owner alone, and tell them:

```sh
umask 077; F=$PWD/work/happytohelp/owner-mail.env; touch "$F"; cd happytohelp
rer business call mail.sender --tool HappyToHelp --address <A> --env-file "$F"
printf 'MAIL_RECIPIENTS=owner\nMAIL_MODE=rer\n' >> "$F"   # MAIL_MODE=off from set-up would win over the rest
rer business run --grant <id> -- rer deploy --environment production --env-file "$F" \
  --set-secret MAIL_PROVIDER,MAIL_FROM,MAIL_RELAY_URL,MAIL_API_KEY,MAIL_RECIPIENTS,MAIL_MODE
```

Put these lines in `production.env` too, so that a later deploy keeps them. Make `work/google/` for the file of step 5.
`request.reply` takes the addresses below as they stand, the callback address of step 4 too. It refuses codes, tokens and sign-in
links, and a console address with a query such as `?project=`: give the menu names there.

## The owner's steps, for your answer

At Google, signed in as a Workspace admin:

1. `https://console.cloud.google.com/projectcreate`: name it, Create, and choose it at the top. It needs no card.
2. `https://console.cloud.google.com/apis/library/gmail.googleapis.com`: Enable.
3. In the console menu, Google Auth Platform, Get started: app name, own address, Audience **Internal**, Create.
4. There, Clients, Create client, **Web application**. Under Authorized redirect URIs (not JavaScript origins), Add URI:
   `<A>/api/management/mailboxes/oauth/gmail/callback`, exactly. Create.
5. **Download JSON** before closing that window, as Google shows the secret once. Move the file into the company folder's
   `work/google/` (Finder, Command-Shift-G; give the full path). Never by mail or chat, and not into Cloudflare's
   dashboard: a value typed there makes later deploys stop.
6. Tell you it is there: put this on their Today as the one ask (`need`, kind `provider_sign_in`).

Once you say the key is in, in HappyToHelp, opened from Today:

7. Settings, Email, Add mailbox. Connection **Google Gmail**. Mode **Read only: you keep answering there** (it starts on
   "Live mail: send and receive"). Then Authorize mailbox.
8. "Confirm it's you": Email me a sign-in link, open the mail in the same browser, Sign in, go back, Continue.
9. At Google choose the shared mailbox's account, not their own. It may ask only to view mail; at anything about sending or
   changing, Cancel. If it says an administrator blocked the app: admin.google.com, Security, Access and data control, API
   controls, Settings, Trust internal apps.

To end it: Settings, Email, the mailbox, Disconnect mailbox, then remove the app at `https://myaccount.google.com/connections`,
signed in as the mailbox. What was read stays in HappyToHelp.

A colleague who copies drafts but must not send: Settings, Team, Invite Agent, role **Collaborator (notes and follow
only)**, Copy invitation link, which works for 24 hours and is not mailed. They see private notes, not your saved
drafts, so leave each draft for them as a note.

Say too that it reads the last 30 days of the Inbox, takes an answered or archived mail as dealt with, and cannot see stars.

## When the file is there

```sh
umask 077; F=$PWD/work/google/google.env
python3 -I -c 'import glob,json; c=json.load(open(glob.glob("work/google/*.json")[0]))["web"]; print("GOOGLE_MAIL_CLIENT_ID="+c["client_id"]+"\nGOOGLE_MAIL_CLIENT_SECRET="+c["client_secret"])' > "$F"
cd happytohelp; rer business run --grant <id> -- rer deploy --environment production --env-file "$F" \
  --set-secret GOOGLE_MAIL_CLIENT_ID,GOOGLE_MAIL_CLIENT_SECRET
```

Add both lines to `production.env`, delete the JSON and `google.env`, and tell the owner steps 7 to 9 are ready. After
they connect, the mails are tickets here: `happytohelp.conversations.list` with `needs_reply` names who waits. Draft for each
as `pack/AGENTS.md` says.
