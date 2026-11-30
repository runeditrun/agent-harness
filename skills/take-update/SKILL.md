---
name: take-update
description: Take an upstream release into the company's changed copy: restore point, merge keeping DIVERGENCE.md, try on a copy with the loaded data, roll out, walk it, roll back on failure. Use when watch finds a newer release or a security fix.
---

# take-update

Role: manager of the tool. A kept third-party tool updates itself: for it this skill is steps 1, 2 and 7. The host through the Business's standing access (`check-access`, "A cloud grant"), which needs no ask; without a code grant the copy stays a local checkout and the record says so.

## When

A release newer than the live version. A tool in the company's cloud account may be woken for a release by a scheduler outside any session; every tool with a release due then is taken in the same pass, rolled one after another with the rollback per tool, and only where a rolled tool is in use with the one notice and the one watch (`roles/manager.md`, "A notice and a watch only for a tool in use"). Take only a release signed by its publisher, a security fix (or one a runbook line calls urgent) at once and the others in the day's one manager pass, and hold it while a daily limit of the account is spent or past 70%, while the tool does not answer 200 (an open incident on it), and until the D1 reset when the notes or the tool's runbook say "after the D1 reset". A tool on one computer: `watch` step 6 on a pass, with the same holds.

The release to take is the newest one GitHub names latest (`gh release view`, never the newest tag): a pre-release is a release whose checks have not passed; never take one.

**A rehearsal on a test copy** (this skill practised on a test install you made) when no release is newer than the copy's base: the update is the smallest change that makes a new version, an empty commit on `update/<name>` in the test checkout (example below), rolled out by step 6. rer bakes the source commit into the build, so it deploys as a new version; a redeploy with nothing changed makes none (step 7).

## Steps

