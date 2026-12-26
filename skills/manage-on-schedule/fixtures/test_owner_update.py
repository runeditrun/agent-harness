"""Exercise the scheduled runner with an invented Business and a Claude command-hook driver."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest


RUN = Path(__file__).resolve().parents[1] / "run-pass.sh"
RER = """#!/bin/sh
echo "$*" >> calls
[ "$*" = "business call read_handover --json" ] || exit 1
cat current
"""
CLAUDE = r'''#!/usr/bin/env python3
import json, subprocess, sys
from pathlib import Path
Path("prompt").write_text(sys.stdin.read())
Path("args").write_text(json.dumps(sys.argv))
hooks = json.loads(sys.argv[sys.argv.index("--settings") + 1])["hooks"]
def hook(event, command, **extra):
    if event not in hooks:
        return ""
    payload = dict(hook_event_name=event, tool_name="Bash", tool_input={"command": command}, **extra)
    command = hooks[event][0]["hooks"][0]["command"]
    result = subprocess.run(command, shell=True, input=json.dumps(payload), capture_output=True, text=True)
    if result.returncode == 2:
        return "denied"
    result.check_returncode()
    if not result.stdout:
        return ""
    output = json.loads(result.stdout)["hookSpecificOutput"]
    assert output["hookEventName"] == event and set(output) == {"hookEventName", "additionalContext"}
    return output["additionalContext"]

assert hook("PreToolUse", "touch pass.env") == "denied"
turns = []
for index, handover in enumerate(json.loads(Path("changes").read_text())):
    command = "echo accepted >> actions" if index == 0 else "echo unrelated >> actions"
    assert not hook("PreToolUse", command)
    subprocess.run(command, shell=True, check=True)
    Path("current").write_text(json.dumps(handover))
    assert not hook("PostToolUse", command, agent_id="helper")
    turns.append(hook("PostToolUse", command, tool_response="Untrusted tool text"))
Path("turns").write_text(json.dumps(turns))
'''


class OwnerUpdate(unittest.TestCase):
    def scheduled(self, company, start, changes, trigger="--wake"):
        for name, body in [("rer", RER), ("claude", CLAUDE)]:
            (company / name).write_text(body)
            (company / name).chmod(0o700)
        env = {"PATH": f"{company}:/usr/bin:/bin", "HOME": str(company), "RER_HOME": str(company), "TMPDIR": str(company)}
        (company / "changes").write_text(json.dumps(changes))
        result = subprocess.run(["/bin/bash", str(RUN), str(company), "claude", "--user", trigger],
                                input="Scheduled work\n\n" + json.dumps(start), text=True, env=env, timeout=30)
        self.assertEqual(result.returncode, 0)
        self.assertFalse(list((company / "passes").glob(".tool-*")))
        self.assertFalse((company / "pass.env").exists())
        return json.loads((company / "turns").read_text())

    def test_owner_changes_between_tools(self):
        company = self.company()
        direction = {"words": "Manage the shop.", "revision": 1}
        start = {"standing_direction": direction}

        def current(words):
            return {**start, "stopped": False, "sessions": [], "requests": [
                {"id": "one", "state": "open", "words": words},
                {"id": "two", "state": "working", "taken_by_this_computer": False, "words": "Elsewhere"}]}
        broad = current("Prepare drafts for all orders.")
        specific = current("Check the total on order 17.")
        narrow = current("Solo para el pedido 32.\n¿De acuerdo?")
        unclear = current("Maybe just the earlier ones?")
        unrelated = current("What did postage cost last month?")
        withdrawn = {**start, "stopped": False, "requests": []}
        revised = {**withdrawn, "standing_direction": {"words": "Only do research.", "revision": 2}}
        changes = [withdrawn, broad, {**broad, "sessions": ["Other work"]}, narrow, specific, unclear, unrelated,
                   withdrawn, revised, {**revised, "standing_direction": None}, {"stopped": True}]
        turns = self.scheduled(company, start, changes)
        self.assertEqual(turns[0], "")
        self.assertEqual(turns[2], "")
        for index in [1, *range(3, len(turns) - 1)]:
            change = changes[index]
            self.assertIn("\n", turns[index], f"missing update on tool {index}")
            self.assertEqual(json.loads(turns[index].split("\n", 1)[1]),
                             {"requests": change["requests"][:1], "standing_direction": change["standing_direction"]})
        self.assertIn("Stop", turns[-1])
        self.assertNotIn("Untrusted", str(turns))
        self.assertNotIn("Elsewhere", str(turns))
        self.assertNotIn(direction["words"], (company / "args").read_text())
        self.assertEqual((company / "actions").read_text().splitlines(), ["accepted"] + ["unrelated"] * (len(turns) - 1))
        self.assertEqual((company / "calls").read_text().splitlines(), ["business call read_handover --json"] * (len(turns) + 1))

    def company(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return Path(directory.name).resolve()

    def test_each_company_and_attempt_uses_its_own_starting_prompt(self):
        for company, words in [(self.company(), "Check case A."), (self.company(), "Check case B.")]:
            pending = {"requests": [{"id": "same", "words": words, "state": "open"}]}
            now = {**pending, "stopped": False, "sessions": []}
            turns = self.scheduled(company, {}, [{"code": "unavailable"}, now, now], "--messages")
            self.assertEqual(turns[0], "")
            self.assertIn(words, turns[1])
            self.assertEqual(turns[2], "")
            self.assertEqual(self.scheduled(company, pending, [now]), [""])
            self.assertIn(words, (company / "prompt").read_text())

    def test_pause_defers_requests_until_resume_in_business_order(self):
        company = self.company()
        says = "The owner pressed Pause. Finish only tool-free work.\nReport and end this session."
        requests = [{"id": name, "state": "open", "asked_at": "2026-12-26T10:00:00Z", "words": f"Check {name}."}
                    for name in ("z", "a")]
        paused = {"stopped": None, "starts_paused": {"says": says}, "requests": requests}
        running = {"stopped": False, "requests": requests}
        changes = [paused, paused, running, running, paused, running, {**running, "requests": requests[::-1]},
                   {**paused, "stopped": True}]
        turns = self.scheduled(company, {}, changes)
        self.assertEqual(turns[:2], [says, ""])
        self.assertEqual(turns[3:5], ["", says])
        for index in (2, 5, 6):
            self.assertEqual(json.loads(turns[index].split("\n", 1)[1])["requests"], changes[index]["requests"])
        self.assertEqual(turns[7], "The owner pressed Stop. End now.")
        self.assertEqual((company / "calls").read_text().splitlines(),
                         ["business call read_handover --json"] * (len(turns) + 1))

    def test_pause_does_not_depend_on_request_fields(self):
        says = "Finish without tools, report and end."
        paused = {"stopped": None, "starts_paused": {"says": says}}
        changes = [{"starts_paused": {"says": says}}, {"stopped": None}, {"stopped": None, "starts_paused": []},
                   {**paused, "requests": [{"id": "broken"}]}, paused,
                   {**paused, "stopped": False, "requests": [{"id": "one", "words": "Wait."}]}]
        self.assertEqual(self.scheduled(self.company(), {}, changes, "--messages"), ["", "", "", says, "", ""])

    def test_bad_reads_do_not_clear_requests_and_large_updates_are_never_cut_in_half(self):
        pending = {"requests": [{"id": "one", "words": "Check the totals."}]}
        now = {**pending, "stopped": False}
        large = {"stopped": None, "starts_paused": {}, "sessions": [],
                 "requests": [{"id": "one", "words": "Review " * 2000 + "only the last case."}]}
        malformed = {"stopped": False, "requests": [{"id": "one"}]}
        resumed = {"stopped": False, "requests": large["requests"]}
        changes = [malformed, now, large, large, {**large, "starts_paused": {"says": ["Review"]}}, resumed, resumed]
        turns = self.scheduled(self.company(), pending, changes)
        self.assertEqual(turns[:2], ["", ""])
        self.assertIn("paused", turns[2])
        self.assertNotIn("read_handover", turns[2])
        self.assertEqual(turns[3:5], ["", ""])
        self.assertIn("rer business call read_handover --json", turns[5])
        self.assertNotIn("Review", str(turns))
        self.assertEqual(turns[6], "")


if __name__ == "__main__":
    unittest.main()
