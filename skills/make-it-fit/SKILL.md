---
name: make-it-fit
description: Make the company's changes to its copy (a field, an import door, a page for program-only data, a test-event button, a fix), sized first, rehearsed on loaded data, intent in DIVERGENCE.md. Use for seed-changed jobs or anything the software lacks.
---

# make-it-fit

Role: product. Any software with source; a kept third-party tool is changed only through its own settings and API.

## When

Use for a requested change or a job the software cannot yet do, including imports, branding, missing settings or a page for a must-keep.

## Steps

1. **Start a seed's first adaptation at the catalogue release.** Match the chosen seed and version to its row in [the seed catalogue](https://runeditrun.com/data/seeds.json). Take the repository, release tag (`releasePin.tag`) and commit (`releaseProvenance.revision`) from that row. Clone it into a plain folder of its own in the company root, named for the seed (`./<seed>`, beside `.rer/`, never inside it: `.rer/` holds only this pack, the Business's guide and the walk files, and a seed's dev server can refuse to load its own source from a checkout under it, as one seed's Vite did until its clone moved to the company root). Clone without checking out the default branch, then `git switch --detach` to the tag (use the catalogue commit if there is no tag). If `bring-it-up` already prepared the copy, verify its checkout in place. Before the first edit, read `git rev-parse HEAD` and compare it with the catalogue commit. If the checkout fails, the commit is missing, or the commits differ, stop and resolve that before editing. Base a fresh company copy's `main` on the verified commit. Then read the software's own guidance: `AGENTS.md`, `CONTRIBUTING.md`, its "Modify" or extension-point sections. Before the first `rer` command for this seed, prepare [its rer home](#the-seeds-rer-home).
2. **Size the gaps** before a change of more than one piece: a table of must-keep · what the code does today (read the code, not the docs) · the gap · effort · how it will be seen on a page. Send strategy the total before starting when it passes an hour or changes the chosen scope. Split independent pieces across sub-agents in their own worktrees, one coordinator, never two writers on one database or checkout: each gets its own migration numbers and the files only it may regenerate (locks, specs), and the branches merge one at a time, the locks regenerated after.
3. **Branch** in the company's copy: `git switch -c fit/<what>`.
4. **Change the least that does it**, the software's extension points and settings before core edits (its own folder for a company's migrations where its guide names one, else numbers far above upstream's, never one inside upstream's run), one intent per commit. **A company's set-up data (a migration, an import) loads as drafts or the seed's own pending state wherever the seed holds an owner approval over it** (read its README and record states for them), never as approved or published; the report lists what waits on him. **Every record or setting you add or carry gets a page**: where the owner sees it and changes it, under the role that should. A route only a script can call is not a finished change.
   - **A brand** (name, colour, the wording customers read): setup's name and accent (the file setup writes, such as `src/branding.json`) reach only the surfaces the software wires to them. Before the first edit, find the rest in the source, not the docs: the software's own name and its default accent colour written as literals, any stylesheet or theme that sets the colour itself (it overrides setup's), and the sign-in page, its mails, the public pages, page titles and printed documents. Wording goes through the software's settings where it has them; the rest is the company's brand commit (step 9), each surface named in `DIVERGENCE.md`, and setup's missing reach drafted upstream (step 8).
   - **A field or category** is finished only when every door carries it: the create form, the list row, search, the filtered export (CSV or JSON) and the backup archive. Use the software's own field definitions where it has them, check each door on a page, and draft upstream a door that drops it.
   - **Patch small source edits directly.** Use your agent's Edit or `apply_patch` tool on the seed's file, or write a unified diff with the file tool and run `git apply <patch-file>` from the seed checkout. Keep source text in the patch and out of shell command strings.
5. **Write the intent** in `DIVERGENCE.md` at the copy's root: what changed, why, for whom, which files, how to keep it through an upstream release. Where the software's docs build classifies every tracked Markdown file (a seed's `docs/site.json`), list it there in the same commit, in its GitHub-only list with a reason, or the build refuses it.
6. **Rehearse on the loaded data**: take a restore point of the local database first, run new migrations on a copy that holds the imported data (same constraints and triggers) as well as on a fresh one, and check the records and their relations survived. Then run the software's export once, and its import into an empty copy at the same commit: a migration that breaks either (a ledger value the archive refuses; an import that predicts the schema from the core migrations alone) is found while the earlier restore point is still current, and until it is fixed (a known fault, drafted upstream) each restore point is a verified copy of the stopped durable state (`backup-and-restore` step 2). For rules and thresholds, try values just below, at and above each boundary, and read which comparison each metric really uses; match the old tool's behaviour, not its field names.
7. **Run the software's own checks** for what you touched: for a seed, its typecheck and the test files of the code you changed (`rer run <script>`, or `rer pnpm exec node --test <file>`, as its `AGENTS.md` names them), never the whole `rer verify` before a deploy: the whole suite is the seed's CI's, and on a laptop it can take most of an hour and fail on load alone, in files the change never touched, while the deploy waits; other software's own test runner with its pinned dev dependencies (a `pyproject.toml` dev group, `devDependencies`), its lint and its build, against a test database in the work folder (GlitchTip: `manage.py test` on the app you changed, ruff, its frontend's production build and eslint). For a change a customer or the owner reaches, also run that path end to end in a browser, through its submit, on the local copy started as a real install and not the seed's demo (the tests above are not this run), and complete the seed's setup through its bootstrap (`bring-it-up` step 6, `prove-it`).
   - **One order per checkout: install, then setup, then tests—never overlap setup and tests (or any `rer` command) in the same checkout.** Before any test, build or dry-run step, wait for that checkout's dependency install and `rer setup` to finish (`tsc`, Playwright and `rer` are missing until install ends, and setup owns checkout state until it exits). Wait on the holding command's recorded PID with a bounded wait (`kill -0 "$pid"`, never an unbounded `sleep`, and never moving or deleting `node_modules` while it runs); if it outlives the wait, report the exact holding PID and command (`ps -o pid=,ppid=,command= -p "$pid"`, or `ps -axo pid=,command=` matched to the checkout path) rather than killing blindly. **Replacing an install**: record the installer's PID when you start it, and to replace it `kill -TERM "$pid"` then wait for that PID to be gone (`kill -0 "$pid"` fails once it has exited; a check of that PID, not a timed guess), since an installer taken down mid-run is still removing `node_modules` after the signal and a second install started then finds a half-removed tree (missing `.bin` links, `ENOENT` in a package, `ENOTEMPTY` on cleanup). With no process left touching it, remove `node_modules` whole and install once with the checkout's declared package manager (`pnpm-lock.yaml` is pnpm, `package-lock.json` is npm, as `packageManager` in `package.json` says), never `npm` over a pnpm tree or `pnpm` over an npm one; for a seed that install is `rer install`, which runs its pinned pnpm with rer's store.
   - **Run a seed's tests through its pinned `rer` wrapper, never a guessed Node or pnpm path.** From the checkout itself (step 1's `./<seed>`, never a copy), run `rer run <script>` for a `package.json` script or `rer pnpm exec node --test <file>` for a focused test file (with the session's `VERSION`, which runs the checkout's pinned Node, pnpm and store without modifying `PATH` or guessing a runtime binary path).
   - **Setup for a targeted test.** When adding or picking a test that goes through a flow with required inputs (booking, reservation, checkout or signup), first find the seed's own known-good fixture or an existing passing test of that flow. Build the setup inputs from that example, keeping the required fields and adapting values to the test's scenario.
   - **A touched test file that holds journeys the change does not reach**: run only the named journeys the change touches: `node --test --test-name-pattern="<a word from each journey's title>" tests/<file>.test.mjs` (a regex on the `test(...)` titles, `|` joins several; keep the options the seed's own script adds, e.g. Plinth's `--test-concurrency=1`). A browser journey that is its own file is picked by file.
   - **In the start block's environment**: every check (the dry run, `rer verify`, the software's own test scripts) runs with the same exports as the runbook's start block in `tools/<job>.md`: source the company's tools environment file and use [the same seed `RER_HOME`](#the-seeds-rer-home). Keep the start block's `RER_SERVERS_DIR`, `RER_JOBS_DIR` and `RER_DOOR_DIR` exports for older pins that use them directly.
   - Wait for a build or check in that checkout to finish. When one tool's step fails (a Node timeout), run that tool's step again and leave the others' running. Stop a `rer dev` or `rer preview` (`rer dev --stop`, `rer preview --stop`) before the build.
   - **One build per tool.** Use `rer deploy --dry-run` for the pre-deploy build. For a preview with no deploy ahead, run `rer build`. Start the preview after checks pass and stop it before another build or deploy.
   - **A check that reads build output waits for the build**: a test or script that opens `dist/` (the server's `wrangler.json`, the built pages) runs after the dry run succeeds. If the dry run omits the output the check needs, run `rer build` once for that check. For a preview-only build, run the check after `rer build`.
   - **Browser tests**: preflight the checkout's Playwright with `node walk.mjs --preflight --from <test-package>`. Add the seed's focused browser test as a `run` track and run `node .rer/walk/check.mjs` from the folder holding `.rer` (`prove-it`).
   - **A seed's browser test**: Prove a seed UI change with a focused spec from the seed checkout, using the browser test command named in its `package.json` (through `rer` at the session's `VERSION` where called for) so the spec uses the seed's CSS and asset pipeline without ever hand-bundling the UI. Before it runs, if the preflight (`prove-it`) reports that seed's own Playwright's chromium build missing, install it, from inside the seed (its package script for that if it has one, through `rer run <script>`, else `npx -y @runeditrun/rer@<V> pnpm exec playwright install chromium` with `<V>` the session's VERSION, which in the seed's folder runs the seed's own pinned rer and the pnpm its `packageManager` pins), with `PLAYWRIGHT_BROWSERS_PATH` set to the same folder the test will read and `PLAYWRIGHT_SKIP_BROWSER_GC=1` (never an install without it: Playwright otherwise deletes every other helper's build in the shared folder), bounded (`perl -e 'alarm 300; exec @ARGV' …`, one retry) and never before the other tools' work starts; another Playwright's browser already in that folder is not the one the test wants, and stays where it is. Never swap in a narrower check without saying so: if the browser still cannot be installed or the test cannot run, report it to the Business as a fault and record the test as not run (read the Business tool's `session.report` schema first: send a `fault` field only where this build has one, else say it in words in the report's `words`; an argument the build does not know is refused and loses the report).
   - **A dry run is the direct command**, run from the seed's checkout: `rer deploy --dry-run --environment production --env-file "$ENVFILE" --non-interactive > "../$(basename "$PWD")-dry-run.out" 2>&1; echo "rer exit $?"`, its output in the checkout's parent folder, which always exists and sits outside the checkout in every seed shape (a `$WORK` set in an earlier command is empty in this one, and a `.rer/` path is missing in a checkout rer has not written one in: Pane's and Vane's helpers lost their dry runs to `.rer/dry.log: No such file or directory` before rer started), then read the file through the link-shape filter (`grep -v -E "$LINK" "../<seed>-dry-run.out" | tail -n 40`, `prove-it`'s example commands), so the status is rer's own exit and no wrapper script, `sh -c` or helper stands between you and it (a wrapper of your own exited 127 and cost sixteen minutes of shell work after both dry runs had finished).
   - **A source or integrity lock** (the software's `AGENTS.md` or `AUTHORING.md` names it): run its re-lock command once the change and `DIVERGENCE.md` are committed, commit the lock, and run its check before the suite. A tracked file that setup writes (setup's own output, such as the installation's name in `src/branding.json`) is set aside and restored to upstream's bytes for the re-lock, so the lock never holds one installation's settings, then put back before the start; name each such file in `DIVERGENCE.md`, under how to keep the change through a release.
   - **A suite that cannot run here** (it stalls in its own setup on a loaded machine, binds ports the system chooses outside the job's range): run the parts that can (its typecheck, the suites of the files you touched, its source and contract checks, its build), with its browser pointed at the company's cached build; where every suite binds such ports, the change's own pure functions get a few tests of the copy's own (plain `node --test`, no ports), named in `DIVERGENCE.md`; record the rest as not run with the command and the reason, and walk the change; never call it passed. After a company migration, first check that the suite's own setup applies it at all.
   - **A check that fails.** Treat a 4xx from a prerequisite request in test setup as a fixture gap. Correct the setup inputs from the seed's working fixture or test before diagnosing the change. A failing test in a file your change does not reach is the release's or the machine's, not yours: note it and go on. For a failure in what you touched after checking the setup, run the same command at the verified release commit in the same environment (`git switch --detach <sha>` in the same checkout, the command, then back to your branch; with the tool stopped where it serves from this checkout). If it fails there too, the fault is the release's or the environment's, not the change's: record it under known faults in `tools/<job>.md` with both outputs, leave the test as it is, and run the suite's other parts one by one, so that one failure hides nothing else.

   Then start it (`bring-it-up` step 4) and walk the change in a browser at its address, the way the owner meets it (locally, the dev server: a suite run on a production build does not load dev), reading the browser's console for failed module loads. A page the software stores rendered changes only when its rebuild trigger moves (a renderer version, a cache key, as its guide names it): move it in the same change, and give a table of the company's own that the stored page reads the software's own change triggers (its core's triggers, in the company's migration), or a change to it never republishes; then read the page.
8. **A general fix** (a bug, a missing door any user would want) goes upstream with a grant that reaches the repository; otherwise draft it under known faults in `tools/<job>.md`. Maintained outside software you do not keep a copy of is changed through its settings, plugins or API, and the rest is filed upstream.
9. **Before the first production deploy, one commit.** The copy ends a clean checkout (`git status` prints nothing) with one commit that holds the company's wording and branding (the name, colours, logo, any `src/branding.json` line setup writes). The seed's own `@runeditrun/rer` pin stays as its release set it: never edited by hand, by you or a helper (`README.md`, "rer, one version per session"); the session's VERSION run in the seed's folder runs that pin, and only `take-update` moves it, with a release or published Base package update. The deploy is made from that commit only; branding left outside the commit stops the deploy before upload.
10. **Merge** into the copy's main when checks pass; record the commit in `tools/<job>.md`; update its "Must-keeps on pages" and "Runbook". For a seed adaptation, include `started from <tag> <sha>` in the report and hand-off, using the tag and verified starting commit from step 1. Use `no tag` for a revision-only release.
11. **Log** each step.

## The seed's rer home

Before the first seed `rer` command of the run, create one empty directory just for rer, shared by every tool the company run sets up, so npm's and Playwright's caches are downloaded once, not once per tool. Use an absolute `$WORK` outside every Git checkout. Keep `$WORK/rer-home`, each seed checkout (`$WORK/run-lamp`) and the proof folder separate.

```bash
mkdir -p -m 700 "$WORK/rer-home" || exit 1
export RER_HOME="$WORK/rer-home"
```

Keep that same path in every seed's start block and use it for every later seed command of the run, never a new home per seed. Business commands (`rer business run`, `rer business call`) run without it: pairing lives in the session's own rer home, so with the seed's `RER_HOME` set they answer "This computer is not paired". Unset it for the business command and hand it only to the seed command inside: `env -u RER_HOME npx -y @runeditrun/rer@<V> business run --grant "$G" -- env RER_HOME="$WORK/rer-home" npx -y @runeditrun/rer@<V> deploy …`.

rer refuses a home that is a symlink, belongs to another user, or is something other than a directory. Until rer has marked the directory with its own `.gitignore`, it refuses any entry except `npm` (npx's cache). A checkout's `.git` or a proof file trips this contents check. Let rer write its own `.gitignore`.

## Example commands

For a fresh seed copy, set `REPO`, `TAG` (empty if there is no tag) and `SHA` from the matching catalogue row.

```bash
git clone --no-checkout -- "$REPO" "$WORK/run-lamp" || exit 1
cd "$WORK/run-lamp" || exit 1
RELEASE_REF="$SHA"
if [ -n "$TAG" ]; then
  RELEASE_REF="refs/tags/$TAG"
fi
[ -n "$SHA" ] && git switch --detach "$RELEASE_REF" || exit 1
HEAD_SHA=$(git rev-parse HEAD) || exit 1
printf 'Release HEAD %s, catalogue commit %s\n' "$HEAD_SHA" "$SHA"
[ "$HEAD_SHA" = "$SHA" ] || exit 1
git switch -C main "$HEAD_SHA"
```

For the change itself, start in the verified copy. `SHA` is the verified starting commit. Source `$TOOLS_ENV` and set the seed's `RER_HOME` before running this block.

```bash
git -C "$WORK/run-lamp" switch -c fit/brand
export RER_SERVERS_DIR="$WORK/.rer/servers" RER_JOBS_DIR="$WORK/.rer/jobs" RER_DOOR_DIR="$WORK/.rer/door"   # the start block's exports for older pins
rer dev --stop && rer export --output "$WORK/restore/lamp-$(date -u +%FT%H%MZ).rer"   # restore point of the loaded local copy, kept in the work folder, never in evidence
cp -p "$WORK/kuma-data/kuma.db" "$WORK/restore/kuma-$(date -u +%FT%H%MZ).db"   # other software with no export of its own: its database file, copied with the tool stopped
# Use the file tools for the brand edit (step 4) and its intent in DIVERGENCE.md (step 5).
git commit -am "Company brand: accent colour and page name"
cp src/branding.json "$WORK/branding.setup.json" && git show "${SHA}:src/branding.json" > src/branding.json   # step 7: setup's own output set aside, upstream's bytes for the re-lock
rer run authoring lock && git commit -m "Re-lock sources" sources.lock.json && rer run source:check && cp "$WORK/branding.setup.json" src/branding.json   # re-locked; setup's file back before the start
node .rer/walk/check.mjs   # step 7, a seed's browser tests: run the browser tracks (tracks.json lists ["run","--in","<seed>","node","tests/<file>-browser.mjs"] under a company root, each path checked to exist first); see "A seed's browser test"
rer deploy --dry-run --environment production --env-file "$ENVFILE" --non-interactive > "../$(basename "$PWD")-dry-run.out" 2>&1; echo "rer exit $?"; grep -v -E "$LINK" "../$(basename "$PWD")-dry-run.out" | tail -n 40   # step 7, from the seed's checkout: the dry run direct, its log beside the checkout, rer's own exit, its output through the link-shape filter, no wrapper stage
rer pnpm exec node --test $TESTFILES   # step 7: pinned Node/pnpm through rer (or `rer run <script>`); $TESTFILES holds the touched files' test paths, space-separated, not the whole suite; the build is the dry run's above, never a second `rer build`
node --test --test-concurrency=1 --test-name-pattern="CARE-005|CARE-003" tests/plinth/warranties.test.mjs   # step 7: only the named journeys the change touches inside a large file (a regex on the titles)
uv run --frozen --group dev python manage.py test apps.alerts && uv run --frozen --group dev ruff check .   # other software: its own runner and dev group (GlitchTip's), its database in the work folder
git switch --detach "$SHA" && node --test "$FAILING" > "$WORK/check-at-$SHA.txt" 2>&1; git switch -   # step 7: compare a failing test of what you touched at the release after checking its setup (tool stopped)
gh pr create --repo "$UPSTREAM" --title "Fix: …" --body "…"   # step 8: a general fix, upstream, under the grant that reaches that repository (its key through the company's store, operating/record.md "The rules")
```

For a dashboard label, make this hunk with your file-edit tool, or save a unified diff and apply it as in step 4:

```diff
--- a/src/views/dashboard.ts
+++ b/src/views/dashboard.ts
@@ -1,3 +1,3 @@
 export function renderSources(rows: SourceRow[]) {
-  return shortTable('Sources', 'Source', rows);
+  return shortTable('How guests found us', 'Source', rows);
 }
```

## Traps

- **A config change may not show on an app that already set itself up**: change the live setting through the app's own settings too.
- **A migration that passes on an empty database can fail on a loaded one** (a table rebuilt by drop-and-rename broke at commit once rows referenced it). Rehearse on the loaded copy, with a restore point.
- **Comparisons differ per metric** (one fired on `>`, another on `>=`). Read each in the code and test the boundary.
- A refused source record is fixed in the importer (and offered upstream), never by editing the owner's export.
- `rer verify` downloads a browser and runs the seed's whole suite (most of an hour on a laptop): leave it to the seed's CI; before a deploy run the touched files' tests and the build. Generated contract or docs files may need regenerating; the software's `AGENTS.md` names the command.
- Never hide a fault behind a fallback or a disabled check: fix it or record the failure.

## Done when

In a fresh browser at the tool's address with a proof sign-in, verify each change on its page. For an alert rule, send the test from that page. The loaded data survived its migrations and `DIVERGENCE.md` names every change.
