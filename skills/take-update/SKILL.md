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
3. **Baseline and backup.** Record the running version and its exact company commit in `tools/<job>.md`. Walk as the owner and a signed-out customer (`prove-it`, `--out`). Use the same relative paths and each install's own private sign-ins throughout. Keep the required texts and figures. Use a backup at that commit that is restorable in isolation within the company's allowed storage (`backup-and-restore`). Hold if there is none. Restart the original after any stopped export.
4. **Restore, then merge.** Start an update worktree at the recorded commit. With separate stores, settings and ports, restrict access and disable external actions before restoring into empty state (`backup-and-restore` step 4). Check the backup counts and samples and walk the restored copy against the baseline. Stop it and merge the verified release tag, or make the empty rehearsal commit. Resolve conflicts by the intent in `DIVERGENCE.md` and retire changes upstream covers. Take upstream's release metadata and regenerate derived files as documented. Commit and check any source re-lock after the merge.
5. **Prove the upgrade.** On the clean, committed update, run the software's tests for the company changes and conflict resolutions, its typecheck and build (`make-it-fit` step 7). Apply its normal upgrade and migrations to the restored data. Read back the tested version or commit. Repeat both walks at the copy's address against the baseline, including the owner's way in, denied access, every must-keep and every `DIVERGENCE.md` item. Hold on any failure. Clean up the scratch data as in `backup-and-restore` step 4.
6. **Roll out.** Give a tool in use or at cutover its notice and watch (`roles/manager.md`). Check that the running version, checkout and company branch still match step 3. Rehearse again if they moved. Record a fresh restore point for either install, during the stop if a local export needs it or under the update grant for a hosted tool with a Business. Activate the exact tested commit in the original checkout. Locally, stop before switching and upgrade on the original data and ports. If the switch is refused, restart the original. For a hosted install, deploy from the checkout that keeps the deploy records with the runbook's access (`put-it-live` step 6). At the original address, verify the tested commit or corresponding running version, repeat both walks and have a walker check independently.
7. **On roll-out failure.** If the recorded code cannot read the current schema, fix forward. Otherwise switch to the recorded commit and restart on the original data and ports, or redeploy it from the checkout that holds `.rer/deploy` with the same access. For other hosted software, use the runbook's rollback to the recorded version. Check that version and both walks. Follow `backup-and-restore` step 5 for data repair. Any loss of later work needs the owner's decision with the count and kind.
8. **Record.** On success, fast-forward the company branch to the tested commit. Update `tools/<job>.md` and the retired items. Advance the upstream base only for a release and name its repository and live tag in `## Source and commit` for the release watch. On rollback, record the restored version and failed check. Draft upstream any conflict an extension point could avoid.

## Example commands

From the original checkout (`COPY`), use a fresh `UPDATE_BRANCH` and worktree path (`WT`). For a release, fetch its tag and read the diff for the company changes before rehearsing.

```bash
git fetch upstream --tags
git log --oneline "$BASE..$TAG"
git diff --name-only "$BASE" "$COMPANY_BRANCH"
```

Create the rehearsal worktree at the backup's commit.

```bash
git worktree add -b "$UPDATE_BRANCH" "$WT" "$RECORDED_COMMIT"
git -C "$WT" merge --no-ff "$TAG"   # after restoring, walking and stopping the copy
git -C "$WT" commit --allow-empty -m "Rehearsal update"   # instead of merging for an empty rehearsal
TESTED_COMMIT=$(git -C "$WT" rev-parse HEAD)   # after proof passes
```

After the restore point, switch the original checkout to the tested commit. Proceed with the upgrade only if the switch succeeds.

