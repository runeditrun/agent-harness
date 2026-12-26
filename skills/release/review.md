# Returning to a disputed release

Stop new watches, drain running passes and stop every old decision writer, including delayed commands.
Keep the watch configuration fixed. Back up the release files under `passes/` privately as a set.
Upgrade the manager commands and runner first, then the watcher, and restart only once all use the same
pack. An old writer can still use today's publisher for yesterday's review. An old watcher supplies no
live identity and can overwrite the only delivery. A first decision without local proof waits for an
idle watcher. Never work around that refusal by dropping the repository.

From the company folder, in the usual paired environment, inspect the local records before polling again.

```sh
watch=pack/skills/manage-on-schedule/release-watch.py
python3 -I "$watch" . --review-state
```

Compare `delivery` and `disposition` by `tool:owner/name:tag` against the original wake, review notes and
what actually ran. Delivery includes displaced reviews from `passes/release-pending.json`. A missing
decision stays open. A null `retry_at` means final. A time means a hold, even when it has passed.
A conflict blocks that release on both commits. Other tools, newer releases and unrelated due holds can proceed.

## Different commits at one publisher and tag

Only if the original delivery is the release to review again and the conflicting decision is confirmed
misapplied, supply both full commits and the recorded UTC time (or lowercase `final`). For example, with
the signed tag restored to the delivered commit, the synthetic case is

```sh
python3 -I "$watch" . --reopen-release tool publisher/tool v1.2.0 \
  aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa cccccccccccccccccccccccccccccccccccccccc 2033-06-01T12:00:00Z
```

## A finish at a different publisher

An old repository-less command and an intentional review of a fork can write identical rows. They carry
no writer version, original input publisher or proof of what the manager reviewed. Even the same tag and
commit at both publishers cannot settle that question. Preserve legitimate holds and finishes. Only with
independent confirmation of a misapplied legacy finish, name the currently watched, wrongly credited
publisher first and the original delivery's publisher last. This requires the exact same tool, tag and
commit, a surviving original delivery and no delivery for the credited publisher.

```sh
python3 -I "$watch" . --reopen-misattributed tool fork/tool v1.2.0 \
  aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa publisher/tool
```

## Restart and check

Both commands require fresh verification at the watched publisher, including the signed notice, proof
runs and final tag check. They preserve both records in `passes/release-dispute-<digest>.json` before
removing just the disputed decision. The archive grants no authority. Neither command transfers a
decision, installs a release or settles the review.

After interruption, rerun `--review-state` in a fresh process. If the exact dispute remains, retry the
same command with writers still stopped. A changed file after a legacy repair can block replay to protect
a fresh identical finish. If the decision is absent, continue with intake. If evidence is missing,
changed or ambiguous, or verification fails, leave the records alone and investigate. Never edit the
checkpoint, change publishers or move a tag to make a command succeed.

```sh
python3 -I "$watch" . --review-state
python3 -I "$watch" . --daily-intake
```

Review the exact release again. Only after deciding, use the ordinary hold or finish command with the
four reviewed fields. For example, after a final decision on the restored delivery above, run

```sh
python3 -I "$watch" . --finish-release tool publisher/tool v1.2.0 aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
python3 -I "$watch" . --review-state
```

Resume normal watching. An already delivered release needs no second wake. A publisher without a
delivery needs its own verification. A delivery displaced before upgrade cannot be reconstructed.

**Undo.** Keep the archive. With all writers stopped and no intervening updates, restore the pre-repair
set together and check `--review-state` again. Otherwise preserve later work and reconcile manually.
Restoring review files cannot undo an installation. Older packs ignore pending proof and dispute copies.
Keep release processing stopped on downgrade until a compatible pack can read and reconcile the records.
