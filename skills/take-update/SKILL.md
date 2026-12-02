---
name: take-update
description: Take an upstream release into the company's changed copy: restore point, merge keeping DIVERGENCE.md, try on a copy with the loaded data, roll out, walk it, roll back on failure. Use when watch finds a newer release or a security fix.
---

# take-update

Role: manager of the tool. A kept third-party tool updates itself: for it this skill is steps 1, 2 and 7. The host through the Business's standing access (`check-access`, "A cloud grant"), which needs no ask; without a code grant the copy stays a local checkout and the record says so.

## When

A release newer than the live version. A tool in the company's cloud account may be woken for a release by a scheduler outside any session; every tool with a release due then is taken in the same pass, rolled one after another with the rollback per tool, and only where a rolled tool is in use with the one notice and the one watch (`roles/manager.md`, "A notice and a watch only for a tool in use"). Take only a release signed by its publisher, a security fix (or one a runbook line calls urgent) at once and the others in the day's one manager pass, and hold it while the account's daily usage is at or past half of any of the plan's daily limits (`roles/manager.md`, "The tool's schedule is yours"), while the tool does not answer 200 (an open incident on it), and until the D1 reset when the notes or the tool's runbook say "after the D1 reset". A tool on one computer: `watch` step 6 on a pass, with the same holds.

The release to take is the newest one GitHub names latest (`gh release view`, never the newest tag): a pre-release is a release whose checks have not passed; never take one.

**A rehearsal on a test copy** (this skill practised on a test install you made) when no release is newer than the copy's base: the update is the smallest change that makes a new version, an empty commit (`git commit --allow-empty -m "Rehearsal update"`) on the test copy's update branch, rolled out by step 6. rer bakes the source commit into the build, so it deploys as a new version; a redeploy with nothing changed makes none (step 7).

## Steps

1. **Read the release**: notes, `git log --oneline <base>..<tag>`, and the diff for every file `DIVERGENCE.md` names. List new migrations, changed settings or inputs, a moved deploy-tool pin.
2. **Judge its effect**: fixes and internals are yours. A change customers would see is the owner's where his policy reserves it: do steps 3 to 5, then one question with what changes on screen and a default; roll out on the yes.
3. **Baseline and restore point.** Walk the running tool as the owner and a signed-out customer. Keep the page list and the texts and figures they see (`prove-it`, `--out`). Record the running version, the commit containing the company's changes and the data restore point in `tools/<job>.md` (`backup-and-restore`). For a local export that needs a stop, restart the original as soon as the export finishes.
4. **Restore, then merge.** Start an update worktree at the recorded company commit. Restore the old data into an empty, isolated install at that commit (`backup-and-restore` step 4). Use the software's restore and owner setup instructions, with the copy's own stores, settings and ports and external actions off. Walk this copy against the baseline before changing its code. Stop the copy and merge the verified release tag into its update branch. Resolve conflicts by the intent in `DIVERGENCE.md`, retiring changes upstream now covers. Take upstream's release metadata. Regenerate derived files as the software documents. For a source lock, re-lock after the merge commit, commit any change and run its check.
5. **Prove the upgrade.** On the merged commit, run the software's own tests for the company changes and conflict resolutions, its typecheck and build in the runbook environment (`make-it-fit` step 7). Apply its normal upgrade, including migrations, to the restored data. Confirm the tool serves the tested version or commit and repeat both walks against the baseline, including the owner's way in, every must-keep and every `DIVERGENCE.md` item. A failed check holds the update here.
6. **Roll out the tested commit.** Give a tool in use or at cutover its ten-minute notice. Locally, stop the original, fast-forward its company branch to the tested commit and run the same upgrade on its existing data and ports. For a hosted install, use the runbook's access (the update grant with a Business) to record the current version and fresh restore point, then deploy the tested commit (`put-it-live` step 6 covers expiry and migration repair). At the original address, read the running version from health or the tool's own page. Repeat the owner and customer walks and have a walker check independently (`prove-it`, "The walker's drop"). Watch a tool in use or at cutover for fifteen minutes.
7. **On roll-out failure.** Check that the recorded version can read the current schema before switching back. If it cannot, fix forward. A restore that would discard later writes needs the owner's decision with the count. Locally, stop, switch to the recorded commit, restart on the original data and ports. For a rer deployment, switch the checkout that holds `.rer/deploy` and redeploy the recorded commit through the same grant. `wrangler rollback` breaks rer's ownership record and sign-in. Use the host's rollback to the recorded version id only for software it deployed outside rer. Check the restored version and both walks at the original address.
8. **Record** the outcome in `tools/<job>.md`. On success fast-forward the company branch to the tested commit where still needed, update the upstream base, retired items and `## Source and commit` with the repository and tag now live. On rollback record the restored version and the failed check. Draft upstream any conflict an extension point could avoid.

## Example commands