```bash
CURRENT_COMMIT=$(git -C "$COPY" rev-parse HEAD) &&
  test "$CURRENT_COMMIT" = "$RECORDED_COMMIT" &&
  test "$(git -C "$COPY" rev-parse "refs/heads/$COMPANY_BRANCH")" = "$RECORDED_COMMIT" &&
  TRACKED_CHANGES=$(git -C "$COPY" status --porcelain --untracked-files=no) &&
  test -z "$TRACKED_CHANGES" &&
  git -C "$COPY" merge-base --is-ancestor "$RECORDED_COMMIT" "$TESTED_COMMIT" &&
  git -C "$COPY" switch --detach --no-overwrite-ignore "$TESTED_COMMIT"
```

For a code rollback, after checking schema compatibility:

```bash
git -C "$COPY" switch --detach --no-overwrite-ignore "$RECORDED_COMMIT"
```

After successful rollout, advance the branch from its recorded tip and reattach without changing the running files.

```bash
git -C "$COPY" update-ref "refs/heads/$COMPANY_BRANCH" "$TESTED_COMMIT" "$RECORDED_COMMIT" &&
  git -C "$COPY" switch "$COMPANY_BRANCH"
```

## Traps

- **The software's own checks can take an hour.** Run them on a worktree beside the running tool, not with the tool stopped; stop it only for the switch.
- **Never rename a migration already applied live**; when upstream and the company used the same number, keep the company's file and let upstream's run as a new one.
- **A deploy-tool pin may move**: install the pinned version before the dry run with `rer install`, which runs the seed's pinned pnpm with rer's store (never `npm install`, a global `pnpm` or Corepack in that tree); stop a local dev server holding the checkout first, and an install you stop is waited on until its PID has exited before the next one starts (`make-it-fit` step 7).
- **Which wrangler**: a bare `wrangler` is the global one on the path, not the checkout's pin, under a grant too. Anything that writes (the host's own rollback of software rer did not deploy, a migration repair, a deploy outside rer) runs the checkout's own pinned wrangler from the checkout, `node_modules/.bin/wrangler`, once `rer install` has installed it; `npx wrangler` silently runs a parent folder's or the global one when the checkout's is missing, and a checkout that pins none uses the global, recorded in `tools/<job>.md`. The global is fine for read-only listings.
- **A Worker settings change made outside rer** (a CPU limit, the usage model) makes a Cloudflare deployment with the same code that rer's ownership record does not know, exactly as `wrangler rollback` does: the next rer verb (`signin`, `deploy` that uploads, removal) refuses `owned-resource-replaced`, and the owner's way in goes with it. Never hand-edit `.rer/deploy/<env>.json`. When it has happened, stop, change nothing more on the Worker, and record a fault for the platform in `tools/<job>.md` (known faults) with the Worker name, the live version and deployment ids, the rer version and the time of the change; ask for the platform's supported path. If the platform has shipped one (a limits input in the deploy plan, or a verb that adopts a settings-only change), use it and say so. Until then the owner's way in is a question with your default, not a repair. Prevention is to make no such change while rer owns the Worker: the setting belongs in the seed's own deploy configuration, released through step 6.
- **`rer deploy --set-secret` with two or more secrets uploads a copy of the live version that drops the Worker's `limits.cpu_ms`** (rer 0.2.131 and 0.2.134): the copy's script etag changes, rer cannot settle the change, and every later rer verb refuses (`owned-resource-replaced`, `rer signin` "no completed rer deployment") while the CPU limit is back to the default. For a Worker with an explicit limit, change secrets only with a full `rer deploy` that takes them from the deploy env file and the kept `.rer/deploy/<env>.secrets.env`, never `--set-secret` with several names. A one-name `--set-secret` is a PUT and keeps the limit. If it has happened, do not hand-edit the record further: record the fault, and ask the platform for the supported path.
- **A merge that passes the software's own suite can still drop a company change or a page the owner uses**: the browser walkthrough, not the suite, proves each.

## Done when

At the tool's address (the live one, or the local one for a tool that runs only locally), in a fresh browser: its health address or own page names the new version, the owner's way in lands under the company's name, every must-keep and every `DIVERGENCE.md` item shows on its page, and the customers' page reads right signed out; or the tool is back on the recorded version with the reason logged.