1. **Read the release**: notes, `git log --oneline <base>..<tag>`, and the diff for every file `DIVERGENCE.md` names. List new migrations, changed settings or inputs, a moved deploy-tool pin.
2. **Judge its effect**: fixes and internals are yours. A change customers would see is the owner's where his policy reserves it: do steps 3 to 5, then one question with what changes on screen and a default; roll out on the yes.
3. **Baseline, then restore point**: before anything stops or replaces the running version, walk it as the owner and as a customer (`prove-it`'s walk script, with `--out`) and keep what they read: each page's texts and figures, and the page list, so step 5 compares like with like. Then the live version id and commit, and a data restore point (`backup-and-restore`), noted in `tools/<job>.md`; for a tool in a cloud account, take these under the update's grant at the start of step 6.
4. **Merge on a branch**: `git switch -c update/<tag> <company branch>`, `git merge <tag>`. Where the running install serves from the checkout itself (a local dev mode reloads changed code), merge in a separate worktree instead (`git worktree add -b update/<tag> <dir> <company branch>`) and run the suite there; the checkout moves (`git merge --ff-only update/<tag>`) only inside the stop, after the restore point. Resolve each conflict by the intent in `DIVERGENCE.md`; where upstream now does what a company change did, take upstream's and move the entry to "Retired". If the software keeps a source or integrity lock (its `AGENTS.md` or `AUTHORING.md` names it), run its re-lock command once the merge is committed, commit the lock, and run its check before the suite.
5. **Check on a copy**: the software's own checks, a build, then start it (`bring-it-up`, or a staging environment) with a copy of the loaded data, apply the new migrations there, and walk each `DIVERGENCE.md` item, each must-keep and the owner's way in in a browser at that copy's address, each page against step 3's baseline. **A tool that runs only locally** has no copy apart from its install: that install is both the copy and the roll-out. After the restore point, start the merged commit in place, or a second checkout with a copy of the data on other ports where the software's update notes call for it, and walk it; step 6 is then that walk, and nothing is deployed.
6. **Roll out**: through the access, deploy the merged commit the way `tools/<job>.md` says, as one `rer business run --grant` command (a deploy stopped at its child's expiry is the same command again, after any repair the re-run names, `put-it-live` step 6; a migration repair on the live database only with step 3's restore point in hand); read `/health` back on the new version and `/` from outside; walk the live address as the owner and as a customer; ask a walker to re-run the tool's checks, with its drop (`prove-it` "The walker's drop"). A tool in use, or a cutover, also takes the ten-minute notice before this step and the fifteen-minute watch after it; a tool nobody uses yet takes neither (`roles/manager.md`, "A notice and a watch only for a tool in use").
7. **On failure**: roll the code back to the recorded version, through the same access. For a tool deployed with rer, redeploy the recorded commit: switch the checkout that holds its `.rer/deploy` records to the commit step 3 noted (`git switch --detach "$RECORDED_COMMIT"`), then run step 6's `rer business run --grant "$G" -- … rer deploy …` command again. Never `wrangler rollback` on it: that makes a deployment rer did not record, and afterwards rer's sign-in, deploy and removal all refuse the Worker (`owned-resource-replaced`; running the same command again never clears it). The host's own rollback of each Worker to its recorded version id is only for software rer did not deploy. A redeploy with nothing changed (the same commit and inputs) uploads nothing and keeps the same version, so it leaves no version to roll back to. If a new migration already ran, check the old code reads the new schema; if not, fix forward. A data restore that would lose records made since step 3 is the owner's question.
8. **Record**: merge into the company branch, update `tools/<job>.md` (live version, upstream base, retired items: `## Source and commit` names the repository and the tag now live, which a release watch reads), and draft upstream any conflict an extension point could avoid.

## Example commands

```bash
cd "$COPY" && git fetch upstream --tags && gh release view --repo "$(git remote get-url upstream)" --json tagName -q .tagName   # the newest release that is neither a pre-release nor a draft
git diff --stat "$BASE" "$TAG" -- src/ext/config.ts src/importers/   # the files DIVERGENCE.md names
git diff --name-only "$BASE" "$TAG" -- migrations/
node "$PACK/skills/prove-it/walk.mjs" --link-file "$EVIDENCE/proof-link" --pages pages.txt --out "update-$TAG/before"   # step 3, old version still running
git switch -c "update/$TAG" fit/company && git merge --no-ff "$TAG"
git switch -c "update/$NAME" && git commit --allow-empty -m "Rehearsal update $NAME"   # a rehearsal on a test copy with no newer release ("When"), in the test checkout
git worktree add -b "update/$TAG" "$WT" fit/company && git -C "$WT" merge --no-ff "$TAG"   # where the install serves from the checkout
git -C "$COPY" merge --ff-only "update/$TAG"   # only inside the stop, after the restore point
rer run authoring lock && git commit -m "Re-lock sources after the merge" sources.lock.json && rer run source:check   # step 4, where a source lock exists
node --test tests/<each-file-DIVERGENCE.md-names>.test.mjs && rer build   # step 5: the company change's own tests and the build at the merge; the release's whole suite already ran on its CI
diff -r "update-$TAG/before" "update-$TAG/after"   # step 5, after the same walk on the copy with --out "update-$TAG/after"
rer business run --grant "$G" -- wrangler deployments list --name "$WORKER" --json   # step 3's live version id, under the update's grant; each Worker
rer business run --grant "$G" -- sh -c 'sleep 12; exec "$@"' sh rer deploy --environment production --env-file "$ENVFILE" --non-interactive   # step 6, behind the D1 wait (put-it-live step 6)
git switch --detach "$RECORDED_COMMIT"   # step 7, a tool deployed with rer: the commit step 3 noted, in the checkout that holds .rer/deploy
rer business run --grant "$G" -- sh -c 'sleep 12; exec "$@"' sh rer deploy --environment production --env-file "$ENVFILE" --non-interactive   # step 7: the recorded commit redeployed; never wrangler rollback
```

## Traps

- **The software's own checks can take an hour.** Run them on a worktree beside the running tool, not with the tool stopped; stop it only for the switch.
- **Never rename a migration already applied live**; when upstream and the company used the same number, keep the company's file and let upstream's run as a new one.
- **Generated files** (lock files, contracts, docs) go stale on a merge; the software's `AGENTS.md` names the regenerating command.
- **A deploy-tool pin may move**: install the pinned version before the dry run; stop a local dev server holding the checkout first.
- **Which wrangler**: a bare `wrangler` is the global one on the path, not the checkout's pin, under a grant too. Anything that writes (the host's own rollback of software rer did not deploy, a migration repair, a deploy outside rer) runs the checkout's own pinned wrangler from the checkout, `node_modules/.bin/wrangler`, once `rer install` has installed it; `npx wrangler` silently runs a parent folder's or the global one when the checkout's is missing, and a checkout that pins none uses the global, recorded in `tools/<job>.md`. The global is fine for a read-only listing (step 3's `deployments list`, `versions list`, `d1 list`): it changes nothing.
- **A Worker settings change made outside rer** (a CPU limit, the usage model) makes a Cloudflare deployment with the same code that rer's ownership record does not know, exactly as `wrangler rollback` does: the next rer verb (`signin`, `deploy` that uploads, removal) refuses `owned-resource-replaced`, and the owner's way in goes with it. Never hand-edit `.rer/deploy/<env>.json`. When it has happened, stop, change nothing more on the Worker, and record a fault for the platform in `tools/<job>.md` (known faults) with the Worker name, the live version and deployment ids, the rer version and the time of the change; ask for the platform's supported path. If the platform has shipped one (a limits input in the deploy plan, or a verb that adopts a settings-only change), use it and say so. Until then the owner's way in is a question with your default, not a repair. Prevention is to make no such change while rer owns the Worker: the setting belongs in the seed's own deploy configuration, released through step 6.
- **`rer deploy --set-secret` with two or more secrets uploads a copy of the live version that drops the Worker's `limits.cpu_ms`** (rer 0.2.131 and 0.2.134): the copy's script etag changes, rer cannot settle the change, and every later rer verb refuses (`owned-resource-replaced`, `rer signin` "no completed rer deployment") while the CPU limit is back to the default. For a Worker with an explicit limit, change secrets only with a full `rer deploy` that takes them from the deploy env file and the kept `.rer/deploy/<env>.secrets.env`, never `--set-secret` with several names. A one-name `--set-secret` is a PUT and keeps the limit. If it has happened, do not hand-edit the record further: record the fault, and ask the platform for the supported path.
- **A merge that passes the software's own suite can still drop a company change or a page the owner uses**: the browser walkthrough, not the suite, proves each.

## Done when

At the tool's address (the live one, or the local one for a tool that runs only locally), in a fresh browser: its health address or own page names the new version, the owner's way in lands under the company's name, every must-keep and every `DIVERGENCE.md` item shows on its page, and the customers' page reads right signed out; or the tool is back on the recorded version with the reason logged.