```bash
cd "$COPY" && git fetch upstream --tags && gh release view --repo "$(git remote get-url upstream)" --json tagName -q .tagName   # the newest release that is neither a pre-release nor a draft
git diff --stat "$BASE" "$TAG" -- src/ext/config.ts src/importers/   # the files DIVERGENCE.md names
git diff --name-only "$BASE" "$TAG" -- migrations/
node "$PACK/skills/prove-it/walk.mjs" --link-file "$EVIDENCE/proof-link" --pages pages.txt --out "update-$TAG/before"   # step 3, old version still running
git worktree add -b "update/$TAG" "$WT" "$RECORDED_COMMIT"
# Restore into the empty worktree (backup-and-restore step 4 has the archive commands), set up and walk it on separate ports.
git -C "$WT" merge --no-ff "$TAG"   # old copy stopped after its walk
diff -qr "update-$TAG/before" "update-$TAG/after"   # after upgrading the copy, compare the same pages
TESTED_COMMIT=$(git -C "$WT" rev-parse HEAD)   # after re-lock, checks and walks on the updated copy
git -C "$COPY" merge --ff-only "$TESTED_COMMIT"   # step 6, original stopped
rer business run --grant "$G" -- wrangler deployments list --name "$WORKER" --json   # step 3's live version id, under the update's grant; each Worker
rer business run --grant "$G" -- sh -c 'sleep 12; exec "$@"' sh rer deploy --environment production --env-file "$ENVFILE" --non-interactive   # step 6, behind the D1 wait (put-it-live step 6)
git switch --detach "$RECORDED_COMMIT"   # step 7, a tool deployed with rer: the commit step 3 noted, in the checkout that holds .rer/deploy
rer business run --grant "$G" -- sh -c 'sleep 12; exec "$@"' sh rer deploy --environment production --env-file "$ENVFILE" --non-interactive   # step 7: the recorded commit redeployed; never wrangler rollback
```

## Traps

- **The software's own checks can take an hour.** Run them on a worktree beside the running tool, not with the tool stopped; stop it only for the switch.
- **Never rename a migration already applied live**; when upstream and the company used the same number, keep the company's file and let upstream's run as a new one.
- **Generated files** (lock files, contracts, docs) go stale on a merge; the software's `AGENTS.md` names the regenerating command.
- **A deploy-tool pin may move**: install the pinned version before the dry run with `rer install`, which runs the seed's pinned pnpm with rer's store (never `npm install`, a global `pnpm` or Corepack in that tree); stop a local dev server holding the checkout first, and an install you stop is waited on until its PID has exited before the next one starts (`make-it-fit` step 7).
- **Which wrangler**: a bare `wrangler` is the global one on the path, not the checkout's pin, under a grant too. Anything that writes (the host's own rollback of software rer did not deploy, a migration repair, a deploy outside rer) runs the checkout's own pinned wrangler from the checkout, `node_modules/.bin/wrangler`, once `rer install` has installed it; `npx wrangler` silently runs a parent folder's or the global one when the checkout's is missing, and a checkout that pins none uses the global, recorded in `tools/<job>.md`. The global is fine for a read-only listing (step 3's `deployments list`, `versions list`, `d1 list`): it changes nothing.
- **A Worker settings change made outside rer** (a CPU limit, the usage model) makes a Cloudflare deployment with the same code that rer's ownership record does not know, exactly as `wrangler rollback` does: the next rer verb (`signin`, `deploy` that uploads, removal) refuses `owned-resource-replaced`, and the owner's way in goes with it. Never hand-edit `.rer/deploy/<env>.json`. When it has happened, stop, change nothing more on the Worker, and record a fault for the platform in `tools/<job>.md` (known faults) with the Worker name, the live version and deployment ids, the rer version and the time of the change; ask for the platform's supported path. If the platform has shipped one (a limits input in the deploy plan, or a verb that adopts a settings-only change), use it and say so. Until then the owner's way in is a question with your default, not a repair. Prevention is to make no such change while rer owns the Worker: the setting belongs in the seed's own deploy configuration, released through step 6.
- **`rer deploy --set-secret` with two or more secrets uploads a copy of the live version that drops the Worker's `limits.cpu_ms`** (rer 0.2.131 and 0.2.134): the copy's script etag changes, rer cannot settle the change, and every later rer verb refuses (`owned-resource-replaced`, `rer signin` "no completed rer deployment") while the CPU limit is back to the default. For a Worker with an explicit limit, change secrets only with a full `rer deploy` that takes them from the deploy env file and the kept `.rer/deploy/<env>.secrets.env`, never `--set-secret` with several names. A one-name `--set-secret` is a PUT and keeps the limit. If it has happened, do not hand-edit the record further: record the fault, and ask the platform for the supported path.
- **A merge that passes the software's own suite can still drop a company change or a page the owner uses**: the browser walkthrough, not the suite, proves each.

## Done when

At the tool's address (the live one, or the local one for a tool that runs only locally), in a fresh browser: its health address or own page names the new version, the owner's way in lands under the company's name, every must-keep and every `DIVERGENCE.md` item shows on its page, and the customers' page reads right signed out; or the tool is back on the recorded version with the reason logged.
