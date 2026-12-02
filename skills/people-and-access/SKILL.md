---
name: people-and-access
description: Give each person a tool needs their own way in (owner, named staff, the agents' operator) with the least role, without mail when there is none, proved in a browser; and remove leavers. Use as each tool comes up and when people join or leave.
---

# people-and-access

Role: business process for the people table across tools; each tool's product agent (later its manager) for the accounts inside it.

## When

The people table starts with `shared.md`, before any import. Each tool's accounts are made once it runs locally, again at its live address, and whenever someone joins or leaves.

## Steps

1. **The people table** in `shared.md`: person · source (hand-over, or an old tool's export) · for each tool: needs a sign-in, on a rota or team only, or name on old records only · role · account id in the tool · locked file path · expires and how to mint again · proved at. People the exports name but the hand-over does not are listed as names on records; ask before giving them anything more.
2. **Accounts in each tool**, the software's own door (invitation, admin command, setup token):
   - **the owner** (`bring-it-up` step 7): his way in, minted last, unused by agents;
   - **named staff** the hand-over says sign in: send each their own invitation with their role, from the agents' operator account, never the owner's bootstrap session, which makes the operator alone (with no mail, its link, or a password the software has an admin set, goes into that person's own 0600 file for the owner to hand them), read it back on the tool's members or invitations page as pending and valid for that person, with its end, and tell the owner in one line who must accept it and where each file is. Invited and pending is done for staff: each accepts their own, nobody signs in as them, and the owner's own sign-in stays the proof the tool works. A rota that takes only accounts takes them invited, or made with the password in their own file; what the software turns on only once a member has signed in (alert rules that reach only members who have) is recorded in `tools/<job>.md` and on the task as waiting on that person: a correct stop, not a gap of the agents;
   - **the agents' operator**: one account for agents' work, when the hand-over allows it; agents never act as the owner. To make it, one bootstrap (`bring-it-up` step 7: the software's own admin command or reset tool, or an owner link minted into your own file whose sign-in lands on no first-run screen) may be used for that alone, then signed out; the owner's own is minted afresh last. Where the link lands on the owner's first-run screen (a rer deployment's "Finish setup"), it is never his to press through you: on a rer deployment with operator-auth the operator is `rer signin --as operator`, a member (`operator@rer.invalid`) whose single-use link signs in on `/app` past the first run (`put-it-live` step 9), minted afresh for each use; what the software lets only an owner do (an invitation a member may not send) goes in the ask as his step; elsewhere it is made after his first sign-in, or by the seed's own admin command. An action the software reserves to its installation owner (its guide names them: invitations from an imported roster, approval of imported rules) is his step, never the bootstrap's: made ready up to his click on its page and asked with his other steps (`operating/record.md`, "Questions"), the rest done meanwhile; one that no page of his takes (an import only a script run with his session reaches) is not asked of him: the agents take the next door of `move-data-in` step 2 (the software's Business import door where the company has a Business, which his clicks open, else the calls its own pages make, as the operator), and the receipt names it. Locally on a rer checkout, the operator signs in by `rer dev --as <its email>` once invited, its `RER_OPEN` line into a 0600 file: rer signs an invited address in with its invited role, and a local invitation link opens only from the app itself. Software that allows one account has none: the people table and `tools/<job>.md` say so, and since agents' later work there, once his password is set last, can sign in only as that account (his file read by a script of yours, or a fresh mint or reset and then his own set again), that is asked once, naming both, with your default. Software that gates inviting (and alert destinations) behind the owner's own fresh second factor: enrol nothing for him and make no account; ask once for his step (enrol his factor, approve the operator's invitation), saying what it does to every later owner sign-in (each asks his code) and to the walker's owner walk (`prove-it`), and do the rest meanwhile. Record each tool's lasting way in for the operator: where the software has none but a session (invitation-only sign-in, no password, no mail), that saved session, 0600 under `record.evidence`, is the company's operator credential, with its expiry in the access register (`watch`, Access expiries) and who invites it again when it lapses;
   - **test people**, when a tool takes only accounts as rota or team members and no real person may sign in yet: accounts labelled "(test)" with the least role the rota accepts, passwords generated into 0600 files and given to nobody, contacts on `example.invalid` addresses and telephone numbers reserved for fiction (the country's numbering regulator lists them); listed in the people table, and removed when the real people come in;
   - **the walker** gets no account: it walks as the owner through a proof sign-in made into its folder (`prove-it`); on a fresh rer deployment, live, it walks as the operator through a link minted into its folder the same way (`put-it-live` step 9), the owner's own look staying his.
3. **No mail**: find the software's mail-off way to invite and sign in (an invitation link written to a file, a one-time grant, a password set on first use), its lifetime and how to mint again. If it has none, or keeps a mail-off link only for invitations the owner sends (its guide or changelog says so), that is a `make-it-fit` change and an upstream draft, never the owner's bootstrap session and never a mail provider the owner did not grant: the check that keeps a link for the owner's invitations keeps it for whoever sent each one, every link still shown only to its sender (the server's check and its members page).
4. **Least role, proved**: before handing over an account the agents sign in to (the operator's), sign in as it in a browser and open each page its work needs and one page it must not reach. A named person's role is read back on their pending invitation (or their row on the members page) by whoever sent it, the tool's product agent and later its manager, into `tools/<job>.md`, where business process reads it for the people table; never by signing in as them. Where the software invites only at a role above the one needed (one made every invitee an Owner), lower it from the owner's or the operator's session once the invitee is active, the operator's right after its one sign-in and a named person's once they have accepted (said in the owner's one line), and record both steps. A role called "viewer" may still need a grant per project to see anything. If no role below admin can do what a person's work needs, ask strategy for a role or a page change; never quietly raise a person's role.
5. **Labels, not order**: pair every account, key and file by its explicit id (person id to account id, project id to client key), never by list order; an empty assignee is "nobody", never the first person without an email.
6. **Leaving**: remove or disable the account in every tool the people table lists, revoke its links, prove in a browser that it is refused, update the table.
7. **Log** each account made, proved or removed (never a value).

## Example commands

```bash
# an invitation link straight into its locked file, never printed (the path and roles come from tools/<job>.md)
( umask 077; curl -sS -b "$OPERATOR_COOKIES" -H "Origin: $APP" -H 'content-type: application/json' \
    -X POST "$APP/$INVITE_PATH" -d "{\"email\":\"$EMAIL\",\"role\":\"$ROLE\"}" | jq -r '.link // .url' > "$EVIDENCE/$JOB/$PERSON-invite" )
node "$WORK/scripts/signin-proof.mjs" --link-file "$EVIDENCE/$JOB/$PERSON-invite" --expect-name "$NAME" --expect-company "$COMPANY" --refused "$ADMIN_PAGE"
```

`signin-proof.mjs` is a short Playwright script kept in the company's scripts: a fresh context opens the link from its file, reads the signed-in name, role and the company's name where the software holds it (a workspace, an organisation, an instance), tries the refused page, prints statuses only, signs out. A link or key the page shows once comes the same way, from the page's own request or answer (the JSON it loads for a link shown in a field, its invite form's POST answer through `afterResponse` from `prove-it`'s `proof-step.mjs`: the wait starts before the click, both are awaited together, never a wait held across the click and left pending when the page closes, the body of its create request for a key the page makes in the browser), read inside the signed-in browser straight into its 0600 file, printing only a status and the role, never through the clipboard or stdout. For a tool with no links, the same script signs in once on the software's own login page from the 0600 file, and for a proof saves the session state 0600 instead of signing out (`prove-it`). A script of yours resolves every path it is given before it changes folder, and prints only what `operating/record.md` "Locked files" allows.

## Traps

- **An invitation is the person's own step.** No agent opens one a named person was sent: it is done when read back pending and valid for that person with their role, and their own first sign-in is theirs. Only the owner's and the operator's ways in are proved by a sign-in, landing under the company's name (its workspace, organisation or instance) with the right role.
- **Links lapse** (15 minutes for some owner grants, 24 hours to 7 days for invitations): record each lifetime; mint the owner's last, after the final report, one per tool (`roles/company-manager.md` step 7), never during set-up.
- **A local link is not a live sign-in**: mint again at the live address.
- **A stand-in owner** (a tool claimed for `<company>-owner@example.com` because the owner's email was not known): when his
  verified email arrives (`read_handover`'s `owner_email`), move each tool's owner to him through the tool's own door, signed in
  as its owner account by a fresh owner sign-in under the access: his name and email on the tool's own settings page, then the
  tool's owner-email setting or binding where it keeps one. Mail follows the hand-over's `rules.mail`: no invitation, verification or test email goes out
  that it does not allow; a tool whose only door sends mail while it is off stays on the stand-in and is named as his one step. Read each move
  back, record it in `tools/<job>.md` "People and accounts" and report it to him, one tool at a time.
  - **No door at all** (no page or route changes the owner's name or email): change nothing, no database edit and no binding swap.
    The tool stays on the stand-in; draft the fault upstream in `tools/<job>.md`, record the move as owed, and report it as
    waiting on the tool, not on him. `take-update` moves it when a release carries the door.
  - **Before changing an owner binding** (the setting or secret that holds the owner's email), search the tool's checkout for every
    reader of it. Where another feature resolves a principal from it (an import door, a sender, a rota), keep the binding as it is
    until that reader has another source.
  - **The grant email moves in the same step, or the owner does not move.** A tool that trusts the platform's signed grants (a trust
    or owner-claim binding is set; its checkout says whether it compares the grant's email with the owner binding, the stored owner
    or the trust's own email) refuses every signed door (`invalid_grant`) once the owner's email differs from the one the platform
    signs. Find which of the three it reads, change that and the platform's signing email together, or leave the owner on the
    stand-in. Before calling a move done, probe the tool's signed door the way its runbook says and record OK or the refusal; a
    tool with no trust binding serves no signed door (404 `not_found`): record "no signed door", not OK.
- **Locked files on a shared machine** are readable by anyone with that user: deliver each only through the channel the hand-over names, and list it in the access register, as you do session cookies.

## Done when

For every row of the people table, at each tool's address: the owner and the operator sign in in a fresh browser with their roles, the operator refused one page beyond its own; each named staff member's invitation reads pending and valid for them with the role they need, and the owner was told in one line who must accept it; past authors' names show on their records with no account; the owner's own way in lies unused. Business process takes each from the tool's `tools/<job>.md` (its sender's read-back, the operator's least-role proof) and the walker's owner walk (in `tools/<job>.md`), never a sign-in of its own.
