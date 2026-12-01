---
name: make-it-fit
description: Make the company's changes to its copy (a field, an import door, a page for program-only data, a test-event button, a fix), sized first, rehearsed on loaded data, intent in DIVERGENCE.md. Use for seed-changed jobs or anything the software lacks.
---

# make-it-fit

Role: product. Any software with source; a kept third-party tool is changed only through its own settings and API.

## When

`choice` is `seed-changed`; or the job needs something the software lacks: an import door, a brand, a field, a must-keep it drops, a page for something it keeps only for programs, a test event the owner can send. A fix customers and staff do not see that makes a must-keep hold is yours even when the choice is "as it is" (record the ruling with strategy); a change people would see that the owner did not ask for is a question first, except on a tool no customer meets yet (local, before its cut-over), where agents take it with its default and carry it here.

## Steps

1. **Read the software's own guidance**: `AGENTS.md`, `CONTRIBUTING.md`, its "Modify" or extension-point sections.
2. **Size the gaps** before a change of more than one piece: a table of must-keep · what the code does today (read the code, not the docs) · the gap · effort · how it will be seen on a page. Send strategy the total before starting when it passes an hour or changes the chosen scope. Split independent pieces across sub-agents in their own worktrees, one coordinator, never two writers on one database or checkout: each gets its own migration numbers and the files only it may regenerate (locks, specs), and the branches merge one at a time, the locks regenerated after.
3. **Branch** in the company's copy: `git switch -c fit/<what>`.
4. **Change the least that does it**, the software's extension points and settings before core edits (its own folder for a company's migrations where its guide names one, never upstream's numbered list), one intent per commit. **Every record or setting you add or carry gets a page**: where the owner sees it and changes it, under the role that should. A route only a script can call is not a finished change.
5. **Write the intent** in `DIVERGENCE.md` at the copy's root: what changed, why, for whom, which files, how to keep it through an upstream release. Where the software's docs build classifies every tracked Markdown file (a seed's `docs/site.json`), list it there in the same commit, in its GitHub-only list with a reason, or the build refuses it.
6. **Rehearse on the loaded data**: take a restore point of the local database first, run new migrations on a copy that holds the imported data (same constraints and triggers) as well as on a fresh one, and check the records and their relations survived. Then run the software's export once, and its import into an empty copy at the same commit: a migration that breaks either (a ledger value the archive refuses; an import that predicts the schema from the core migrations alone) is found while the earlier restore point is still current, and until it is fixed (a known fault, drafted upstream) each restore point is a copy of the stopped database folder (`backup-and-restore` step 3). For rules and thresholds, try values just below, at and above each boundary, and read which comparison each metric really uses; match the old tool's behaviour, not its field names.
7. **Run the software's own checks** for what you touched: for a seed, its typecheck, `rer build` and the test files of the code you changed (`node --test <file>`, or the seed's own script for that path, as its `AGENTS.md` names it), never the whole `rer verify` before a deploy: the whole suite is the seed's CI's, and on a laptop it can take most of an hour and fail on load alone, in files the change never touched, while the deploy waits; other software's own test runner with its pinned dev dependencies (a `pyproject.toml` dev group, `devDependencies`), its lint and its build, against a test database in the work folder (GlitchTip: `manage.py test` on the app you changed, ruff, its frontend's production build and eslint).
   - **In the start block's environment**: every check (`rer build`, `rer verify`, the software's own test scripts) runs with the same exports as the runbook's start block in `tools/<job>.md`: rer's `RER_SERVERS_DIR`, `RER_JOBS_DIR` and `RER_DOOR_DIR` pointed at the work folder, and the company's tools environment file sourced. Without them a check writes into the home's `~/.rer` and can be refused.
   - **A build already running**: wait for it to end; never start a second in that checkout. When one tool's step fails (a Node timeout), run that tool's step again and leave the others' running. `rer` exit 4 means another operation owns this checkout's state: a build or check still running is waited for, not retried now; a `rer dev` or `rer preview` never ends on its own, so stop it (`rer preview --stop`, `rer dev --stop`) before the build.
   - **Build before you preview**: run `rer build` and the checks first, start the preview only after they pass, and stop it again before the next build or deploy.
   - **A seed's browser test**: before it runs, install the browser that seed's own Playwright pins, from inside the seed (its package script for that if it has one, else `pnpm exec playwright install chromium`), with `PLAYWRIGHT_BROWSERS_PATH` set to the same folder the test will read; another Playwright's browser already in that folder is not the one the test wants. Never swap in a narrower check without saying so: if the browser still cannot be installed or the test cannot run, report it to the Business as `session.report` fault and record the test as not run.
   - **A source or integrity lock** (the software's `AGENTS.md` or `AUTHORING.md` names it): run its re-lock command once the change and `DIVERGENCE.md` are committed, commit the lock, and run its check before the suite. A tracked file that setup writes (setup's own output, such as the installation's name in `src/branding.json`) is set aside and restored to upstream's bytes for the re-lock, so the lock never holds one installation's settings, then put back before the start; name each such file in `DIVERGENCE.md`, under how to keep the change through a release.
   - **A suite that cannot run here** (it stalls in its own setup on a loaded machine, binds ports the system chooses outside the job's range): run the parts that can (its typecheck, the suites of the files you touched, its source and contract checks, its build), with its browser pointed at the company's cached build; where every suite binds such ports, the change's own pure functions get a few tests of the copy's own (plain `node --test`, no ports), named in `DIVERGENCE.md`; record the rest as not run with the command and the reason, and walk the change; never call it passed. After a company migration, first check that the suite's own setup applies it at all.
   - **A check that fails**: a failing test in a file your change does not reach is the release's or the machine's, not yours: note it and go on. A test of what you touched that fails: before anything else, run the same command at the release tag in the same environment (`git switch --detach <tag>` in the same checkout, the command, then back to your branch; with the tool stopped where it serves from this checkout). If it fails there too, the fault is the release's or the environment's, not the change's: record it under known faults in `tools/<job>.md` with both outputs, leave the test as it is, and run the suite's other parts one by one, so that one failure hides nothing else.

   Then start it (`bring-it-up` step 4) and walk the change in a browser at its address, the way the owner meets it (locally, the dev server: a suite run on a production build does not load dev), reading the browser's console for failed module loads. A page the software stores rendered changes only when its rebuild trigger moves (a renderer version, a cache key, as its guide names it): move it in the same change, and give a table of the company's own that the stored page reads the software's own change triggers (its core's triggers, in the company's migration), or a change to it never republishes; then read the page.
8. **A general fix** (a bug, a missing door any user would want) goes upstream with a grant that reaches the repository; otherwise draft it under known faults in `tools/<job>.md`. Maintained outside software you do not keep a copy of is changed through its settings, plugins or API, and the rest is filed upstream.
9. **Merge** into the copy's main when checks pass; record the commit in `tools/<job>.md`; update its "Must-keeps on pages" and "Runbook".
10. **Log** each step.

## Example commands

```bash
cd "$WORK/run-lamp" && git switch -c fit/brand
rer dev --stop && rer export --output "$WORK/restore/lamp-$(date -u +%FT%H%MZ).rer"   # restore point of the loaded local copy, kept in the work folder, never in evidence
cp -p "$WORK/kuma-data/kuma.db" "$WORK/restore/kuma-$(date -u +%FT%H%MZ).db"   # other software with no export of its own: its database file, copied with the tool stopped
printf '\n## Brand\nAccent colour and page name set for the company. Keep through upstream merges.\n' >> DIVERGENCE.md
git commit -am "Company brand: accent colour and page name"
export RER_SERVERS_DIR="$WORK/.rer/servers" RER_JOBS_DIR="$WORK/.rer/jobs" RER_DOOR_DIR="$WORK/.rer/door" && . "$TOOLS_ENV"   # step 7: the start block's exports and its tools environment file, before every check
cp src/branding.json "$WORK/branding.setup.json" && git show "${TAG}:src/branding.json" > src/branding.json   # step 7: setup's own output set aside, upstream's bytes for the re-lock
rer run authoring lock && git commit -m "Re-lock sources" sources.lock.json && rer run source:check && cp "$WORK/branding.setup.json" src/branding.json   # re-locked; setup's file back before the start
node --test tests/<the-file-you-changed>.test.mjs && rer build   # step 7: the touched files' tests and the build, not the whole suite
uv run --frozen --group dev python manage.py test apps.alerts && uv run --frozen --group dev ruff check .   # other software: its own runner and dev group (GlitchTip's), its database in the work folder
git switch --detach "$TAG" && node --test tests/<the-failing-file> > "$WORK/check-at-$TAG.txt" 2>&1; git switch -   # step 7: a failing test of what you touched, the same command at the release first (tool stopped)
gh pr create --repo "$UPSTREAM" --title "Fix: …" --body "…"   # step 8: a general fix, upstream, under the grant that reaches that repository (its key through the company's store, AGENTS.md "The rules")
```

## Traps

- **A config change may not show on an app that already set itself up**: change the live setting through the app's own settings too.
- **A migration that passes on an empty database can fail on a loaded one** (a table rebuilt by drop-and-rename broke at commit once rows referenced it). Rehearse on the loaded copy, with a restore point.
- **Comparisons differ per metric** (one fired on `>`, another on `>=`). Read each in the code and test the boundary.
- A refused source record is fixed in the importer (and offered upstream), never by editing the owner's export.
- `rer verify` downloads a browser and runs the seed's whole suite (most of an hour on a laptop): leave it to the seed's CI; before a deploy run the touched files' tests and the build. Generated contract or docs files may need regenerating; the software's `AGENTS.md` names the command.
- Never hide a fault behind a fallback or a disabled check: fix it, or block with a question.

## Done when

In a fresh browser at the tool's address, signed in as the owner, each change shows on a page and does what it is for (a carried field reads right on its records, a rule fires on a test the owner sends from the page, a setting can be changed there); the loaded data survived its migrations; `DIVERGENCE.md` names every change.
