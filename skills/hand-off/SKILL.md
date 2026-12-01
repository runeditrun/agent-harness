---
name: hand-off
description: Pass a tool to another agent with tools/<job>.md current, in-flight work listed, processes stopped and own access given up; the receiver verifies every claim in a browser before taking over. Use at the end of every duty.
---

# hand-off

Role: the agent giving the tool and the one taking it; strategy records who holds each tool. Nothing new is granted: the giver gives up only its own session cookies and personal tokens; the company's operator account and keys pass by their paths in the record, never by value.

## When

At the end of every duty, when the company moves a tool between its agents and ours, when a session must stop mid-task, and when a tool is retired or replaced.

## Steps (giving)

1. **Bring `tools/<job>.md` current**: address, live version and commit, upstream base, resources, the owner's way in (mint command, lifetime), runbook, restore method and last restore point, known-red list, known faults.
2. **Write the hand-off block** at its top, dated: from and to; what is in flight (a branch and its state, a deploy not read back, a migration half done) with the exact next command; open incidents and questions with their defaults; access expiring within 14 days; the next three things to do, each with its skill. For a seed adaptation, add `started from <tag> <sha>` from the catalogue release you verified before editing (`no tag` for a revision-only release).
3. **Leave nothing half done that you can finish in minutes.** After a restart or update you made, write the walker's drop (`prove-it`) and ask for the re-run.
4. **Stop what you started** by exact PID (servers, browsers, tails, watchers), and check the ports are free: `nc -z -w 2 127.0.0.1 <port>` exits 1 when nothing listens, and `curl -sS -m 3` answers `000` (exit 7) when nothing serves a web address. Never check with a bare `lsof`: it checks every mount and can hang for minutes on a loaded computer. Where you need lsof (which process holds a port), run it under a time limit and without the calls that wait: `perl -e 'alarm 10; exec @ARGV' lsof -bnP -a -p <PID> -iTCP:<port> -sTCP:LISTEN 2>/dev/null` (exit 142: the limit stopped it).
5. **Give up your own access**: delete the session cookie files you made for yourself (the operator's own saved session, where it is the tool's only lasting way in, is the company's credential: it stays, passed by its path, `people-and-access`); if the receiver is another party, rotate the agents' operator credential the tool's own way into a 0600 file only the receiver's evidence folder holds (`watch`, Access expiries).
6. **Log** a closing line: what you did on duty, minutes, and the hand-off block's path.

## Steps (taking)

1. **Start the way `AGENTS.md` "Your access" says** (in a sealed session, with its first check).
2. **Read** the hand-off block, `tools/<job>.md`, the tool's log lines since the last hand-off, open tasks and questions.
3. **Verify every claim**: health and the stated version at the public address; the owner's way in, by the latest walkthrough or a fresh one you ask for; each must-keep on its page; the restore point exists; the runbook's read-only commands work as written; each in-flight item is where it says.
4. **Fix the record** where it was wrong, and log each difference as `missing`.
5. **Log "took over"** with the time. The record's `AGENTS.md` says who holds the tool.

## Example commands

```bash
curl -sS "https://$HOST/health" | jq -c .
rer business run --grant "$G" -- wrangler deployments list --name "$WORKER" --json | jq -c '.[0]'   # while a grant is open; else /health's version and commit
git -C "$COPY" status --short --branch && git -C "$COPY" log --oneline -3
for p in 47800 47801; do nc -z -w 2 127.0.0.1 "$p" 2>/dev/null && echo "$p in use" || echo "$p free"; done   # step 4: each of the tool's ports, listed; never a bare lsof
```

## Traps

- **The record is the only channel.** Anything only in your session is lost.
- **A runbook command that worked only in your shell** (an exported variable, a directory you were in) fails for the receiver: write each with absolute paths and inputs.
- **Expiring links**: say when each lapses and how to mint again; never hand over a link's content.
- A hand-off block that says "all fine" without the version and restore point is not one.

## Done when

The receiver, at the tool's address (as the operator, with a walkthrough for the owner's way in), found the version, the must-keeps and the in-flight items where the hand-off block says, and logged "took over"; the giver's processes and cookies are gone.
